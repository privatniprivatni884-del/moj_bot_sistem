"""Unmocked route tests for the force-approve family.

Every route test in test_optimizer_routes.py mocks the function it exercises,
so a route whose call signature disagrees with the underlying function still
passes. C1 refactored the leaf modules without migrating the routes, which left
four endpoints broken with no test able to see it:

  force_approve_proposal  -> TypeError on reason/custom_quality_score
  get_rollback_history    -> TypeError on page/experiment_id/from_date
  force_approve_rollback  -> looked up a proposal by variant id (500, not 404)
  reject_proposal         -> reviewed_by and reason passed in swapped order

These tests drive the real handlers against a real database. Only the
sessionmaker is redirected; the functions under test are not replaced.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest


@pytest.fixture
async def sm(monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import src.database as database
    from src.models.base import Base

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(database, "get_sessionmaker", lambda _cfg: sessionmaker)
        yield sessionmaker
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


def _request(body: dict, match_info: dict) -> SimpleNamespace:
    async def _json():
        return body

    return SimpleNamespace(app={"db_cfg": object()}, match_info=match_info, json=_json)


async def _seed_variant(sm, name: str = "v-rollback", weight: float = 1.0) -> int:
    from src.models.father import Experiment, ExperimentVariant

    now = datetime.now(timezone.utc)
    async with sm() as session:
        exp = Experiment(name=f"exp-{name}", variant_type="ab", created_at=now, updated_at=now)
        session.add(exp)
        await session.commit()
        await session.refresh(exp)
        var = ExperimentVariant(
            experiment_id=exp.id, name=name, weight=weight, created_at=now, updated_at=now
        )
        session.add(var)
        await session.commit()
        await session.refresh(var)
        return var.id


@pytest.mark.asyncio
async def test_rollback_route_deactivates_real_variant_and_audits(sm):
    """404 must come from a missing variant, not from a proposal lookup."""
    from src.father.routes.optimizer import optimizer_force_approve_rollback_handler
    from src.models.father import ExperimentVariant

    variant_id = await _seed_variant(sm)
    request = _request({"reviewed_by": "dju", "reason": "override was wrong"}, {"variant_id": str(variant_id)})

    response = await optimizer_force_approve_rollback_handler(request)

    assert response.status == 200
    payload = json.loads(response.text)
    assert payload["result"]["variant_id"] == variant_id
    assert payload["result"]["weight"] == 0.0

    async with sm() as session:
        var = await session.get(ExperimentVariant, variant_id)
        assert var.weight == 0.0
        events = (
            await session.execute(
                select_events(sm, variant_id)
            )
        ).scalars().all()
        assert len(events) == 1
        assert events[0].event_type == "force_approve_rollback"
        assert events[0].payload["reviewed_by"] == "dju"
        assert events[0].payload["reason"] == "override was wrong"
        assert events[0].payload["previous_weight"] == 1.0


def select_events(sm, variant_id):
    from sqlalchemy import select

    from src.models.father import ExperimentEvent

    return select(ExperimentEvent).where(ExperimentEvent.variant_id == variant_id)


@pytest.mark.asyncio
async def test_rollback_route_returns_404_for_missing_variant(sm):
    from src.father.routes.optimizer import optimizer_force_approve_rollback_handler

    request = _request({"reviewed_by": "dju", "reason": "nope"}, {"variant_id": "999999"})

    response = await optimizer_force_approve_rollback_handler(request)

    assert response.status == 404


@pytest.mark.asyncio
async def test_reject_route_does_not_swap_reviewed_by_and_reason(sm):
    from src.father.routes.optimizer import optimizer_proposals_reject_handler
    from src.models.father import OptimizerChangeProposal

    now = datetime.now(timezone.utc)
    async with sm() as session:
        prop = OptimizerChangeProposal(
            risk_level="low",
            change_type="prompt_edit",
            target="experiment:1:variant:2",
            current_value="a",
            proposed_value="b",
            reasoning="original reasoning",
            status="pending",
            created_at=now,
        )
        session.add(prop)
        await session.commit()
        await session.refresh(prop)
        proposal_id = prop.id

    request = _request(
        {"reviewed_by": "dju", "reason": "failed eval gate"}, {"proposal_id": str(proposal_id)}
    )
    response = await optimizer_proposals_reject_handler(request)
    assert response.status == 200

    async with sm() as session:
        prop = await session.get(OptimizerChangeProposal, proposal_id)
        assert prop.status == "rejected"
        # The bug wrote the reason into reviewed_by; the reason is a suffix of
        # reasoning, not a replacement of it.
        assert prop.reviewed_by == "dju"
        assert prop.reasoning == "original reasoning\nRejection reason: failed eval gate"
