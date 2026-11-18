# src/father/botops/providers.py
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import aiohttp

from src.father.botops.dataclasses import ModelEndpoint
from src.father.observability import metrics
from src.father.observability.circuit_breaker import CircuitBreaker
from src.father.observability.retry import with_retry
from src.father.observability.timeout import DeadlineContext

logger = logging.getLogger(__name__)


async def call_groq(
    model: ModelEndpoint,
    api_key: str,
    system_prompt: str,
    user_message: str,
    temperature: float,
    agent_role: str,
    deadline_seconds: float,
    circuit: CircuitBreaker | None,
    db_cfg: Any,
    usage,
) -> tuple[str, dict]:
    from groq import AsyncGroq

    client = AsyncGroq(api_key=api_key)
    deadline = DeadlineContext(time.time() + deadline_seconds)

    async def _call():
        if circuit:
            circuit.allow()
        async with asyncio.timeout(deadline.remaining):
            response = await client.chat.completions.create(
                model=model.model_id,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=temperature,
            )
        return response.choices[0].message.content or "", getattr(response, "usage", None)

    start = time.perf_counter()
    try:
        content, usage_obj = await with_retry(_call, component="llm", deadline=deadline)
        duration = time.perf_counter() - start

        tokens_in = getattr(usage_obj, "prompt_tokens", 0) if usage_obj else 0
        tokens_out = getattr(usage_obj, "completion_tokens", 0) if usage_obj else 0
        usage.record_request(model.name, api_key, tokens_in, tokens_out)

        if metrics.metric_enabled():
            metrics._llm_requests.labels(
                agent_role=agent_role, model=model.name, status="success", provider="groq"
            ).inc()
            metrics._llm_duration.labels(
                agent_role=agent_role, model=model.name, provider="groq"
            ).observe(duration)
            if tokens_in > 0:
                metrics._llm_tokens.labels(
                    agent_role=agent_role, model=model.name, direction="input", provider="groq"
                ).inc(tokens_in)
            if tokens_out > 0:
                metrics._llm_tokens.labels(
                    agent_role=agent_role, model=model.name, direction="output", provider="groq"
                ).inc(tokens_out)
            if circuit:
                circuit.record_success()

        if db_cfg:
            await _log_cost(model, tokens_in, tokens_out, duration, True, agent_role, db_cfg)

        return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}

    except Exception as e:
        usage.record_request(model.name, api_key, error=True)
        if circuit:
            circuit.record_error()
        if metrics.metric_enabled():
            metrics._llm_requests.labels(
                agent_role=agent_role, model=model.name, status="error", provider="groq"
            ).inc()
            metrics._llm_errors.labels(
                agent_role=agent_role, model=model.name,
                error_type=type(e).__name__, provider="groq"
            ).inc()
        if db_cfg:
            await _log_cost(model, 0, 0, time.perf_counter() - start, False, agent_role, db_cfg, str(e))
        raise


async def call_openrouter(
    model: ModelEndpoint,
    api_key: str,
    system_prompt: str,
    user_message: str,
    temperature: float,
    agent_role: str,
    deadline_seconds: float,
    circuit: CircuitBreaker | None,
    db_cfg: Any,
    usage,
) -> tuple[str, dict]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://moj-bot-sistem.local",
        "X-Title": "Moj Bot Sistem - BotOps",
    }
    payload = {
        "model": model.model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": temperature,
    }
    start = time.perf_counter()

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline_seconds)) as session:
            if circuit:
                circuit.allow()
            async with session.post(
                f"{model.api_base}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                _parse_rate_limit_headers(model, dict(resp.headers))

                if resp.status == 429:
                    raise Exception("OpenRouter rate limited")
                if resp.status >= 400:
                    text = await resp.text()
                    raise Exception(f"OpenRouter {resp.status}: {text}")

                data = await resp.json()

                if "choices" not in data or not data["choices"]:
                    raise Exception(f"Unexpected response: {data}")

                content = data["choices"][0]["message"]["content"]

                usage_data = data.get("usage", {})
                tokens_in = usage_data.get("prompt_tokens", 0)
                tokens_out = usage_data.get("completion_tokens", 0)

                usage.record_request(model.name, api_key, tokens_in, tokens_out)

                if metrics.metric_enabled():
                    duration = time.perf_counter() - start
                    metrics._llm_requests.labels(
                        agent_role=agent_role, model=model.name, status="success", provider="openrouter"
                    ).inc()
                    metrics._llm_duration.labels(
                        agent_role=agent_role, model=model.name, provider="openrouter"
                    ).observe(duration)
                    if circuit:
                        circuit.record_success()

                if db_cfg:
                    await _log_cost(model, tokens_in, tokens_out,
                                  time.perf_counter() - start, True, agent_role, db_cfg)

                return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}

    except Exception as e:
        usage.record_request(model.name, api_key, error=True)
        if circuit:
            circuit.record_error()
        if metrics.metric_enabled():
            metrics._llm_requests.labels(
                agent_role=agent_role, model=model.name, status="error", provider="openrouter"
            ).inc()
            metrics._llm_errors.labels(
                agent_role=agent_role, model=model.name,
                error_type=type(e).__name__, provider="openrouter"
            ).inc()
        if db_cfg:
            await _log_cost(model, 0, 0, time.perf_counter() - start, False, agent_role, db_cfg, str(e))
        raise


