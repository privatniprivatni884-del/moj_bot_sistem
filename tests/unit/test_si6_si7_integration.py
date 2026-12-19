"""E2E shadow-mode integration test for SI-6/SI-7 optimizer pipeline."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import src.database as database
from src.config import DatabaseConfig
from src.father.selfimprove.model_registry import DEFAULT_MODELS
from src.father.selfimprove.optimizer_assignment import select_optimizer_variant
from src.father.selfimprove.optimizer_config import invalidate_config_cache
from src.father.selfimprove.optimizer_ops import (
    approve_proposal,
    create_change_proposal,
    list_pending_proposals,
)
from src.father.selfimprove.optimizer_reward import compute_optimizer_reward
from src.father.selfimprove.prompt_versioning import (
    create_prompt_version,
    get_active_prompt_version_info,
)


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


@pytest.fixture
def patched_sm(sm, monkeypatch):
    # Patch all known modules that import get_sessionmaker
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.prompt_versioning.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.optimizer_ops.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.optimizer_reward.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.optimizer_config.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.optimizer_assignment.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.model_registry.database.get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: sm)
    return sm


async def test_full_flow(patched_sm, db_cfg):
    invalidate_config_cache()

    # --- (a) Prompt version lineage ---
    pv = await create_prompt_version(
        db_cfg, template="frizer", intent="booking", prompt_text="v0",
    )
    assert pv.id is not None

    child = await create_prompt_version(
        db_cfg, template="frizer", intent="booking", prompt_text="v1",
        parent_version_id=pv.id,
    )
    assert child.parent_version_id == pv.id

    active = await get_active_prompt_version_info(db_cfg, "frizer", "booking")
    assert active is not None
    assert active["prompt_text"] == "v1"
    assert active["version_id"] == child.id

    # --- (b) Reward ordering ---
    good = SimpleNamespace(
        question_reduction_rate=0.9,
        satisfaction_score=0.9,
        cost_per_interaction=0.005,
        outcome_status="improved",
    )
    bad = SimpleNamespace(
        question_reduction_rate=0.1,
        satisfaction_score=0.1,
        cost_per_interaction=0.09,
        outcome_status="worsened",
    )

    r_good = compute_optimizer_reward(db_cfg, good, cost=0.005, latency_ms=500)
    r_bad = compute_optimizer_reward(db_cfg, bad, cost=0.09, latency_ms=4500)
    assert r_good > r_bad

    # Guardrail breach → negative
    r_breach = compute_optimizer_reward(db_cfg, good, cost=0.5, latency_ms=1000)
    assert r_breach < 0

    # --- (c) Change proposal lifecycle ---
    proposal = await create_change_proposal(db_cfg, {
        "change_type": "prompt_tweak",
        "target": "frizer:booking",
        "proposed_value": "v1",
        "reasoning": "tweak for better conversion",
    })
    assert proposal.risk_level == "low"
    assert proposal.status == "pending"

    pending = await list_pending_proposals(db_cfg)
    assert any(p.id == proposal.id for p in pending)

    result = await approve_proposal(db_cfg, proposal.id, reviewed_by="human")
    assert result["ok"] is True

    # --- (d) Optimizer assignment ---
    variant = await select_optimizer_variant(db_cfg, None, "frizer", "booking")
    assert variant["model"] in DEFAULT_MODELS
    assert variant["prompt_version_id"] == child.id
    assert variant["prompt_text"] == "v1"
    assert isinstance(variant["heuristic_params"], dict)
    assert "confidence_cutoff" in variant["heuristic_params"]


async def test_golden_set_eval_gate_flow(patched_sm, db_cfg):
    """Integration test: create proposal -> approve -> reject -> verify rollback history."""
    from src.father.selfimprove.optimizer_config import invalidate_config_cache
    from src.father.selfimprove.optimizer_ops import (
        get_rollback_history,
        reject_proposal,
    )

    invalidate_config_cache()

    # (1) Create a proposal with golden_set reference
    proposal = await create_change_proposal(db_cfg, {
        "change_type": "prompt_tweak",
        "target": "frizer:booking",
        "proposed_value": "v2",
        "reasoning": "tweak for better conversion",
        "expected_impact": {"quality_delta": 0.1},
    })
    assert proposal.status == "pending"
    assert proposal.risk_level == "low"

    # (2) Approve the proposal (triggers eval gate)
    result = await approve_proposal(db_cfg, proposal.id, reviewed_by="human")
    assert result["ok"] is True

    # (3) Reject the proposal
    result = await reject_proposal(db_cfg, proposal.id, reviewed_by="test_user", reason="failed eval gate")
    assert result["ok"] is True
    assert result["status"] == "rejected"
    assert result["proposal_id"] == proposal.id

    # (4) Verify rollback history includes the rejection
    history = await get_rollback_history(db_cfg, page=1, limit=10, experiment_id=None)
    assert history["total"] >= 1

    # Find our rejected proposal in history
    manual_items = [item for item in history["items"] if item["type"] == "manual"]
    assert len(manual_items) >= 1

    our_rejection = None
    for item in manual_items:
        if item["proposal_id"] == proposal.id:
            our_rejection = item
            break

    assert our_rejection is not None, f"Proposal {proposal.id} not found in rollback history"
    assert our_rejection["type"] == "manual"
    assert our_rejection["proposal_id"] == proposal.id
    assert "failed eval gate" in (our_rejection["reason"] or "")
    assert our_rejection["rolled_back_by"] == "test_user"
