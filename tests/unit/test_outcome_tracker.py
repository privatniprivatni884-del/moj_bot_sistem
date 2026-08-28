from unittest.mock import patch

from src.father.selfimprove.outcome_tracker import (
    _classify_outcome,
    _count_questions_after,
    _count_questions_before,
    get_decisions_ready_for_measurement,
    measure_outcome,
)


def test_import_smoke():
    assert callable(_count_questions_before)
    assert callable(_count_questions_after)
    assert callable(measure_outcome)
    assert callable(get_decisions_ready_for_measurement)


def test_classify_outcome_improved():
    assert _classify_outcome(reduction=0.35, p_value=0.01) == "improved"


def test_classify_outcome_worsened():
    assert _classify_outcome(reduction=-0.25, p_value=0.01) == "worsened"


def test_classify_outcome_no_change():
    assert _classify_outcome(reduction=0.05, p_value=0.30) == "no_change"


def test_classify_outcome_insufficient_data():
    assert _classify_outcome(reduction=0.5, p_value=0.01, before_count=3) == "insufficient_data"


def test_get_windows_from_env():
    with patch.dict("os.environ", {"OUTCOME_WINDOWS_DAYS": "1,7,30"}):
        from src.father.selfimprove.outcome_tracker import get_windows
        assert get_windows() == [1, 7, 30]


def test_get_windows_default():
    import os
    os.environ.pop("OUTCOME_WINDOWS_DAYS", None)
    from src.father.selfimprove.outcome_tracker import get_windows
    assert get_windows() == [1, 7, 30, 90]
