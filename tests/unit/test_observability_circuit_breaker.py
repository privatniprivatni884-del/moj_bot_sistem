# tests/unit/test_observability_circuit_breaker.py
from __future__ import annotations

import pytest

from src.father.observability.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
)


@pytest.mark.asyncio
async def test_backward_compat_positional_config():
    # Old form CircuitBreaker(CircuitBreakerConfig()) must work (weekly_review.py:76 + 4 old tests)
    cb = CircuitBreaker(CircuitBreakerConfig())
    assert cb.status()["state"] == "closed"
    assert cb.status()["daily_cost"] == 0.0


@pytest.mark.asyncio
async def test_named_instance_sets_label():
    cb = CircuitBreaker("llm", CircuitBreakerConfig())
    assert cb.status()["state"] == "closed"


def test_closed_to_open_on_rejection_rate():
    cb = CircuitBreaker(CircuitBreakerConfig(rejection_threshold=0.5, window_size=6))
    for _ in range(6):
        cb.record_decision("rejected")
    assert cb.status()["state"] == "open"
    assert "rejection_rate" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_cost_limit_opens():
    cb = CircuitBreaker(CircuitBreakerConfig(cost_limit=1.0))
    cb.record_cost(1.5)
    assert cb.status()["state"] == "open"
    assert "cost_limit_exceeded" in cb.status()["reason"]


def test_open_goes_half_open_after_recovery_timeout():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6, recovery_timeout_seconds=0,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    # No pre-allow "open" assert here: status() lazy-recovers at recovery_timeout_seconds=0,
    # so it would already report half_open. OPEN-state observability is covered by
    # test_allow_raises_when_open_no_timeout_elapsed (the 60s test).
    # allow() triggers transition to HALF_OPEN when recovery time elapsed
    allowed = cb.allow()
    assert cb.status()["state"] == "half_open"
    assert allowed is True


def test_half_open_closes_after_success_threshold():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6,
        recovery_timeout_seconds=0, half_open_success_threshold=2,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    cb.allow()  # -> half_open
    cb.record_success()
    cb.record_success()
    assert cb.status()["state"] == "closed"


def test_half_open_reopens_on_probe_failure():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6,
        recovery_timeout_seconds=0, half_open_success_threshold=2,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    cb.allow()  # -> half_open
    cb.record_error()
    # At recovery_timeout_seconds=0 the reopened OPEN state is already due
    # for recovery, so status() observes half_open; assert the observable
    # reopen facts instead (OPEN darkness is covered by the 60s test).
    assert cb.status()["reason"] == "half_open_probe_failed"
    assert cb.status()["state"] == "half_open"
    assert cb.allow() is True


def test_allow_raises_when_open_no_timeout_elapsed():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6, recovery_timeout_seconds=60,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    # recovery_timeout_seconds huge -> still OPEN (CircuitOpenError subclasses RuntimeError)
    with pytest.raises(RuntimeError):
        cb.allow()
    assert cb.status()["state"] == "open"
