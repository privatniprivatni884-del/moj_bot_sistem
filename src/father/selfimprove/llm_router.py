"""Provider-aware LLM router (SI-6/7-v1-4 Phase 1).

Routes requests to appropriate provider adapter based on model registry.
"""
from __future__ import annotations

from typing import Any, Optional

from src.father.groq_client import chat_completion as groq_chat_completion
from src.father.observability.circuit_breaker import get_circuit
from src.father.selfimprove.model_registry import get_route_descriptor, get_selectable_routes


class LLMRouter:
    """Routes LLM requests to appropriate provider adapters."""

    def __init__(self, db_cfg) -> None:
        self.db_cfg = db_cfg

    async def chat_completion(
        self,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.0,
        agent_role: str = "default",
        deadline: Optional[float] = None,
        circuit: Optional[Any] = None,
        retry_metrics: Optional[Any] = None,
        *,
        route: Optional[dict] = None,
        db_cfg: Optional[Any] = None,
    ) -> str:
        """Execute chat completion with provider-aware routing.

        Args:
            system: System prompt
            user: User prompt
            model: Model name (must exist in registry)
            temperature: Sampling temperature
            agent_role: Role for metrics labeling
            deadline: Optional deadline timestamp
            circuit: Optional circuit breaker (deprecated, use route)
            retry_metrics: Optional retry metrics
            route: Optional pre-resolved route descriptor (keyword-only)
            db_cfg: Optional DB config (keyword-only)

        Returns:
            Model response text
        """
        # If route is provided, use it directly (backward compat for direct calls)
        if route is not None:
            provider = route.get("provider", "groq")
        else:
            # Resolve route from model name
            route = await get_route_descriptor(self.db_cfg, model)
            if route is None:
                # Fallback to selectable routes (canary/active)
                selectable = await get_selectable_routes(self.db_cfg)
                for r in selectable:
                    if r["model_name"] == model:
                        route = r
                        break
                if route is None:
                    raise ValueError(f"Model {model} not found in registry or not selectable")
            provider = route.get("provider", "groq")

        # Get circuit breaker for provider
        cb = get_circuit(provider)

        # Check if circuit allows
        cb.allow()

        try:
            if provider == "groq":
                result = await groq_chat_completion(
                    system=system,
                    user=user,
                    model=route.get("provider_model_id", model),
                    temperature=temperature,
                    agent_role=agent_role,
                    deadline=deadline,
                    circuit=cb,
                    retry_metrics=retry_metrics,
                )
            elif provider == "openrouter":
                # Import here to avoid circular dependency
                from src.father.selfimprove.openrouter_client import (
                    chat_completion as openrouter_chat,
                )
                result = await openrouter_chat(
                    system=system,
                    user=user,
                    model=route.get("provider_model_id", model),
                    temperature=temperature,
                    agent_role=agent_role,
                    deadline=deadline,
                    circuit=cb,
                    retry_metrics=retry_metrics,
                )
            else:
                raise ValueError(f"Unknown provider: {provider}")

            # Record success
            cb.record_success()
            return result

        except Exception:
            cb.record_error()
            raise


# Global router instance (initialized at startup)
_router: LLMRouter | None = None


def init_router(db_cfg) -> LLMRouter:
    """Initialize global router instance."""
    global _router
    _router = LLMRouter(db_cfg)
    return _router


def get_router() -> LLMRouter:
    """Get global router instance."""
    if _router is None:
        raise RuntimeError("Router not initialized. Call init_router() first.")
    return _router
