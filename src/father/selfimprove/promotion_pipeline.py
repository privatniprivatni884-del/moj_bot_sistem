"""Promotion state machine: discovered -> shadow -> evaluated -> canary -> active.

Implements the normative lifecycle of SI-6/7-v1-4 §7.1 and the canary guardrails
of §7.4. The eight persisted `lifecycle_state` values are exactly those named in
the design and in the `ck_f_model_registry_lifecycle_state` CHECK constraint; any
other value is a bug, not an extension point (A15).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

import src.database as database
from src.father.selfimprove.golden_set_metadata import (
    compute_case_set_hash,
    verify_case_set_hash,
)
from src.models.father import ModelLifecycleEventRow, ModelRegistryRow

__all__ = [
    "PromotionState",
    "PromotionPipeline",
    "can_transition",
    "is_terminal",
    "CANARY_MIN_SUCCESSFUL_CALLS",
    "CANARY_MAX_HOURS",
]

#: Canary needs at least this many successful calls before activation (§7.4).
CANARY_MIN_SUCCESSFUL_CALLS = 100

#: Canary expires after this many hours (§7.4).
CANARY_MAX_HOURS = 24


class PromotionState(str, Enum):
    """The eight persisted lifecycle states (§7.1, A15)."""

    DISCOVERED = "discovered"
    SHADOW = "shadow"
    EVALUATED = "evaluated"
    INACTIVE = "inactive"
    CANARY = "canary"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    FAILED = "failed"


#: Normative pipeline edges (§7.1). `inactive` is absent because it is reachable
#: only through a manual override, never through automated promotion.
_TRANSITIONS: dict[PromotionState, frozenset[PromotionState]] = {
    PromotionState.DISCOVERED: frozenset({PromotionState.SHADOW}),
    PromotionState.SHADOW: frozenset({PromotionState.EVALUATED, PromotionState.FAILED}),
    PromotionState.EVALUATED: frozenset({PromotionState.CANARY, PromotionState.FAILED}),
    PromotionState.CANARY: frozenset({PromotionState.ACTIVE, PromotionState.EVALUATED}),
    PromotionState.ACTIVE: frozenset({PromotionState.DEPRECATED}),
    PromotionState.INACTIVE: frozenset(),
    PromotionState.DEPRECATED: frozenset(),
    PromotionState.FAILED: frozenset(),
}

#: Only `deprecated` is terminal: a failed route is retriable after a new catalog
#: version or a new evaluation run, and a manual override can move a route back
#: into service from `inactive` (§7.1, §8).
_TERMINAL_STATES = frozenset({PromotionState.DEPRECATED})


def _coerce(state: str | PromotionState) -> PromotionState | None:
    if isinstance(state, PromotionState):
        return state
    try:
        return PromotionState(state)
    except ValueError:
        return None


def can_transition(from_state: str | PromotionState, to_state: str | PromotionState) -> bool:
    """Return True when the §7.1 state machine permits the transition.

    Includes the manual-override edge to `inactive`, which §7.1 permits from any
    non-terminal state, and the reactivation edge from `inactive` to `active`
    that §8 permits because it rejects only `failed` and `deprecated` routes.
    """
    src = _coerce(from_state)
    dst = _coerce(to_state)
    if src is None or dst is None:
        return False
    if dst in _TRANSITIONS[src]:
        return True
    if dst is PromotionState.INACTIVE and src not in _TERMINAL_STATES:
        return True
    if src is PromotionState.INACTIVE and dst is PromotionState.ACTIVE:
        return True
    return False


def is_terminal(state: str | PromotionState) -> bool:
    """Return True when no further transition is possible without an override."""
    coerced = _coerce(state)
    return coerced is not None and coerced in _TERMINAL_STATES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PromotionPipeline:
    """Applies §7.1 transitions to `f_model_registry` and audits each one."""

    def __init__(self, db_cfg: Any) -> None:
        self.db_cfg = db_cfg
        self.sm = database.get_sessionmaker(db_cfg)

    @staticmethod
    def can_retry_failed(*, new_catalog_version: bool, new_evaluation: bool) -> bool:
        """§7.1: a failed route may be retried only after a new catalog version
        or a new evaluation run."""
        return bool(new_catalog_version or new_evaluation)

    # ------------------------------------------------------------------ core

    async def _apply_transition(
        self,
        route_id: int,
        to_state: str,
        *,
        actor: str,
        reason: str | None = None,
        mutate=None,
    ) -> bool:
        """Move a route to `to_state` if the state machine allows it.

        The state change and its lifecycle event are staged on one session so
        they commit atomically (§3.4). A rejected transition writes no event.
        """
        async with self.sm() as session:
            route = await session.get(ModelRegistryRow, route_id)
            if route is None:
                return False
            if not can_transition(route.lifecycle_state, to_state):
                return False

            from_state = route.lifecycle_state
            route.lifecycle_state = to_state
            if mutate is not None:
                mutate(route)
            else:
                route.is_active = to_state in (
                    PromotionState.ACTIVE.value,
                    PromotionState.CANARY.value,
                )

            session.add(
                ModelLifecycleEventRow(
                    catalog_id=route.catalog_id,
                    registry_id=route.id,
                    from_state=from_state,
                    to_state=to_state,
                    actor=actor,
                    reason=reason,
                )
            )
            await session.commit()
            return True

    # -------------------------------------------------------------- pipeline

    async def start_shadow(self, route_id: int) -> bool:
        """discovered -> shadow. Shadow traffic carries no production payload (§7.2)."""
        return await self._apply_transition(
            route_id, PromotionState.SHADOW.value, actor="system_shadow"
        )

    async def complete_shadow(self, route_id: int, *, passed: bool, reason: str | None = None) -> bool:
        """shadow -> evaluated on pass, shadow -> failed on failure (§7.3)."""
        target = PromotionState.EVALUATED if passed else PromotionState.FAILED
        actor = "system_shadow" if passed else "system_shadow_failed"
        return await self._apply_transition(route_id, target.value, actor=actor, reason=reason)

    async def start_canary(self, route_id: int) -> bool:
        """evaluated -> canary, opening the 24 hour window and resetting counters."""
        started = _utcnow()
        expires = started + timedelta(hours=CANARY_MAX_HOURS)

        def _open_window(route: ModelRegistryRow) -> None:
            route.is_active = True
            route.canary_started_at = started
            route.canary_expires_at = expires
            route.canary_successful_calls = 0
            route.canary_error_count = 0
            route.canary_p99_ms = None

        return await self._apply_transition(
            route_id,
            PromotionState.CANARY.value,
            actor="system_canary",
            reason=f"window_open_until={expires.isoformat()}",
            mutate=_open_window,
        )

    async def record_canary_call(
        self, route_id: int, *, success: bool, latency_ms: int
    ) -> bool:
        """Persist one canary observation. Ignored unless the route is in canary.

        `canary_p99_ms` holds the worst latency seen so far: a conservative
        stand-in while the `llm_latency_percentile` collector has no producer
        (§9.1), so a latency guardrail can never be under-reported.
        """
        async with self.sm() as session:
            route = await session.get(ModelRegistryRow, route_id)
            if route is None or route.lifecycle_state != PromotionState.CANARY.value:
                return False
            route.canary_successful_calls = (route.canary_successful_calls or 0) + (
                1 if success else 0
            )
            route.canary_error_count = (route.canary_error_count or 0) + (0 if success else 1)
            observed = max(route.canary_p99_ms or 0, int(latency_ms))
            route.canary_p99_ms = observed
            await session.commit()
            return True

    async def canary_activated(self, route_id: int) -> bool:
        """§7.4: at least 100 successful calls and the 24 hour window still open."""
        async with self.sm() as session:
            route = await session.get(ModelRegistryRow, route_id)
            if route is None or route.lifecycle_state != PromotionState.CANARY.value:
                return False
            if (route.canary_successful_calls or 0) < CANARY_MIN_SUCCESSFUL_CALLS:
                return False
            if route.canary_expires_at is None:
                return False
            expires = route.canary_expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            return expires > _utcnow()

    async def promote_to_active(
        self,
        route_id: int,
        *,
        case_set: dict | None,
        golden_set_name: str,
        golden_set_version: str,
    ) -> bool:
        """canary -> active, gated on both the §7.4 canary conditions and A21.

        `case_set` must be the exact case set that was loaded for the shadow and
        evaluation runs. Its recomputed SHA-256 is compared against the hash stored
        on the golden-set version row; a mismatch, a missing hash, an unknown
        version, or an absent case set all block activation (§7.2).
        """
        if case_set is None:
            return False
        if not await verify_case_set_hash(
            self.db_cfg, golden_set_name, golden_set_version, case_set
        ):
            return False
        if not await self.canary_activated(route_id):
            return False

        content_hash = compute_case_set_hash(case_set)
        return await self._apply_transition(
            route_id,
            PromotionState.ACTIVE.value,
            actor="system_canary",
            reason=(
                f"canary_activated golden_set={golden_set_name}"
                f"@{golden_set_version} content_sha256={content_hash}"
            ),
        )

    async def regress_canary(self, route_id: int, *, reason: str) -> bool:
        """canary -> evaluated on a guardrail regression (§7.4).

        The candidate is never switched back to active and is never deprecated;
        canary traffic pauses until a new evaluation run.
        """
        return await self._apply_transition(
            route_id,
            PromotionState.EVALUATED.value,
            actor="system_canary_regression",
            reason=reason,
            mutate=lambda route: setattr(route, "is_active", False),
        )

    async def deprecate(self, route_id: int, *, reason: str) -> bool:
        """active -> deprecated (§7.5)."""
        return await self._apply_transition(
            route_id,
            PromotionState.DEPRECATED.value,
            actor="system_deprecate",
            reason=reason,
        )

    # -------------------------------------------------------------- override

    async def apply_override(
        self, route_id: int, *, is_active: bool, reason: str, actor: str
    ) -> bool:
        """Manual override: park a route in `inactive`, or reactivate one (§7.1, §8).

        Reactivating a `failed` or `deprecated` route is rejected; §7.5 also
        forbids a sync from overwriting a manual override.
        """
        target = (
            PromotionState.ACTIVE.value if is_active else PromotionState.INACTIVE.value
        )
        async with self.sm() as session:
            route = await session.get(ModelRegistryRow, route_id)
            if route is None:
                return False
            if not can_transition(route.lifecycle_state, target):
                return False

            from_state = route.lifecycle_state
            route.lifecycle_state = target
            route.is_active = bool(is_active)
            route.manual_override = True
            route.manual_override_reason = reason
            route.manual_override_actor = actor
            route.manual_override_at = _utcnow()
            route.version = (route.version or 1) + 1

            session.add(
                ModelLifecycleEventRow(
                    catalog_id=route.catalog_id,
                    registry_id=route.id,
                    from_state=from_state,
                    to_state=target,
                    actor=actor,
                    reason=reason,
                )
            )
            await session.commit()
            return True
