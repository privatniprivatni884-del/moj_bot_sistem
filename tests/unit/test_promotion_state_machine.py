"""Tests for the promotion state machine (SI-6/7-v1-4 §7.1, §7.4).

The eight persisted lifecycle values are exactly `discovered`, `shadow`,
`evaluated`, `inactive`, `canary`, `active`, `deprecated`, `failed`; anything
else is a bug, not an extension point (A15).

The normative edges from §7.1 are:

    discovered -> shadow
    shadow     -> evaluated | failed
    evaluated  -> canary   | failed
    canary     -> active   | evaluated
    active     -> deprecated

plus a manual override to `inactive` from any non-terminal state, and a failed
route that may be retried only after a new catalog version or a new evaluation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.golden_set_metadata import (
    compute_case_set_hash,
    create_golden_set_version,
)
from src.father.selfimprove.promotion_pipeline import (
    CANARY_MAX_HOURS,
    CANARY_MIN_SUCCESSFUL_CALLS,
    PromotionPipeline,
    PromotionState,
    can_transition,
    is_terminal,
)
from src.models.father import ModelLifecycleEventRow, ModelRegistryRow

TERMINAL = {PromotionState.DEPRECATED}

GOLDEN_SET_NAME = "booking_v1"
GOLDEN_SET_VERSION = "1.0.0"

CASE_SET = {
    "name": "booking_v1",
    "template": "frizer",
    "intent": "booking",
    "cases": [
        {"input": "zutra u 10", "expected_intent": "booking", "expected_quality": "high"},
    ],
}

CASE_SET_TAMPERED = {
    **CASE_SET,
    "cases": [
        {"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"},
    ],
}


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            wanted = {
                "f_model_registry",
                "f_model_catalog",
                "f_model_lifecycle_event",
                "f_golden_set_metadata",
            }
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn,
                    tables=[t for t in Base.metadata.sorted_tables if t.name in wanted],
                )
            )
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        key = "sqlite+aiosqlite://|"
        _engines[key] = engine
        _sessionmakers[key] = _sm
        yield _sm
    finally:
        await engine.dispose()
        _engines.pop(key, None)
        _sessionmakers.pop(key, None)
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return "sqlite+aiosqlite://"

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


async def _seed(sm, *, state: str, route_key: str = "r1", **extra):
    async with sm() as session:
        row = ModelRegistryRow(
            model_name=route_key,
            route_key=route_key,
            provider="openrouter",
            provider_model_id=f"openrouter/{route_key}",
            lifecycle_state=state,
            is_active=state in ("active", "canary"),
            **extra,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return row.id


async def _fetch(sm, route_id: int) -> ModelRegistryRow:
    async with sm() as session:
        return (await session.execute(
            select(ModelRegistryRow).where(ModelRegistryRow.id == route_id)
        )).scalar_one()


async def _seed_golden_set_version(db_cfg, *, case_set=CASE_SET, version=GOLDEN_SET_VERSION):
    """Create the version row that authorizes promotion (§7.2)."""
    return await create_golden_set_version(
        db_cfg, GOLDEN_SET_NAME, version, case_set=case_set
    )


async def _fill_canary(pipe, sm, rid, calls=CANARY_MIN_SUCCESSFUL_CALLS, latency=100):
    for _ in range(calls):
        await pipe.record_canary_call(rid, success=True, latency_ms=latency)


async def _events_for(sm, route_id: int) -> list[ModelLifecycleEventRow]:
    async with sm() as session:
        return (await session.execute(
            select(ModelLifecycleEventRow).where(
                ModelLifecycleEventRow.registry_id == route_id
            )
        )).scalars().all()


class TestStateValues:
    def test_exactly_eight_states(self):
        assert {s.value for s in PromotionState} == {
            "discovered", "shadow", "evaluated", "inactive",
            "canary", "active", "deprecated", "failed",
        }

    def test_values_match_registry_check_constraint(self):
        """A15: the enum and the persisted CHECK constraint must not drift."""
        from src.models.father import ModelRegistryRow as R

        expr = next(
            c.sqltext.text
            for c in R.__table__.constraints
            if getattr(c, "name", None) == "ck_f_model_registry_lifecycle_state"
        )
        for state in PromotionState:
            assert f"'{state.value}'" in expr


class TestCanTransition:
    @pytest.mark.parametrize(
        "src,dst",
        [
            ("discovered", "shadow"),
            ("shadow", "evaluated"),
            ("shadow", "failed"),
            ("evaluated", "canary"),
            ("evaluated", "failed"),
            ("canary", "active"),
            ("canary", "evaluated"),
            ("active", "deprecated"),
        ],
    )
    def test_normative_edges_allowed(self, src, dst):
        assert can_transition(src, dst) is True

    @pytest.mark.parametrize(
        "src,dst",
        [
            ("discovered", "active"),
            ("discovered", "canary"),
            ("shadow", "active"),
            ("shadow", "canary"),
            ("evaluated", "active"),
            ("canary", "deprecated"),
            ("active", "shadow"),
            ("active", "evaluated"),
            ("active", "canary"),
            ("deprecated", "active"),
            ("failed", "active"),
        ],
    )
    def test_skipping_states_rejected(self, src, dst):
        assert can_transition(src, dst) is False

    @pytest.mark.parametrize(
        "src",
        ["discovered", "shadow", "evaluated", "canary"],
    )
    def test_override_reaches_inactive_from_any_non_terminal_state(self, src):
        assert can_transition(src, "inactive") is True

    def test_override_cannot_revive_deprecated(self):
        assert can_transition("deprecated", "inactive") is False

    def test_reactivation_from_inactive_is_allowed(self):
        """§8: the override rejects reactivation only of failed/deprecated routes."""
        assert can_transition("inactive", "active") is True

    def test_inactive_cannot_jump_straight_to_active_without_override_flag(self):
        """inactive -> canary is not a pipeline edge."""
        assert can_transition("inactive", "canary") is False

    def test_unknown_state_rejected(self):
        assert can_transition("discovered", "promoted") is False

    def test_only_deprecated_is_terminal(self):
        for state in PromotionState:
            assert is_terminal(state) is (state in TERMINAL)


class TestFailedRetry:
    def test_failed_needs_new_catalog_version_or_evaluation(self):
        assert PromotionPipeline.can_retry_failed(
            new_catalog_version=False, new_evaluation=False
        ) is False

    def test_new_evaluation_allows_retry(self):
        assert PromotionPipeline.can_retry_failed(
            new_catalog_version=False, new_evaluation=True
        ) is True

    def test_new_catalog_version_allows_retry(self):
        assert PromotionPipeline.can_retry_failed(
            new_catalog_version=True, new_evaluation=False
        ) is True


class TestTransitionsPersist:
    async def test_start_shadow_moves_discovered_to_shadow(self, sm, db_cfg):
        rid = await _seed(sm, state="discovered")

        assert await PromotionPipeline(db_cfg).start_shadow(rid) is True

        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "shadow"
        assert row.is_active is False

    async def test_start_shadow_rejected_from_wrong_state(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")

        assert await PromotionPipeline(db_cfg).start_shadow(rid) is False

        assert (await _fetch(sm, rid)).lifecycle_state == "evaluated"

    async def test_start_canary_sets_window_and_counters(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")

        assert await PromotionPipeline(db_cfg).start_canary(rid) is True

        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "canary"
        assert row.canary_started_at is not None
        assert row.canary_successful_calls == 0
        assert row.canary_error_count == 0
        assert row.canary_p99_ms is None
        assert row.canary_expires_at is not None
        delta = row.canary_expires_at - row.canary_started_at
        assert abs(delta - timedelta(hours=CANARY_MAX_HOURS)) < timedelta(seconds=5)

    async def test_promote_to_active_requires_min_successful_calls(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await _seed_golden_set_version(db_cfg)
        await _fill_canary(pipe, sm, rid, calls=CANARY_MIN_SUCCESSFUL_CALLS - 1)

        assert await pipe.promote_to_active(
            rid, case_set=CASE_SET,
            golden_set_name=GOLDEN_SET_NAME, golden_set_version=GOLDEN_SET_VERSION,
        ) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_promote_to_active_at_threshold(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await _seed_golden_set_version(db_cfg)
        await _fill_canary(pipe, sm, rid)

        assert await pipe.promote_to_active(
            rid, case_set=CASE_SET,
            golden_set_name=GOLDEN_SET_NAME, golden_set_version=GOLDEN_SET_VERSION,
        ) is True

        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "active"
        assert row.is_active is True

    async def test_canary_regression_returns_to_evaluated(self, sm, db_cfg):
        """§7.4: a canary regression returns the route to `evaluated`, it does
        not switch the candidate back to active or straight to deprecated."""
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        for _ in range(CANARY_MIN_SUCCESSFUL_CALLS):
            await pipe.record_canary_call(rid, success=True, latency_ms=100)

        assert await pipe.regress_canary(rid, reason="latency_regression") is True

        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "evaluated"
        assert row.is_active is False

    async def test_deprecate_moves_active_to_deprecated(self, sm, db_cfg):
        rid = await _seed(sm, state="active")

        assert await PromotionPipeline(db_cfg).deprecate(rid, reason="missing") is True

        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "deprecated"
        assert row.is_active is False

    async def test_override_moves_to_inactive_and_records_reason(self, sm, db_cfg):
        rid = await _seed(sm, state="canary")

        ok = await PromotionPipeline(db_cfg).apply_override(
            rid, is_active=False, reason="cost", actor="operator"
        )

        assert ok is True
        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "inactive"
        assert row.manual_override is True
        assert row.manual_override_reason == "cost"
        assert row.manual_override_actor == "operator"
        assert row.manual_override_at is not None

    async def test_override_cannot_revive_deprecated_route(self, sm, db_cfg):
        """§8: the override endpoint rejects reactivation of failed/deprecated."""
        rid = await _seed(sm, state="deprecated")

        ok = await PromotionPipeline(db_cfg).apply_override(
            rid, is_active=True, reason="undo", actor="operator"
        )

        assert ok is False
        assert (await _fetch(sm, rid)).lifecycle_state == "deprecated"

    async def test_override_cannot_revive_failed_route(self, sm, db_cfg):
        rid = await _seed(sm, state="failed")

        ok = await PromotionPipeline(db_cfg).apply_override(
            rid, is_active=True, reason="undo", actor="operator"
        )

        assert ok is False

    async def test_override_reactivates_inactive_route(self, sm, db_cfg):
        rid = await _seed(sm, state="inactive")

        ok = await PromotionPipeline(db_cfg).apply_override(
            rid, is_active=True, reason="cost_ok", actor="operator"
        )

        assert ok is True
        row = await _fetch(sm, rid)
        assert row.lifecycle_state == "active"
        assert row.is_active is True


class TestLifecycleEvents:
    async def test_transition_writes_audit_event(self, sm, db_cfg):
        rid = await _seed(sm, state="discovered")

        await PromotionPipeline(db_cfg).start_shadow(rid)

        async with sm() as session:
            events = (await session.execute(
                select(ModelLifecycleEventRow).where(
                    ModelLifecycleEventRow.registry_id == rid
                )
            )).scalars().all()

        assert len(events) == 1
        assert events[0].from_state == "discovered"
        assert events[0].to_state == "shadow"
        assert events[0].actor == "system_shadow"

    async def test_rejected_transition_writes_no_event(self, sm, db_cfg):
        rid = await _seed(sm, state="active")

        await PromotionPipeline(db_cfg).start_canary(rid)

        async with sm() as session:
            events = (await session.execute(
                select(ModelLifecycleEventRow).where(
                    ModelLifecycleEventRow.registry_id == rid
                )
            )).scalars().all()

        assert events == []

    async def test_regression_event_records_reason(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await pipe.regress_canary(rid, reason="guardrail_breach")

        async with sm() as session:
            events = (await session.execute(
                select(ModelLifecycleEventRow).where(
                    ModelLifecycleEventRow.registry_id == rid,
                    ModelLifecycleEventRow.to_state == "evaluated",
                )
            )).scalars().all()

        assert len(events) == 1
        assert "guardrail_breach" in (events[0].reason or "")


class TestPromotionHashGate:
    """§7.2 / A21: promotion is blocked unless the recomputed SHA-256 over the case
    set that was loaded matches the hash stored on the golden-set version row."""

    async def _canary_ready(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await _fill_canary(pipe, sm, rid)
        return rid, pipe

    async def _promote(self, pipe, rid, *, case_set, version=GOLDEN_SET_VERSION):
        return await pipe.promote_to_active(
            rid, case_set=case_set,
            golden_set_name=GOLDEN_SET_NAME, golden_set_version=version,
        )

    async def test_activation_succeeds_when_hash_matches(self, sm, db_cfg):
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        assert await self._promote(pipe, rid, case_set=CASE_SET) is True
        assert (await _fetch(sm, rid)).lifecycle_state == "active"

    async def test_missing_case_set_blocks_activation(self, sm, db_cfg):
        """A caller that cannot prove which cases were loaded cannot activate."""
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        assert await self._promote(pipe, rid, case_set=None) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_tampered_case_set_blocks_activation(self, sm, db_cfg):
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        assert await self._promote(pipe, rid, case_set=CASE_SET_TAMPERED) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_version_without_stored_hash_blocks_activation(self, sm, db_cfg):
        """A21: while no writer has recorded a hash, no route may be promoted."""
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg, case_set=None)

        assert await self._promote(pipe, rid, case_set=CASE_SET) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_unknown_version_blocks_activation(self, sm, db_cfg):
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        assert await self._promote(pipe, rid, case_set=CASE_SET, version="9.9.9") is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_wrong_golden_set_name_blocks_activation(self, sm, db_cfg):
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        ok = await pipe.promote_to_active(
            rid, case_set=CASE_SET,
            golden_set_name="other_set", golden_set_version=GOLDEN_SET_VERSION,
        )

        assert ok is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_blocked_activation_writes_no_event(self, sm, db_cfg):
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)
        before = await _events_for(sm, rid)

        await self._promote(pipe, rid, case_set=CASE_SET_TAMPERED)

        after = await _events_for(sm, rid)
        assert len(after) == len(before)
        assert not any(e.to_state == "active" for e in after)

    async def test_hash_is_recorded_on_activation_event(self, sm, db_cfg):
        """§7.3: the resolved version and its content hash reach the audit trail."""
        rid, pipe = await self._canary_ready(sm, db_cfg)
        await _seed_golden_set_version(db_cfg)

        await self._promote(pipe, rid, case_set=CASE_SET)

        events = await _events_for(sm, rid)
        activated = [e for e in events if e.to_state == "active"]
        assert len(activated) == 1
        reason = activated[0].reason or ""
        assert GOLDEN_SET_NAME in reason
        assert compute_case_set_hash(CASE_SET) in reason

    async def test_canary_threshold_still_enforced_when_hash_matches(self, sm, db_cfg):
        """Both gates apply: a valid hash alone must not activate."""
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await _seed_golden_set_version(db_cfg)
        await _fill_canary(pipe, sm, rid, calls=CANARY_MIN_SUCCESSFUL_CALLS - 1)

        assert await self._promote(pipe, rid, case_set=CASE_SET) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"


class TestCanaryMetrics:
    async def test_successful_and_failed_calls_are_counted_separately(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)

        for i in range(10):
            await pipe.record_canary_call(rid, success=(i % 5 != 0), latency_ms=200)

        row = await _fetch(sm, rid)
        assert row.canary_successful_calls == 8
        assert row.canary_error_count == 2

    async def test_p99_latency_is_tracked(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        for latency in (100, 200, 300, 5000):
            await pipe.record_canary_call(rid, success=True, latency_ms=latency)

        assert (await _fetch(sm, rid)).canary_p99_ms == 5000

    async def test_expired_canary_cannot_be_promoted(self, sm, db_cfg):
        rid = await _seed(sm, state="evaluated")
        pipe = PromotionPipeline(db_cfg)
        await pipe.start_canary(rid)
        await _seed_golden_set_version(db_cfg)
        await _fill_canary(pipe, sm, rid)

        async with sm() as session:
            row = await session.get(ModelRegistryRow, rid)
            row.canary_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await session.commit()

        assert await pipe.promote_to_active(
            rid, case_set=CASE_SET,
            golden_set_name=GOLDEN_SET_NAME, golden_set_version=GOLDEN_SET_VERSION,
        ) is False
        assert (await _fetch(sm, rid)).lifecycle_state == "canary"

    async def test_call_outside_canary_is_ignored(self, sm, db_cfg):
        rid = await _seed(sm, state="discovered")

        assert await PromotionPipeline(db_cfg).record_canary_call(
            rid, success=True, latency_ms=100
        ) is False
