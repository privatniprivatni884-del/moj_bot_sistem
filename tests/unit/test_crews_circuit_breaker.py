from __future__ import annotations

import pytest

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig


@pytest.mark.asyncio
async def test_initial_status_is_closed():
    cb = CircuitBreaker(CircuitBreakerConfig())
    status = cb.status()
    assert status["state"] == "closed"


@pytest.mark.asyncio
async def test_high_rejection_rate_opens():
    cb = CircuitBreaker(CircuitBreakerConfig(rejection_threshold=0.5))
    # 9 rejected out of 10 = 90% > 50%
    for _ in range(9):
        cb.record_decision("rejected")
    cb.record_decision("approved")

    assert cb.status()["state"] == "open"
    assert "rejection" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_cost_limit():
    cb = CircuitBreaker(CircuitBreakerConfig(cost_limit=1.0))
    cb.record_cost(1.5)
    assert cb.status()["state"] == "open"
    assert "cost" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_error_rate():
    cb = CircuitBreaker(CircuitBreakerConfig(error_threshold=0.1))
    for _ in range(2):
        cb.record_error()
    for _ in range(8):
        cb.record_success()
    assert cb.status()["state"] == "open"
