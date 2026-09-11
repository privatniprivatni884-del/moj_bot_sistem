from datetime import timedelta

from src.father.selfimprove.proactive_kb import _next_retry_delta


def test_next_retry_delta_grows_exponentially():
    assert _next_retry_delta(0) == timedelta(hours=1)
    assert _next_retry_delta(1) == timedelta(hours=2)
    assert _next_retry_delta(2) == timedelta(hours=4)
    assert _next_retry_delta(5) == timedelta(hours=24)  # capped


def test_backoff_cap_respects_env(monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_MAX_RETRY_HOURS", "6")
    assert _next_retry_delta(3) == timedelta(hours=6)
