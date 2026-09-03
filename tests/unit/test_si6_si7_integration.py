"""E2E shadow-mode integration test for SI-6/SI-7 optimizer pipeline."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import src.database as database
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
def patched_sm(sm, monkeypatch):
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: sm)
    return sm


async def test_full_flow(patched_sm):
    cfg = None
    invalidate_config_cache()

    # --- (a) Prompt version lineage ---
    pv = await create_prompt_version(
        cfg, template="frizer", intent="booking", prompt_text="v0",
    )
    assert pv.id is not None

    child = await create_prompt_version(
        cfg, template="frizer", intent="booking", prompt_text="v1",
        parent_version_id=pv.id,
    )
    assert child.parent_version_id == pv.id

    active = await get_active_prompt_version_info(cfg, "frizer", "booking")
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

    r_good = compute_optimizer_reward(cfg, good, cost=0.005, latency_ms=500)
    r_bad = compute_optimizer_reward(cfg, bad, cost=0.09, latency_ms=4500)
    assert r_good > r_bad

    # Guardrail breach → negative
    r_breach = compute_optimizer_reward(cfg, good, cost=0.5, latency_ms=1000)
    assert r_breach < 0

    # --- (c) Change proposal lifecycle ---
    proposal = await create_change_proposal(cfg, {
        "change_type": "prompt_tweak",
        "target": "frizer:booking",
        "proposed_value": "v1",
        "reasoning": "tweak for better conversion",
    })
    assert proposal.risk_level == "low"
    assert proposal.status == "pending"

    pending = await list_pending_proposals(cfg)
    assert any(p.id == proposal.id for p in pending)

    result = await approve_proposal(cfg, proposal.id, reviewed_by="human")
    assert result["ok"] is True

    # --- (d) Optimizer assignment ---
    variant = await select_optimizer_variant(cfg, None, "frizer", "booking")
    assert variant["model"] in DEFAULT_MODELS
    assert variant["prompt_version_id"] == child.id
    assert variant["prompt_text"] == "v1"
    assert isinstance(variant["heuristic_params"], dict)
    assert "confidence_cutoff" in variant["heuristic_params"]
