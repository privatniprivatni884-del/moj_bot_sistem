"""Circuit breaker with HALF_OPEN state (SI-6/7 v1-10)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

try:
    from prometheus_client import CollectorRegistry as _CR  # noqa: N814
except ImportError:  # pragma: no cover
    _CR = type  # type: ignore[assignment]

from src.father.observability import metrics

__all__ = ["CircuitBreakerConfig", "CircuitBreaker", "CircuitOpenError", "get_circuit"]


class CircuitOpenError(RuntimeError):
    pass


@dataclass
class CircuitBreakerConfig:
    rejection_threshold: float = 0.8
    error_threshold: float = 0.10
    cost_limit: float = 0.50
    window_size: int = 100
    half_open_probe_count: int = 3
    half_open_success_threshold: int = 2
    recovery_timeout_seconds: int = 60


class CircuitBreaker:
    _STATE_CLOSED = "closed"
    _STATE_OPEN = "open"
    _STATE_HALF_OPEN = "half_open"

    def __init__(
        self,
        name: str | None = None,
        config: CircuitBreakerConfig | None = None,
        registry: Any = None,
        *,
        circuit_name: str | None = None,
    ) -> None:
        # Backward-compat: CircuitBreaker(CircuitBreakerConfig()) — config positional
        if isinstance(name, CircuitBreakerConfig):
            config = name
            name = None
        self._name = circuit_name or name or "default"
        self.config = config or CircuitBreakerConfig()
        self._decisions: list[str] = []
        self._errors = 0
        self._total_calls = 0
        self._daily_cost = 0.0
        self._state = self._STATE_CLOSED
        self._reason = ""
        self._opened_at: float | None = None
        self._half_open_probes = 0
        self._half_open_successes = 0
        self._registry = registry or metrics.REGISTRY
        self._emit_metrics()

    def _emit_metrics(self) -> None:
        if not metrics.metric_enabled():
            return
        code = {"closed": 0, "half_open": 1, "open": 2}.get(self._state, 0)
        metrics.cb_state.labels(circuit_name=self._name).set(code)

    def _record_probe(self, result: str) -> None:
        if metrics.metric_enabled():
            metrics.cb_probes.labels(circuit_name=self._name, result=result).inc()

    def _record_rejection(self, reason: str) -> None:
        if metrics.metric_enabled():
            metrics.cb_rejections.labels(circuit_name=self._name, reason=reason).inc()

    def _maybe_recover(self) -> bool:
        if self._state != self._STATE_OPEN:
            return False
        if self._opened_at is None:
            self._opened_at = time.time()
        if time.time() - self._opened_at >= self.config.recovery_timeout_seconds:
            self._state = self._STATE_HALF_OPEN
            self._half_open_probes = 0
            self._half_open_successes = 0
            self._emit_metrics()
            return True
        return False

    def allow(self) -> bool:
        if self._maybe_recover():
            return True
        if self._state == self._STATE_OPEN:
            self._record_rejection("open")
            raise CircuitOpenError(
                f"circuit '{self._name}' open: {self._reason} "
                f"(retry in {self.config.recovery_timeout_seconds - (time.time() - self._opened_at):.0f}s)"
            )
        if self._state == self._STATE_HALF_OPEN:
            self._half_open_probes += 1
            if self._half_open_probes <= self.config.half_open_probe_count:
                return True
            self._record_rejection("half_open_probe_limit")
            raise CircuitOpenError(f"circuit '{self._name}' half-open probe limit reached")
        return True

    def record_decision(self, status: str) -> None:
        self._decisions.append(status)
        if len(self._decisions) > self.config.window_size:
            self._decisions.pop(0)
        if self._state == self._STATE_OPEN:
            return
        if self._state == self._STATE_HALF_OPEN:
            # decisions in half-open count toward success/failure
            if status == "rejected":
                self._state = self._STATE_OPEN
                self._opened_at = time.time()
                self._reason = "half_open_probe_rejected"
                self._record_probe("fail")
            else:
                self._half_open_successes += 1
                self._record_probe("success")
                if self._half_open_successes >= self.config.half_open_success_threshold:
                    self._state = self._STATE_CLOSED
                    self._reason = ""
                    self._opened_at = None
            self._emit_metrics()
            return
        rejected = sum(1 for d in self._decisions if d == "rejected")
        rate = rejected / len(self._decisions)
        if rate > self.config.rejection_threshold:
            self._state = self._STATE_OPEN
            self._reason = f"rejection_rate: {rate:.2f} > {self.config.rejection_threshold}"
            self._opened_at = time.time()
        self._emit_metrics()

    def record_cost(self, cost: float) -> None:
        self._daily_cost += cost
        if self._daily_cost > self.config.cost_limit and self._state != self._STATE_OPEN:
            self._state = self._STATE_OPEN
            self._reason = f"cost_limit_exceeded: {self._daily_cost:.4f} > {self.config.cost_limit}"
            self._opened_at = time.time()
        self._emit_metrics()

    def record_error(self) -> None:
        self._errors += 1
        self._total_calls += 1
        if self._state == self._STATE_HALF_OPEN:
            self._record_probe("fail")
            self._state = self._STATE_OPEN
            self._reason = "half_open_probe_failed"
            self._opened_at = time.time()
            self._emit_metrics()
            return
        self._check_error_rate()

    def record_success(self) -> None:
        self._total_calls += 1
        if self._state == self._STATE_HALF_OPEN:
            self._half_open_successes += 1
            self._record_probe("success")
            if self._half_open_successes >= self.config.half_open_success_threshold:
                self._state = self._STATE_CLOSED
                self._reason = ""
                self._opened_at = None
            self._emit_metrics()
            return
        self._check_error_rate()

    def _check_error_rate(self) -> None:
        if self._total_calls < 10:
            return
        err_rate = self._errors / self._total_calls
        if err_rate > self.config.error_threshold and self._state not in (self._STATE_OPEN, self._STATE_HALF_OPEN):
            self._state = self._STATE_OPEN
            self._reason = f"error_rate: {err_rate:.2f} > {self.config.error_threshold}"
            self._opened_at = time.time()
        self._emit_metrics()

    def force_open(self, reason: str = "forced") -> None:
        """Force the circuit breaker into OPEN state."""
        self._state = self._STATE_OPEN
        self._reason = reason
        self._opened_at = time.time()
        self._emit_metrics()

    @property
    def is_open(self) -> bool:
        """Check if circuit breaker is in OPEN state."""
        self._maybe_recover()
        return self._state == self._STATE_OPEN

    def status(self) -> dict:
        self._maybe_recover()
        timeout_remaining = 0.0
        if self._state == self._STATE_OPEN and self._opened_at is not None:
            timeout_remaining = max(
                0.0, self.config.recovery_timeout_seconds - (time.time() - self._opened_at)
            )
        return {
            "state": self._state,
            "reason": self._reason,
            "daily_cost": self._daily_cost,
            "cost_limit": self.config.cost_limit,
            "total_decisions": len(self._decisions),
            "timeout_remaining": timeout_remaining,
        }


# Global singleton registry for provider-level circuit breakers
_circuit_registry: dict[str, CircuitBreaker] = {}


def get_circuit(name: str, config: CircuitBreakerConfig | None = None) -> CircuitBreaker:
    """Get or create a process-wide singleton circuit breaker for a provider.

    Args:
        name: Provider name (e.g., "groq", "openrouter")
        config: Optional config; uses default if not provided.

    Returns:
        CircuitBreaker singleton for the given name.
    """
    if name not in _circuit_registry:
        _circuit_registry[name] = CircuitBreaker(circuit_name=name, config=config)
    return _circuit_registry[name]
