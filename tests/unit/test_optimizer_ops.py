from src.father.selfimprove.optimizer_ops import (
    RISK_BUDGETS,
    classify_risk,
)


def test_risk_classification():
    assert classify_risk("prompt_tweak") == "low"
    assert classify_risk("few_shot") == "low"
    assert classify_risk("heuristic_threshold") == "medium"
    assert classify_risk("prompt_structure") == "high"
    assert classify_risk("model_config") == "high"
    assert classify_risk("code_change") == "high"

def test_budgets():
    assert RISK_BUDGETS == {"low": 3, "medium": 1, "high": 1}
