"""OpenRouter API client (SI-6/7-v1-4 Phase 1).

Implements the same interface as groq_client.chat_completion for provider-aware routing.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any, Optional

import aiohttp

from src.father.observability import metrics

__all__ = ["chat_completion"]


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"


async def chat_completion(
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
    """Execute chat completion via OpenRouter API.

    Args:
        system: System prompt
        user: User prompt
        model: OpenRouter model identifier (e.g., "openai/gpt-4o-mini")
        temperature: Sampling temperature
        agent_role: Role for metrics labeling
        deadline: Optional deadline timestamp
        circuit: Circuit breaker instance
        retry_metrics: Optional retry metrics
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)

    Returns:
        Model response text
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://moj-bot-sistem.local",
        "X-Title": "Moj Bot Sistem",
    }

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
    }

    start = time.perf_counter()
    provider = route.get("provider", "openrouter") if route else "openrouter"

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline - asyncio.get_event_loop().time() if deadline else 30)) as session:
            async with session.post(
                f"{OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status == 401 or resp.status == 403:
                    raise RuntimeError(f"OpenRouter auth failed: {resp.status}")
                if resp.status == 429:
                    raise RuntimeError("OpenRouter rate limited")
                if resp.status >= 500:
                    raise RuntimeError(f"OpenRouter server error: {resp.status}")

                data = await resp.json()

                if "choices" not in data or not data["choices"]:
                    raise RuntimeError(f"OpenRouter unexpected response: {data}")

                content = data["choices"][0]["message"]["content"]

                duration = time.perf_counter() - start
                if metrics.metric_enabled():
                    metrics._llm_requests.labels(agent_role=agent_role, model=model, status="success", provider=provider).inc()
                    metrics._llm_duration.labels(agent_role=agent_role, model=model, provider=provider).observe(duration)
                    # OpenRouter doesn't return token usage in standard format
                    # Could parse from data if available
                if circuit is not None:
                    circuit.record_success()
                return content

    except asyncio.TimeoutError:
        if metrics.metric_enabled():
            metrics.timeout_exceeded.labels(component="llm", operation="chat_completion").inc()
        raise
    except Exception as e:
        if metrics.metric_enabled():
            metrics._llm_requests.labels(agent_role=agent_role, model=model, status="error", provider=provider).inc()
            metrics._llm_errors.labels(agent_role=agent_role, model=model, error_type=type(e).__name__, provider=provider).inc()
        if circuit is not None:
            circuit.record_error()
        raise
