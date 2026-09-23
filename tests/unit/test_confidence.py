# tests/unit/test_confidence.py
"""Tests for multi-dimensional confidence and calibration."""


from src.father.selfimprove.proactive_kb_generation import AnswerResult


def test_answer_result_has_dims():
    r = AnswerResult(
        answer="test",
        confidence=0.8,
        source="llm",
        confidence_dims={"completeness": 0.8, "accuracy": 0.7, "relevance": 0.9, "consistency": 0.85}
    )
    assert hasattr(r, "confidence_dims")
    assert r.confidence_dims["completeness"] == 0.8
    assert r.confidence_dims["accuracy"] == 0.7
    assert r.confidence_dims["relevance"] == 0.9
    assert r.confidence_dims["consistency"] == 0.85


def test_answer_result_has_calibrated_confidence():
    r = AnswerResult(
        answer="test",
        confidence=0.8,
        source="llm",
        confidence_dims={"completeness": 0.8, "accuracy": 0.7, "relevance": 0.9, "consistency": 0.85},
        calibrated_confidence=0.78
    )
    assert hasattr(r, "calibrated_confidence")
    assert r.calibrated_confidence == 0.78


def test_confidence_dimensions_dataclass():
    from src.father.selfimprove.confidence import ConfidenceDimensions
    dims = ConfidenceDimensions(completeness=0.8, accuracy=0.7, relevance=0.9, consistency=0.85)
    assert dims.completeness == 0.8
    assert dims.accuracy == 0.7
    assert dims.relevance == 0.9
    assert dims.consistency == 0.85


def test_compute_calibrated_confidence():
    from src.father.selfimprove.confidence import compute_calibrated_confidence
    dims = {"completeness": 0.8, "accuracy": 0.7, "relevance": 0.9, "consistency": 0.85}
    # Default weights: 0.30, 0.35, 0.20, 0.15
    expected = 0.8 * 0.30 + 0.7 * 0.35 + 0.9 * 0.20 + 0.85 * 0.15
    result = compute_calibrated_confidence(dims)
    assert abs(result - expected) < 0.001


def test_calibrate_confidence_platt_scaling():
    from src.father.selfimprove.confidence import calibrate_confidence
    # Platt scaling: 1 / (1 + exp(-(a * x + b)))
    # With a=1.0, b=0.0: sigmoid(0) = 0.5, sigmoid(0.5) ≈ 0.622, sigmoid(1) ≈ 0.731
    result = calibrate_confidence(0.0, a=1.0, b=0.0)
    assert abs(result - 0.5) < 0.001
    result = calibrate_confidence(0.5, a=1.0, b=0.0)
    assert abs(result - 0.622) < 0.01
    result = calibrate_confidence(1.0, a=1.0, b=0.0)
    assert abs(result - 0.731) < 0.01


def test_answer_result_backwards_compat():
    # Old-style AnswerResult without new fields should still work
    r = AnswerResult(answer="test", confidence=0.8, source="llm", metadata={})
    assert r.answer == "test"
    assert r.confidence == 0.8
    assert r.source == "llm"
    assert r.metadata == {}
    # New fields should have defaults
    assert getattr(r, "confidence_dims", None) is None
    assert getattr(r, "calibrated_confidence", None) is None
