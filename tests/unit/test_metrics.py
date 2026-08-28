from src.father.selfimprove.metrics import format_outcome_summary


def test_format_outcome_summary():
    data = {
        "total_decisions": 10,
        "measured": 8,
        "improved": 5,
        "no_change": 2,
        "worsened": 1,
        "insufficient_data": 2,
    }
    result = format_outcome_summary(data)
    assert "10" in result
    assert "5" in result
    assert "improved" in result.lower() or "poboljšano" in result.lower()


def test_format_outcome_summary_empty():
    result = format_outcome_summary({})
    assert result  # should return some default text
