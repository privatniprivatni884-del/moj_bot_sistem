# src/father/botops/model_router.py
from __future__ import annotations

import logging
import os
import time
from typing import Any, List, Optional

from src.father.botops.dataclasses import (
    ModelEndpoint,
    ModelTier,
    NoModelAvailableError,
    UsageTracker,
)
from src.father.botops.providers import (
    call_groq,
    call_ollama,
    call_openrouter,
    call_together,
)
from src.father.observability import metrics
from src.father.observability.circuit_breaker import get_circuit

logger = logging.getLogger(__name__)


class ModelRouter:
    def __init__(self,
                 model_chain: List[ModelEndpoint] = None,
                 db_cfg: Any = None,
                 config: dict = None):
        self.model_chain = model_chain or []
        self.usage = UsageTracker()
        self.current_tier = ModelTier.FREE_FAST
        self.manual_override: Optional[ModelEndpoint] = None
        self.manual_override_until: Optional[float] = None
        self.db_cfg = db_cfg
        self.config = config or {}
        self._health_check_interval = self.config.get("health_check_interval_seconds", 300)

        self.circuits = {
            "groq": get_circuit("groq"),
            "openrouter": get_circuit("openrouter"),
            "together": get_circuit("together"),
            "ollama": get_circuit("ollama"),
        }
        self.metrics = metrics

    def get_available_model(self,
                           required_tier: ModelTier = None,
                           min_tokens: int = 0,
                           need_tools: bool = False,
                           need_json: bool = False,
                           prefer_speed: bool = True,
                           free_only: bool = False) -> ModelEndpoint:
        self.usage.reset_day_if_needed()

        if self.manual_override and self._is_override_valid():
            if self.usage.has_capacity(self.manual_override.name,
                                       self._get_api_key(self.manual_override),
                                       self.manual_override.daily_limit):
                return self.manual_override

        min_tier = required_tier or self.current_tier
        candidates = []

        for model in self.model_chain:
            if model.tier < min_tier:
                continue
            if not model.enabled:
                continue
            if model.max_tokens < min_tokens:
                continue
            if need_tools and not model.supports_tools:
                continue
            if need_json and not model.supports_json_mode:
                continue
            if free_only and not model.free:
                continue

            circuit = self.circuits.get(model.provider)
            if circuit:
                if getattr(circuit, '_state', 'closed') == 'open':
                    continue

            if not model._healthy:
                continue

            if model._rate_limit_remaining is not None and model._rate_limit_remaining <= 0:
                if time.time() < model._rate_limit_reset:
                    continue

            api_keys = self._get_api_keys(model)
            if not any(self.usage.has_capacity(model.name, k, model.daily_limit) for k in api_keys):
                continue

            candidates.append(model)

        if not candidates:
            if free_only:
                return self.get_available_model(
                    required_tier=required_tier, min_tokens=min_tokens,
                    need_tools=need_tools, need_json=need_json,
                    prefer_speed=prefer_speed, free_only=False
                )
            raise NoModelAvailableError(
                f"No model available for tier >= {min_tier.name}"
            )

        candidates.sort(key=lambda m: (
            m.tier.value, m.priority,
            0 if prefer_speed and m.provider == "groq" else 1
        ))

        selected = candidates[0]
        if selected.tier > self.current_tier:
            self.current_tier = selected.tier
            self._emit_tier_escalation(selected)

        return selected

    def _get_api_keys(self, model: ModelEndpoint) -> List[str]:
        env_val = os.environ.get(model.api_key_env, "")
        if not env_val:
            return ["default"]
        return [k.strip() for k in env_val.split(",") if k.strip()]

    def _get_api_key(self, model: ModelEndpoint) -> str:
        for key in self._get_api_keys(model):
            if self.usage.has_capacity(model.name, key, model.daily_limit):
                return key
        return self._get_api_keys(model)[0]

    def _is_override_valid(self) -> bool:
        if self.manual_override_until is None:
            return True
        return time.time() < self.manual_override_until

    def _emit_tier_escalation(self, model: ModelEndpoint):
        logger.warning("TIER ESCALATION: %s -> %s (model: %s)",
            ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
            model.tier.name, model.name)
        if self.metrics.metric_enabled():
            self.metrics.llm_tier_escalation.labels(
                from_tier=ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
                to_tier=model.tier.name, model=model.name
            ).inc()

    async def chat_completion(self,
                             system_prompt: str,
                             user_message: str,
                             model: ModelEndpoint = None,
                             temperature: float = 0.1,
                             agent_role: str = "botops",
                             deadline_seconds: float = 30.0,
                             **kwargs) -> tuple[str, dict]:
        """
        Execute chat completion with selected model.
        Returns: (content: str, usage: dict)
        """
        if model is None:
            model = self.get_available_model()

        api_key = self._get_api_key(model)

        circuit = self.circuits.get(model.provider)

        if model.provider == "groq":
            return await call_groq(model, api_key, system_prompt, user_message,
                                  temperature, agent_role, deadline_seconds,
                                  circuit, self.db_cfg, self.usage)
        elif model.provider == "openrouter":
            return await call_openrouter(model, api_key, system_prompt, user_message,
                                        temperature, agent_role, deadline_seconds,
                                        circuit, self.db_cfg, self.usage)
        elif model.provider == "together":
            return await call_together(model, api_key, system_prompt, user_message,
                                      temperature, agent_role, deadline_seconds,
                                      circuit, self.db_cfg, self.usage)
        elif model.provider == "ollama":
            return await call_ollama(model, system_prompt, user_message,
                                    temperature, agent_role, deadline_seconds,
                                    self.db_cfg, self.usage)
        else:
            raise ValueError(f"Unknown provider: {model.provider}")

    def get_cost_report(self) -> dict:
        """Generate cost report for dashboard"""
        total_cost = 0.0
        by_model = {}

        for (model_name, api_key, day), count in self.usage.counts.items():
            model = next((m for m in self.model_chain if m.name == model_name), None)
            if not model:
                continue

            tokens_in = self.usage.tokens_in.get((model_name, api_key, day), 0)
            tokens_out = self.usage.tokens_out.get((model_name, api_key, day), 0)
            cost = (tokens_in / 1000) * model.cost_per_1k_input + \
                   (tokens_out / 1000) * model.cost_per_1k_output

            total_cost += cost
            by_model[model_name] = {
                "requests": count,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "cost_usd": round(cost, 6),
                "tier": model.tier.name,
            }

        return {
            "total_cost_usd": round(total_cost, 6),
            "by_model": by_model,
            "current_tier": self.current_tier.name,
            "manual_override": self.manual_override.name if self.manual_override else None,
        }

    def force_tier(self, tier: ModelTier, duration_seconds: float = None):
        """Manual override for complex tasks"""
        self.current_tier = tier
        if duration_seconds:
            self.manual_override_until = time.time() + duration_seconds
        else:
            self.manual_override_until = None

    def clear_override(self):
        """Return to automatic mode"""
        self.manual_override = None
        self.manual_override_until = None
        self.current_tier = ModelTier.FREE_FAST


# Minimal CLI entry point
if __name__ == "__main__":
    from src.father.botops.cli import main
    main()
