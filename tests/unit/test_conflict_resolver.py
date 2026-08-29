from src.father.selfimprove.conflict_resolver import _weight, resolve_answers


def test_weight_grows_sublinearly():
    assert _weight(0) == 0.0
    assert _weight(9) > _weight(3)
    assert _weight(1000) < 1000  # sublinear


def test_resolve_returns_auto_when_clear_winner():
    # A: 100 appts, B: 2 appts -> A should win clearly
    result = resolve_answers(
        [
            {"answer": "1500 RSD", "appointments": 100},
            {"answer": "2000 RSD", "appointments": 2},
        ]
    )
    assert result["resolution"] == "auto"
    assert result["answer"] == "1500 RSD"


def test_resolve_pending_when_ambiguous():
    result = resolve_answers(
        [
            {"answer": "1500 RSD", "appointments": 100},
            {"answer": "1600 RSD", "appointments": 100},
        ]
    )
    assert result["resolution"] == "pending"
    assert result["answer"] is None
