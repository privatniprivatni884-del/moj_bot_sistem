from src.father.selfimprove.feedback import (
    format_feedback_stored,
    validate_feedback_type,
    validate_score,
)


def test_validate_feedback_type_booking():
    assert validate_feedback_type("booking") is True


def test_validate_feedback_type_visit():
    assert validate_feedback_type("visit") is True


def test_validate_feedback_type_invalid():
    assert validate_feedback_type("invalid") is False


def test_validate_score_valid():
    assert validate_score(3) is True
    assert validate_score(1) is True
    assert validate_score(5) is True


def test_validate_score_invalid():
    assert validate_score(0) is False
    assert validate_score(6) is False
    assert validate_score(-1) is False


def test_format_feedback_stored():
    result = format_feedback_stored("booking", 4)
    assert "booking" in result.lower() or "booking" in result
    assert "4" in result
