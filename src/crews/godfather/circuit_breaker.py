from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class CircuitBreakerConfig:
    rejection_threshold: float = 0.8
    cost_limit: float = 0.50
    error_threshold: float = 0.10
    window_size: int = 100


class CircuitBreaker:
    def __init__(self, config: CircuitBreakerConfig | None = None):
        self.config = config or CircuitBreakerConfig()
        self._decisions: list[str] = []
        self._errors: int = 0
        self._total_calls: int = 0
        self._daily_cost: float = 0.0
        self._state: str = "closed"
        self._reason: str = ""

    def record_decision(self, status: str) -> None:
        self._decisions.append(status)
        if len(self._decisions) > self.config.window_size:
            self._decisions.pop(0)
        self._check_state()

    def record_cost(self, cost: float) -> None:
        self._daily_cost += cost
        if self._daily_cost > self.config.cost_limit:
            self._state = "open"
            self._reason = f"cost_limit_exceeded: {self._daily_cost:.4f} > {self.config.cost_limit}"

    def record_error(self) -> None:
        self._errors += 1
        self._total_calls += 1
        self._check_state()

    def record_success(self) -> None:
        self._total_calls += 1
        self._check_state()

    def _check_state(self) -> None:
        if len(self._decisions) >= 10:
            rejected = sum(1 for d in self._decisions if d == "rejected")
            rate = rejected / len(self._decisions)
            if rate > self.config.rejection_threshold:
                self._state = "open"
                self._reason = f"rejection_rate: {rate:.2f} > {self.config.rejection_threshold}"
                return
        if self._total_calls >= 10:
            err_rate = self._errors / self._total_calls
            if err_rate > self.config.error_threshold:
                self._state = "open"
                self._reason = f"error_rate: {err_rate:.2f} > {self.config.error_threshold}"
                return
        self._state = "closed"
        self._reason = ""

    def status(self) -> dict:
        return {
            "state": self._state,
            "reason": self._reason,
            "daily_cost": self._daily_cost,
            "cost_limit": self.config.cost_limit,
            "total_decisions": len(self._decisions),
        }