async def call_together(
    model: ModelEndpoint,
    api_key: str,
    system_prompt: str,
    user_message: str,
    temperature: float,
    agent_role: str,
    deadline_seconds: float,
    circuit: CircuitBreaker | None,
    db_cfg: Any,
    usage,
) -> tuple[str, dict]:
    """Together AI - same pattern as OpenRouter"""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model.model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": temperature,
    }
    start = time.perf_counter()

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline_seconds)) as session:
            if circuit:
                circuit.allow()
            async with session.post(
                f"{model.api_base}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status == 429:
                    raise Exception("Together rate limited")
                if resp.status >= 400:
                    text = await resp.text()
                    raise Exception(f"Together {resp.status}: {text}")

                data = await resp.json()
                content = data["choices"][0]["message"]["content"]
                usage_data = data.get("usage", {})
                tokens_in = usage_data.get("prompt_tokens", 0)
                tokens_out = usage_data.get("completion_tokens", 0)

                usage.record_request(model.name, api_key, tokens_in, tokens_out)

                if metrics.metric_enabled():
                    duration = time.perf_counter() - start
                    metrics._llm_requests.labels(
                        agent_role=agent_role, model=model.name, status="success", provider="together"
                    ).inc()
                    metrics._llm_duration.labels(
                        agent_role=agent_role, model=model.name, provider="together"
                    ).observe(duration)
                    if circuit:
                        circuit.record_success()

                if db_cfg:
                    await _log_cost(model, tokens_in, tokens_out,
                                  time.perf_counter() - start, True, agent_role, db_cfg)

                return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}
    except Exception:
        usage.record_request(model.name, api_key, error=True)
        if circuit:
            circuit.record_error()
        if metrics.metric_enabled():
            metrics._llm_requests.labels(
                agent_role=agent_role, model=model.name, status="error", provider="together"
            ).inc()
        raise


async def call_ollama(
    model: ModelEndpoint,
    system_prompt: str,
    user_message: str,
    temperature: float,
    agent_role: str,
    deadline_seconds: float,
    db_cfg: Any,
    usage,
) -> tuple[str, dict]:
    payload = {
        "model": model.model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": temperature,
        "stream": False,
    }
    start = time.perf_counter()

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline_seconds)) as session:
            async with session.post(
                f"{model.api_base}/chat/completions",
                json=payload,
            ) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    raise Exception(f"Ollama {resp.status}: {text}")

                data = await resp.json()
                content = data["message"]["content"]

                tokens_in = len(system_prompt + user_message) // 4
                tokens_out = len(content) // 4

                usage.record_request(model.name, "default", tokens_in, tokens_out)

                if metrics.metric_enabled():
                    duration = time.perf_counter() - start
                    metrics._llm_requests.labels(
                        agent_role=agent_role, model=model.name, status="success", provider="ollama"
                    ).inc()
                    metrics._llm_duration.labels(
                        agent_role=agent_role, model=model.name, provider="ollama"
                    ).observe(duration)

                return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}
    except Exception:
        usage.record_request(model.name, "default", error=True)
        if metrics.metric_enabled():
            metrics._llm_requests.labels(
                agent_role=agent_role, model=model.name, status="error", provider="ollama"
            ).inc()
        raise


def _parse_rate_limit_headers(model: ModelEndpoint, response_headers: dict):
    remaining = response_headers.get("x-ratelimit-remaining") or \
               response_headers.get("x-rate-limit-remaining") or \
               response_headers.get("ratelimit-remaining")
    reset = response_headers.get("x-ratelimit-reset") or \
           response_headers.get("x-rate-limit-reset") or \
           response_headers.get("ratelimit-reset")
    limit = response_headers.get("x-ratelimit-limit") or \
           response_headers.get("x-rate-limit-limit") or \
           response_headers.get("ratelimit-limit")

    if remaining is not None:
        try:
            model._rate_limit_remaining = int(remaining)
        except ValueError:
            pass
    if reset is not None:
        try:
            reset_val = int(reset)
            if reset_val > 1e10:
                model._rate_limit_reset = reset_val / 1000
            elif reset_val > 1e9:
                model._rate_limit_reset = reset_val
            else:
                model._rate_limit_reset = time.time() + reset_val
        except ValueError:
            pass
    if limit is not None:
        try:
            model.rpm_limit = int(limit)
        except ValueError:
            pass


async def _log_cost(
    model: ModelEndpoint,
    tokens_in: int,
    tokens_out: int,
    duration: float,
    success: bool,
    agent_role: str,
    db_cfg: Any,
    error_msg: str = None
):
    if not db_cfg:
        return

    from src.database import get_sessionmaker
    from src.models.father import AiCostLog

    cost = (tokens_in / 1000) * model.cost_per_1k_input + \
           (tokens_out / 1000) * model.cost_per_1k_output

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        cl = AiCostLog(
            agent_role=agent_role,
            model=model.name,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost=cost,
            duration_ms=int(duration * 1000),
            success=success,
            error_message=error_msg,
        )
        session.add(cl)
        await session.commit()
