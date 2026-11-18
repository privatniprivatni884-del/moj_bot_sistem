# src/father/botops/dataclasses.py
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import IntEnum


class ModelTier(IntEnum):
    FREE_FAST = 1
    FREE_LOCAL = 2
    CHEAP_PAID = 3
    PREMIUM = 4


@dataclass
class ModelEndpoint:
    name: str
    tier: ModelTier
    provider: str
    model_id: str
    api_base: str
    api_key_env: str
    daily_limit: int
    rpm_limit: int
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    max_tokens: int = 4096
    supports_tools: bool = True
    supports_json_mode: bool = True
    priority: int = 1
    enabled: bool = True
    free: bool = False
    _healthy: bool = True
    _last_health_check: float = 0
    _rate_limit_remaining: int = 0
    _rate_limit_reset: float = 0


@dataclass
class UsageTracker:
    counts: dict = field(default_factory=dict)
    tokens_in: dict = field(default_factory=dict)
    tokens_out: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    last_reset: dict = field(default_factory=dict)

    def _day_key(self) -> str:
        return date.today().isoformat()

    def _composite_key(self, model_name: str, api_key: str) -> tuple:
        return (model_name, api_key, self._day_key())

    def get_usage(self, model_name: str, api_key: str) -> dict:
        key = self._composite_key(model_name, api_key)
        return {
            "count": self.counts.get(key, 0),
            "tokens_in": self.tokens_in.get(key, 0),
            "tokens_out": self.tokens_out.get(key, 0),
            "errors": self.errors.get(key, 0),
        }

    def has_capacity(self, model_name: str, api_key: str, daily_limit: int) -> bool:
        usage = self.get_usage(model_name, api_key)
        return usage["count"] < daily_limit

    def record_request(self, model_name: str, api_key: str,
                       tokens_in: int = 0, tokens_out: int = 0, error: bool = False):
        key = self._composite_key(model_name, api_key)
        self.counts[key] = self.counts.get(key, 0) + 1
        self.tokens_in[key] = self.tokens_in.get(key, 0) + tokens_in
        self.tokens_out[key] = self.tokens_out.get(key, 0) + tokens_out
        if error:
            self.errors[key] = self.errors.get(key, 0) + 1

    def reset_day_if_needed(self):
        today = self._day_key()
        keys_to_remove = [k for k in self.counts.keys() if k[2] != today]
        for k in keys_to_remove:
            self.counts.pop(k, None)
            self.tokens_in.pop(k, None)
            self.tokens_out.pop(k, None)
            self.errors.pop(k, None)


class NoModelAvailableError(Exception):
    pass
