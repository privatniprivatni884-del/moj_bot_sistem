# tests/unit/test_observability_bandit_metrics.py
from __future__ import annotations

import pytest

from src.father.observability.metrics import REGISTRY


@pytest.mark.asyncio
async def test_compute_reward_records_histogram():
    from src.father.selfimprove.bandit_reward import compute_reward
    # compute_reward is `async def` (bandit_reward.py:22) — always await it
    class OC:
        outcome_status = "improved"
        satisfaction_score = 0.9
        question_reduction_rate = 0.7
    class V:
        bandit_reward_type = "binary"

    await compute_reward(OC(), 0.01, V())
    count = REGISTRY.get_sample_value(
        "bandit_reward_count",
        {"experiment_id": "unknown", "variant_id": "unknown", "reward_type": "binary"},
    )
    assert count is not None and count > 0
