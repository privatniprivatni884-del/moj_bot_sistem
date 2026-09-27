from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from groq import AsyncGroq

from src.father.observability import metrics
from src.father.observability.circuit_breaker import CircuitBreaker
from src.father.observability.retry import with_retry
from src.father.observability.timeout import DeadlineContext, DeadlineExceeded

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


def get_groq_client() -> AsyncGroq:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY environment variable is not set")
    return AsyncGroq(api_key=api_key)


async def chat_completion(
    system_prompt: str,
    user_message: str,
    model: str = DEFAULT_GROQ_MODEL,
    temperature: float = 0.1,
    agent_role: str = "llm",
    deadline: DeadlineContext | None = None,
    circuit: CircuitBreaker | None = None,
    retry_metrics: dict | None = None,
    *,
    route: dict | None = None,
    db_cfg: Any | None = None,
) -> str:
    """LLM call with deadline, retry policy (llm), circuit breaker (llm), and metrics.

    Args:
        system_prompt: System prompt
        user_message: User message
        model: Model name (ignored if route is provided)
        temperature: Sampling temperature
        agent_role: Role for metrics labeling
        deadline: Optional deadline context
        circuit: Optional circuit breaker (deprecated, use route)
        retry_metrics: Optional retry metrics dict
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)

    Returns:
        Model response text
    """
    # If route is provided, use it for provider-aware execution
    if route is not None:
        provider = route.get("provider", "groq")
        model = route.get("provider_model_id", model)
        if circuit is None:
            from src.father.observability.circuit_breaker import get_circuit
            circuit = get_circuit(provider)
    elif circuit is None:
        # Default to Groq circuit breaker
        from src.father.observability.circuit_breaker import get_circuit
        circuit = get_circuit("groq")

    start = time.perf_counter()

    async def _call() -> tuple[str, object | None]:
        if circuit is not None:
            circuit.allow()
        client = get_groq_client()
        timeout_s = max(1.0, deadline.remaining) if deadline is not None else 30.0
        async with asyncio.timeout(timeout_s):
            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=temperature,
            )
        return response.choices[0].message.content or "", getattr(response, "usage", None)

    try:
        content, usage = await with_retry(
            _call, component="llm", deadline=deadline, metrics=retry_metrics
        )
        duration = time.perf_counter() - start
        if metrics.metric_enabled():
            provider = route.get("provider", "groq") if route else "groq"
            metrics._llm_requests.labels(agent_role=agent_role, model=model, status="success", provider=provider).inc()
            metrics._llm_duration.labels(agent_role=agent_role, model=model, provider=provider).observe(duration)
            if usage is not None:
                prompt_tokens = getattr(usage, "prompt_tokens", None)
                completion_tokens = getattr(usage, "completion_tokens", None)
                if isinstance(prompt_tokens, int) and prompt_tokens > 0:
                    metrics._llm_tokens.labels(agent_role=agent_role, model=model, direction="input", provider=provider).inc(prompt_tokens)
                if isinstance(completion_tokens, int) and completion_tokens > 0:
                    metrics._llm_tokens.labels(agent_role=agent_role, model=model, direction="output", provider=provider).inc(completion_tokens)
            if circuit is not None:
                circuit.record_success()
        return content
    except DeadlineExceeded:
        if metrics.metric_enabled():
            metrics.timeout_exceeded.labels(component="llm", operation="chat_completion").inc()
        raise
    except Exception as e:
        if metrics.metric_enabled():
            provider = route.get("provider", "groq") if route else "groq"
            metrics._llm_requests.labels(agent_role=agent_role, model=model, status="error", provider=provider).inc()
            metrics._llm_errors.labels(agent_role=agent_role, model=model, error_type=type(e).__name__, provider=provider).inc()
            if circuit is not None:
                circuit.record_error()
        raise
