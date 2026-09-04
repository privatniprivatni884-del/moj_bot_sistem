import pytest

from src.father.selfimprove.optimizer_metrics import (
    DEFAULT_ROI_TARGET,
    compute_overhead,
    compute_roi,
    compute_savings,
    should_alert_roi,
)


def test_savings():
    assert compute_savings(0.05, 0.02, 1000) == pytest.approx(30.0)

def test_overhead():
    assert compute_overhead(5.0, 3.0, 1.0, 2.0) == 11.0

def test_roi():
    assert compute_roi(30.0, 10.0) == pytest.approx(3.0)

def test_alert_thresholds():
    assert DEFAULT_ROI_TARGET == 3.0
    assert not should_alert_roi(3.0)
    assert should_alert_roi(1.4)   # below 1.5 -> alert
    assert should_alert_roi(0.9)   # below 1.0 -> alert
