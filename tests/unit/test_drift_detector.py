# tests/unit/test_drift_detector.py
from src.father.selfimprove.drift_detector import (
    drift_alert_ks,
    fallback_rate_alert,
)


def test_fallback_rate():
    assert not fallback_rate_alert(5, 100)
    assert fallback_rate_alert(12, 100)

def test_ks_same_distribution(capsys):
    a = [0.5] * 50
    b = [0.5] * 50
    assert not drift_alert_ks(a, b, p_threshold=0.01)

def test_ks_different_distribution():
    a = [0.1] * 50
    b = [0.9] * 50
    assert drift_alert_ks(a, b, p_threshold=0.01)
