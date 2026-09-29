"""Component-specific retry policies (SI-6/7 v1-8/11)."""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from src.father.observability.timeout import DeadlineContext

__all__ = [
    "RetryPolicy", "POLICIES", "get_policy", "classify_error", "with_retry", "RetryExhausted",
]

_TRANSIENT = (TimeoutError, ConnectionError, OSError, asyncio.TimeoutError)
_PERMANENT = (ValueError, TypeError, KeyError, AttributeError, SyntaxError, NotImplementedError)


class RetryExhausted(Exception):  # noqa: N818
    def __init__(self, component: str, reason: str) -> None:
        self.component = component
        self.reason = reason
        super().__init__(f"retry exhausted for '{component}': {reason}")


@dataclass
class RetryPolicy:
    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exp_base: float = 2.0
    jitter: bool = True
    timeout: float = 30.0


POLICIES: dict[str, RetryPolicy] = {
    "kb": RetryPolicy(max_retries=3, base_delay=1.0, max_delay=24 * 3600, exp_base=2, jitter=True),
    "llm": RetryPolicy(max_retries=5, base_delay=2.0, max_delay=120.0, exp_base=2, jitter=True, timeout=30.0),
    "db": RetryPolicy(max_retries=3, base_delay=0.5, max_delay=10.0, exp_base=2, jitter=True),
    "http": RetryPolicy(max_retries=3, base_delay=1.0, max_delay=30.0, exp_base=2, jitter=True),
    "eval_gate": RetryPolicy(max_retries=2, base_delay=5.0, max_delay=60.0, exp_base=2, jitter=True),
}


def get_policy(component: str) -> RetryPolicy:
    return POLICIES[component]


def classify_error(exc: BaseException) -> str:
    if isinstance(exc, _TRANSIENT):
        return "transient"
    if isinstance(exc, _PERMANENT):
        return "permanent"
    return "permanent"


def _delay(policy: RetryPolicy, attempt: int) -> float:
    exp = min(policy.max_delay, policy.base_delay * (policy.exp_base ** attempt))
    if policy.jitter:
        exp = random.uniform(0, exp)
    return exp


async def with_retry(
    coro_factory: Callable[[], Awaitable[Any]],
    *,
    component: str,
    deadline: DeadlineContext | None = None,
    metrics: dict | None = None,
) -> Any:
    policy = get_policy(component)
    last_exc: BaseException | None = None
    for attempt in range(policy.max_retries + 1):
        if deadline is not None:
            deadline.check()
        try:
            return await coro_factory()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            classification = classify_error(exc)
            # metrics update (optional; counters registered in metrics.py)
            if metrics is not None and "attempts" in metrics:
                metrics["attempts"].labels(component=component, classification=classification).inc()
            if classification == "permanent":
                raise RetryExhausted(component, f"permanent error: {exc!r}") from exc
            if attempt >= policy.max_retries:
                break
            await asyncio.sleep(_delay(policy, attempt))
    assert last_exc is not None
    raise RetryExhausted(component, f"after {policy.max_retries + 1} attempts: {last_exc!r}") from last_exc
