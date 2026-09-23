"""Backward-compatible re-export of the observability Circuit Breaker v2."""
from __future__ import annotations

from src.father.observability.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitOpenError,
)

__all__ = ["CircuitBreaker", "CircuitBreakerConfig", "CircuitOpenError"]
