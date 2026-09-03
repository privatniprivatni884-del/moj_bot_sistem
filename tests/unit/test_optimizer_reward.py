from types import SimpleNamespace

from src.father.selfimprove.optimizer_reward import (
    DEFAULT_WEIGHTS,
    compute_optimizer_reward,
    guardrail_violated,
)


def _outcome(qrr=0.5, sat=0.8, cpi=0.02):
    return SimpleNamespace(
        question_reduction_rate=qrr, satisfaction_score=sat,
        cost_per_interaction=cpi, outcome_status="improved",
    )

def test_weights_shape():
    assert DEFAULT_WEIGHTS == {"quality": 0.5, "latency": 0.2, "cost": 0.3}

def test_guardrail_breach_penalty():
    budgets = {"max_cost": 0.05, "max_latency_p99_ms": 3000, "min_quality": 0.3}
    assert guardrail_violated(_outcome(qrr=0.9), cost=0.2, latency_ms=200, budgets=budgets)
    assert guardrail_violated(_outcome(qrr=0.1), cost=0.01, latency_ms=200, budgets=budgets)
    assert guardrail_violated(_outcome(qrr=0.9), cost=0.01, latency_ms=7000, budgets=budgets)
    assert not guardrail_violated(_outcome(qrr=0.9), cost=0.01, latency_ms=200, budgets=budgets)

def test_reward_in_expected_range():
    r = compute_optimizer_reward(None, _outcome(qrr=0.7, sat=0.9, cpi=0.01), cost=0.01, latency_ms=800)
    assert 0.0 <= r <= 1.0

def test_reward_prefers_good_variant():
    bad = compute_optimizer_reward(None, _outcome(qrr=0.2, sat=0.2, cpi=0.09), cost=0.09, latency_ms=4500)
    good = compute_optimizer_reward(None, _outcome(qrr=0.9, sat=0.9, cpi=0.005), cost=0.005, latency_ms=500)
    assert good > bad

def test_guardrail_penalty_dominates():
    # cost breach forces low reward even if quality high
    r = compute_optimizer_reward(None, _outcome(qrr=0.9, sat=0.9, cpi=0.09), cost=0.5, latency_ms=1000)
    assert r < 0.1
