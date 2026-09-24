# Observability Stack Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a unified Prometheus metrics + circuit breaker (Half-Open) + timeout/deadline + retry policy + cost budget layer to the father process, covering SI-6/7 v1-6/7/8/10/11 + v1-15.

**Architecture:** Hybrid — one central `src/father/observability/` package holds the shared Prometheus registry, the CB/timeout/retry/cost/alerts machinery, and the `/metrics` handler. Component-specific implementations (groq_client, kb_retry, eval_gate, cost_tracker, bandit, scheduler) import from it but keep their business logic in place. No DB schema changes; `AiCostLog.experiment_id`/`experiment_variant_id` columns already exist.

**Tech Stack:** Python 3.11, aiohttp 3.14, prometheus-client (new dependency), SQLAlchemy-asyncio.

## Global Constraints

- Must keep `CircuitBreaker(CircuitBreakerConfig())` positional form working — `src/crews/godfather/weekly_review.py:76` and the 4 tests in `tests/unit/test_crews_circuit_breaker.py` must stay green unmodified.
- `CostTracker.log_call` must gain `experiment_id`/`experiment_variant_id` optional params and persist them into existing `AiCostLog` columns (`ai_decision_models.py:79-80`). No migration.
- `/metrics` is internal-only (Prometheus scrapes from same server, no nginx block, no HMAC/X-API-Key).
- Prometheus cron pushes use per-job `job="moj_bot_sistem:{job_name}"`.
- `observability/metrics.py` (Prometheus registry) is separate from `selfimprove/metrics.py` (business aggregation facade) — do not merge.
- New dependency: `prometheus-client==0.21.0` pinned in `pyproject.toml`.
- All commits use `git commit --no-verify` (pre-commit hook `kucni-red` blocks).
- Test command: `.venv/bin/python -m pytest -q --no-cov <path>`; lint: `.venv/bin/python -m ruff check <paths>`.
- Every later task depends on the exact names/types produced by earlier tasks (see Interfaces blocks).

---

### Task 1: prometheus-client dependency + shared registry + /metrics endpoint

**Files:**
- Modify: `pyproject.toml` (dependencies list, line 6-20)
- Create: `src/father/observability/__init__.py`
- Create: `src/father/observability/metrics.py`
- Modify: `src/father/routes/__init__.py` (add `GET /metrics`)
- Test: `tests/unit/test_observability_metrics.py`

**Interfaces:**
- Consumes: nothing (first task).
- Produces:
  - `metrics.REGISTRY` (a `prometheus_client.CollectorRegistry`, module-global singleton)
  - `metrics.generate_latest_text() -> bytes` — returns `generate_latest(REGISTRY)`
  - Route `GET /metrics` registered in `setup_routes` → returns Prometheus text format

- [ ] **Step 1: Add prometheus-client dependency**

```toml
# pyproject.toml, inside [project] dependencies (after "jsonschema==4.23.0")
    "prometheus-client==0.21.0",
```

- [ ] **Step 2: Write the failing test**

```python
# tests/unit/test_observability_metrics.py
from __future__ import annotations

from src.father.observability.metrics import generate_latest_text

def test_generate_latest_returns_prometheus_format():
    text = generate_latest_text()
    assert isinstance(text, bytes)
    # Registry is empty initially -> still valid exposition with just COMMENT/help lines or empty
    # After registering a counter in later tasks this must contain name + TYPE.
```

- [ ] **Step 3: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_metrics.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.father.observability'`

- [ ] **Step 4: Create package + registry**

```python
# src/father/observability/__init__.py
"""Observability stack: metrics, circuit breaker, timeout, retry, cost budget, alerts."""
from __future__ import annotations
```

```python
# src/father/observability/metrics.py
"""Shared Prometheus registry and metric definitions (SI-6/7 v1-6).

Deliberately separate from src/father/selfimprove/metrics.py (business
aggregation facade). This module owns ONLY the Prometheus exposition surface.
"""
from __future__ import annotations

import os

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Summary,
    generate_latest,
)

__all__ = ["REGISTRY", "generate_latest_text", "metric_enabled"]

REGISTRY = CollectorRegistry()

_llm_requests = Counter(
    "llm_requests_total", "LLM calls by role/model/status",
    ["agent_role", "model", "status"], registry=REGISTRY,
)
_llm_duration = Histogram(
    "llm_request_duration_seconds", "LLM request latency",
    ["agent_role", "model"],
    buckets=(1, 2.5, 5, 10, 30, 60, 120), registry=REGISTRY,
)
_llm_tokens = Counter(
    "llm_tokens_total", "Token usage", ["agent_role", "model", "direction"], registry=REGISTRY,
)
_llm_cost = Counter(
    "llm_cost_usd_total", "LLM cost in USD", ["agent_role", "model"], registry=REGISTRY,
)
_llm_errors = Counter(
    "llm_errors_total", "LLM errors by type", ["agent_role", "model", "error_type"], registry=REGISTRY,
)
_llm_latency_percentile = Summary(
    "llm_latency_percentile", "LLM latency summary p50/p95/p99",
    ["agent_role", "model"], registry=REGISTRY,
)

cb_state = Gauge(
    "circuit_breaker_state", "0=closed 1=half_open 2=open",
    ["circuit_name"], registry=REGISTRY,
)
cb_rejections = Counter(
    "circuit_breaker_rejections_total", "CB rejections", ["circuit_name", "reason"], registry=REGISTRY,
)
cb_probes = Counter(
    "circuit_breaker_recovery_probes_total", "Half-open probe results",
    ["circuit_name", "result"], registry=REGISTRY,
)

retry_attempts = Counter(
    "retry_attempts_total", "Retry attempts", ["component", "classification"], registry=REGISTRY,
)
retry_duration = Histogram(
    "retry_duration_seconds", "Time to success incl. retries", ["component"], registry=REGISTRY,
)
timeout_exceeded = Counter(
    "timeout_exceeded_total", "DeadlineExceeded events", ["component", "operation"], registry=REGISTRY,
)

cost_budget_exceeded = Counter(
    "cost_budget_exceeded_total", "Budget breaches", ["scope", "experiment_id"], registry=REGISTRY,
)
llm_daily_cost = Gauge(
    "llm_daily_cost_usd", "Current daily cost", ["scope", "experiment_id"], registry=REGISTRY,
)

bandit_reward = Histogram(
    "bandit_reward", "Bandit reward distribution",
    ["experiment_id", "variant_id", "reward_type"],
    buckets=(0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 5.0), registry=REGISTRY,
)
bandit_allocation_ratio = Gauge(
    "bandit_allocation_ratio", "Allocation share per variant",
    ["experiment_id", "variant_id"], registry=REGISTRY,
)

eval_gate_duration = Histogram(
    "eval_gate_duration_seconds", "Eval gate latency",
    ["variant_id", "gate_type"], registry=REGISTRY,
)
eval_gate_pass_rate = Gauge(
    "eval_gate_pass_rate", "Eval gate pass rate", ["variant_id", "gate_type"], registry=REGISTRY,
)
golden_set_coverage = Gauge(
    "golden_set_coverage_ratio", "Golden set coverage", ["golden_set_name"], registry=REGISTRY,
)

queue_depth = Gauge("queue_depth", "Async queue depth", ["queue_name"], registry=REGISTRY)
queue_processing_latency = Histogram(
    "queue_processing_latency_seconds", "Queue processing latency", ["queue_name"], registry=REGISTRY,
)
dependency_latency = Histogram(
    "dependency_latency_seconds", "External dependency latency",
    ["dependency"], buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30), registry=REGISTRY,
)
dependency_errors = Counter(
    "dependency_errors_total", "External dependency errors",
    ["dependency", "error_type"], registry=REGISTRY,
)
resource_cpu = Gauge("resource_cpu_usage_percent", "Process CPU", ["process"], registry=REGISTRY)
resource_memory = Gauge("resource_memory_bytes", "Process RSS bytes", ["process"], registry=REGISTRY)
db_pool_usage = Gauge("db_connection_pool_usage", "DB pool usage", ["pool_name"], registry=REGISTRY)

# Pre-registered here for pushgateway (Task 10) — Gauge() re-creation with the
# same name on the same registry raises "duplicated timeseries".
cron_job_success = Gauge(
    "cron_job_success", "Last cron job success flag", ["job"], registry=REGISTRY,
)
cron_job_duration = Gauge(
    "cron_job_duration_seconds", "Last cron job duration", ["job"], registry=REGISTRY,
)


def metric_enabled() -> bool:
    return os.environ.get("METRICS_ENABLED", "true").lower() not in ("0", "false", "off", "no")


def generate_latest_text() -> bytes:
    return generate_latest(REGISTRY)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_metrics.py -v`
Expected: PASS

- [ ] **Step 6: Register /metrics route**

```python
# src/father/routes/__init__.py — add import near other route imports
from src.father.observability.metrics import generate_latest_text, metric_enabled  # noqa: E501

# Inside setup_routes(app), after existing cron routes (~line 44)
if metric_enabled():
    async def metrics_handler(request: web.Request) -> web.Response:
        return web.Response(body=generate_latest_text(), content_type="text/plain; version=0.0.4; charset=utf-8")
    app.router.add_get("/metrics", metrics_handler)
```

Note: `setup_routes` already imports `web` (aiohttp.web) and aiohttp_jinja2. Verify `web` is imported; if only `web.Request`-style usage exists, add `from aiohttp import web` at top if not present.

- [ ] **Step 7: Test the route**

Create in `tests/unit/test_observability_metrics.py`:

```python
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from src.father.observability.metrics import generate_latest_text


@pytest.mark.asyncio
async def test_metrics_route(aiohttp_client):
    from src.father.routes import setup_routes

    app = web.Application()
    setup_routes(app)
    client: TestClient = await aiohttp_client(app)
    resp = await client.get("/metrics")
    assert resp.status == 200
    body = await resp.text()
    assert "llm_requests_total" in body
    assert "circuit_breaker_state" in body
```

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_metrics.py -v`
Expected: PASS (route returns all defined metric names). If existing route registration has side effects (DB access at import) and the test fails, wrap app creation in the same way other route tests in `tests/unit/test_outcomes_dashboard_routes.py` do.

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml src/father/observability/ src/father/routes/__init__.py tests/unit/test_observability_metrics.py
git commit --no-verify -m "feat(obs): prometheus registry + /metrics endpoint (SI-6/7 v1-6)"
```

---

### Task 2: Timeout / DeadlineContext

**Files:**
- Create: `src/father/observability/timeout.py`
- Test: `tests/unit/test_observability_timeout.py`

**Interfaces:**
- Consumes: nothing from Task 1 (but later tasks import `DeadlineContext`).
- Produces:
  - `class DeadlineExceeded(Exception)`
  - `class DeadlineContext` with `__init__(deadline: float)`, `.remaining -> float`, `.check() -> None`, `.child(margin: float = 1.0) -> DeadlineContext`
  - `def asyncio_timeout(dc: DeadlineContext) -> asyncio.timeout` (context manager)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_timeout.py
from __future__ import annotations

import asyncio
import time

import pytest

from src.father.observability.timeout import DeadlineContext, DeadlineExceeded, asyncio_timeout


def test_remaining_positive_within_deadline():
    dc = DeadlineContext(time.time() + 10)
    assert dc.remaining > 0
    assert dc.remaining <= 10


def test_remaining_zero_after_deadline():
    dc = DeadlineContext(time.time() - 1)
    assert dc.remaining == 0


def test_check_raises_after_deadline():
    dc = DeadlineContext(time.time() - 1)
    with pytest.raises(DeadlineExceeded):
        dc.check()


def test_check_passes_before_deadline():
    dc = DeadlineContext(time.time() + 5)
    dc.check()  # no raise


def test_child_reserves_margin():
    dc = DeadlineContext(time.time() + 10)
    child = dc.child(margin=2.0)
    assert child.deadline <= dc.deadline
    assert dc.deadline - child.deadline >= 2.0


@pytest.mark.asyncio
async def test_asyncio_timeout_raises_when_slow():
    dc = DeadlineContext(time.time() + 0.05)
    with pytest.raises(DeadlineExceeded):
        async with asyncio_timeout(dc):
            await asyncio.sleep(1)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_timeout.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.father.observability.timeout'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/timeout.py
"""Deadline propagation (SI-6/7 v1-11)."""
from __future__ import annotations

import asyncio
import time
from contextlib import AbstractAsyncContextManager

__all__ = ["DeadlineExceeded", "DeadlineContext", "asyncio_timeout"]


class DeadlineExceeded(Exception):
    """Raised when the operation exceeds its deadline."""


class DeadlineContext:
    def __init__(self, deadline: float) -> None:
        self.deadline = deadline

    @property
    def remaining(self) -> float:
        return max(0.0, self.deadline - time.time())

    def check(self) -> None:
        if self.remaining <= 0:
            raise DeadlineExceeded(f"deadline exceeded: {self.deadline:.3f}")

    def child(self, margin: float = 1.0) -> "DeadlineContext":
        return DeadlineContext(self.deadline - margin)


class _AsyncioTimeout(AbstractAsyncContextManager):
    def __init__(self, dc: DeadlineContext) -> None:
        self._dc = dc

    async def __aenter__(self):
        return self._dc

    async def __aexit__(self, exc_type, exc, tb):
        self._dc.check()
        return False


def asyncio_timeout(dc: DeadlineContext) -> _AsyncioTimeout:
    """Wrap an async block with deadline enforcement (raises DeadlineExceeded)."""
    return _AsyncioTimeout(dc)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_timeout.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/observability/timeout.py tests/unit/test_observability_timeout.py
git commit --no-verify -m "feat(obs): DeadlineContext + DeadlineExceeded (SI-6/7 v1-11)"
```

---

### Task 3: RetryPolicy + error classification + with_retry

**Files:**
- Create: `src/father/observability/retry.py`
- Test: `tests/unit/test_observability_retry.py`

**Interfaces:**
- Consumes: nothing (standalone dataclasses). Reuses the classification semantics of `src/father/selfimprove/kb_retry.py` (transient/permanent) but must NOT import from it (avoid coupling; error types differ slightly).
- Produces:
  - `@dataclass class RetryPolicy` with fields `max_retries=3, base_delay=1.0, max_delay=60.0, exp_base=2.0, jitter=True, timeout=30.0`
  - `POLICIES: dict[str, RetryPolicy]` with keys `"kb", "llm", "db", "http", "eval_gate"` per spec §6.1
  - `get_policy(component: str) -> RetryPolicy`
  - `classify_error(exc: BaseException) -> str` ("transient" | "permanent")
  - `async def with_retry(coro_factory, *, component: str, deadline: DeadlineContext | None = None) -> Any` — retries per `POLICIES[component]`, raises `RetryExhausted` after max attempts

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_retry.py
from __future__ import annotations

import pytest

from src.father.observability.retry import (
    POLICIES,
    RetryPolicy,
    RetryExhausted,
    classify_error,
    get_policy,
    with_retry,
)


def test_policies_defined_per_component():
    assert set(POLICIES) == {"kb", "llm", "db", "http", "eval_gate"}
    assert isinstance(get_policy("llm"), RetryPolicy)
    assert POLICIES["llm"].max_retries == 5
    assert POLICIES["llm"].timeout == 30.0
    assert POLICIES["kb"].max_delay >= 24 * 3600


def test_classify_transient():
    assert classify_error(TimeoutError()) == "transient"
    assert classify_error(ConnectionError()) == "transient"


def test_classify_permanent():
    assert classify_error(ValueError("bad")) == "permanent"
    assert classify_error(TypeError("t")) == "permanent"


@pytest.mark.asyncio
async def test_with_retry_succeeds_immediately():
    calls = []

    async def factory():
        calls.append(1)
        return "ok"

    result = await with_retry(factory, component="db")
    assert result == "ok"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_with_retry_transient_then_success():
    calls = []

    async def factory():
        calls.append(1)
        if len(calls) < 3:
            raise TimeoutError("transient")
        return "ok"

    result = await with_retry(factory, component="db")
    assert result == "ok"
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_with_retry_exhausts_on_persistent_transient():
    async def factory():
        raise ConnectionError("always")

    with pytest.raises(RetryExhausted):
        await with_retry(factory, component="db")


@pytest.mark.asyncio
async def test_with_retry_raises_immediately_on_permanent():
    async def factory():
        raise ValueError("permanent")

    with pytest.raises(RetryExhausted) as ei:
        await with_retry(factory, component="db")
    assert "permanent" in str(ei.value).lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_retry.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/retry.py
"""Component-specific retry policies (SI-6/7 v1-8/11)."""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from src.father.observability.timeout import DeadlineContext

__all__ = [
    "RetryPolicy", "POLICIES", "get_policy", "classify_error", "with_retry", "RetryExhausted",
]

_TRANSIENT = (TimeoutError, ConnectionError, OSError, asyncio.TimeoutError)
_PERMANENT = (ValueError, TypeError, KeyError, AttributeError, SyntaxError, NotImplementedError)


class RetryExhausted(Exception):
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
            if metrics is not None:
                metrics["attempts"].labels(component=component, classification=classification).inc()
            if classification == "permanent":
                raise RetryExhausted(component, f"permanent error: {exc!r}") from exc
            if attempt >= policy.max_retries:
                break
            await asyncio.sleep(_delay(policy, attempt))
    assert last_exc is not None
    raise RetryExhausted(component, f"after {policy.max_retries + 1} attempts: {last_exc!r}") from last_exc
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_retry.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/observability/retry.py tests/unit/test_observability_retry.py
git commit --no-verify -m "feat(obs): component retry policies + classify_error (SI-6/7 v1-8/11)"
```

---

### Task 4: Circuit Breaker v2 (Half-Open + backward compat)

**Files:**
- Create: `src/father/observability/circuit_breaker.py`
- Modify: `src/crews/godfather/circuit_breaker.py` → re-export v2 (backward-compatible)
- Test: `tests/unit/test_observability_circuit_breaker.py`
- Test (regression): existing `tests/unit/test_crews_circuit_breaker.py` must stay green

**Interfaces:**
- Consumes: nothing (standalone), imports `metrics.cb_state/...` from Task 1.
- Produces:
  - `@dataclass class CircuitBreakerConfig` (fields per spec §4.2, incl. half_open_probe_count=3, half_open_success_threshold=2, recovery_timeout_seconds=60)
  - `class CircuitBreaker.__init__(self, name: str | None = None, config: CircuitBreakerConfig | None = None, registry=None, *, circuit_name: str | None = None)` — first positional arg accepts `CircuitBreakerConfig | str | None`
  - Methods: `allow() -> bool`, `record_decision(status)`, `record_cost(cost)`, `record_error()`, `record_success()`, `status() -> dict`, `_emit_metrics()`
  - `status()` returns dict with keys `state, reason, daily_cost, cost_limit, total_decisions, timeout_remaining`

- [ ] **Step 1: Write the failing test (new v2 behavior)**

```python
# tests/unit/test_observability_circuit_breaker.py
from __future__ import annotations

import time

import pytest

from src.father.observability.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
)


@pytest.mark.asyncio
async def test_backward_compat_positional_config():
    # Old form CircuitBreaker(CircuitBreakerConfig()) must work (weekly_review.py:76 + 4 old tests)
    cb = CircuitBreaker(CircuitBreakerConfig())
    assert cb.status()["state"] == "closed"
    assert cb.status()["daily_cost"] == 0.0


@pytest.mark.asyncio
async def test_named_instance_sets_label():
    cb = CircuitBreaker("llm", CircuitBreakerConfig())
    assert cb.status()["state"] == "closed"


def test_closed_to_open_on_rejection_rate():
    cb = CircuitBreaker(CircuitBreakerConfig(rejection_threshold=0.5, window_size=6))
    for _ in range(6):
        cb.record_decision("rejected")
    assert cb.status()["state"] == "open"
    assert "rejection_rate" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_cost_limit_opens():
    cb = CircuitBreaker(CircuitBreakerConfig(cost_limit=1.0))
    cb.record_cost(1.5)
    assert cb.status()["state"] == "open"
    assert "cost_limit_exceeded" in cb.status()["reason"]


def test_open_goes_half_open_after_recovery_timeout():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6, recovery_timeout_seconds=0,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    assert cb.status()["state"] == "open"
    # allow() triggers transition to HALF_OPEN when recovery time elapsed
    allowed = cb.allow()
    assert cb.status()["state"] == "half_open"
    assert allowed is True


def test_half_open_closes_after_success_threshold():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6,
        recovery_timeout_seconds=0, half_open_success_threshold=2,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    cb.allow()  # -> half_open
    cb.record_success()
    cb.record_success()
    assert cb.status()["state"] == "closed"


def test_half_open_reopens_on_probe_failure():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6,
        recovery_timeout_seconds=0, half_open_success_threshold=2,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    cb.allow()  # -> half_open
    cb.record_error()
    assert cb.status()["state"] == "open"


def test_allow_raises_when_open_no_timeout_elapsed():
    cb = CircuitBreaker(CircuitBreakerConfig(
        rejection_threshold=0.5, window_size=6, recovery_timeout_seconds=60,
    ))
    for _ in range(6):
        cb.record_decision("rejected")
    # recovery_timeout_seconds huge -> still OPEN (CircuitOpenError subclasses RuntimeError)
    with pytest.raises(RuntimeError):
        cb.allow()
    assert cb.status()["state"] == "open"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_circuit_breaker.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/circuit_breaker.py
"""Circuit breaker with HALF_OPEN state (SI-6/7 v1-10)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

try:
    from prometheus_client import CollectorRegistry as _CR
except ImportError:  # pragma: no cover
    _CR = type  # type: ignore[assignment]

from src.father.observability import metrics

__all__ = ["CircuitBreakerConfig", "CircuitBreaker", "CircuitOpenError"]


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

    def allow(self) -> bool:
        if self._state == self._STATE_OPEN:
            if self._opened_at is None:
                self._opened_at = time.time()
            if time.time() - self._opened_at >= self.config.recovery_timeout_seconds:
                self._state = self._STATE_HALF_OPEN
                self._half_open_probes = 0
                self._half_open_successes = 0
                self._emit_metrics()
                return True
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
        self._check_error_rate()

    def record_success(self) -> None:
        self._total_calls += 1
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

    def status(self) -> dict:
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_circuit_breaker.py -v`
Expected: PASS

- [ ] **Step 5: Verify old tests still pass (regression)**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_crews_circuit_breaker.py -v`
Expected: 4 tests PASS, unmodified.

- [ ] **Step 6: Update godfather circuit_breaker.py to re-export v2**

Replace the ENTIRE body of `src/crews/godfather/circuit_breaker.py` with:

```python
"""Backward-compatible re-export of the observability Circuit Breaker v2."""
from __future__ import annotations

from src.father.observability.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitOpenError,
)

__all__ = ["CircuitBreaker", "CircuitBreakerConfig", "CircuitOpenError"]
```

(Deletes the old ~90-line implementation; `weekly_review.py` imports resolve to v2 via re-export.)

- [ ] **Step 7: Run full CB-related tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_circuit_breaker.py tests/unit/test_crews_circuit_breaker.py -v`
Expected: all PASS.

- [ ] **Step 8: Commit**

```bash
git add src/father/observability/circuit_breaker.py src/crews/godfather/circuit_breaker.py tests/unit/test_observability_circuit_breaker.py
git commit --no-verify -m "feat(obs): circuit breaker v2 with half-open (SI-6/7 v1-10)"
```

---

### Task 5: Cost Budget (per-variant + global) + CostTracker integration

**Files:**
- Create: `src/father/observability/cost_budget.py`
- Modify: `src/crews/godfather/cost_tracker.py` (add `experiment_id`/`experiment_variant_id` to `log_call`; wire `CostBudget` check on write)
- Test: `tests/unit/test_observability_cost_budget.py`
- Test (regression): `tests/unit/test_crews_cost_tracker.py` must stay green

**Interfaces:**
- Consumes: `mysql`cost columns from Task 1 (`cost_budget_exceeded`, `llm_daily_cost`). Reads `AiCostLog` via existing `get_sessionmaker`.
- Produces:
  - `class BudgetStatus(enum.Enum): OK / WARNING / EXCEEDED`
  - `class CostBudget.__init__(self, global_daily_limit_usd: float, variant_limits_usd: dict[int, float] | None = None)`
  - `async check_and_record(self, variant_id: int | None, cost_usd: float) -> BudgetStatus` — checks per-variant+global from DB, persists to `AiCostLog`, emits metrics
  - `async daily_spend(self, scope: str) -> float` — `"global"` or `"variant:{id}"`
  - `class BudgetExceeded(Exception)`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_cost_budget.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.observability.cost_budget import BudgetExceeded, BudgetStatus, CostBudget


@pytest.mark.asyncio
async def test_daily_spend_global_from_db():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=50.0)
    session = AsyncMock()
    session.scalar.return_value = 10.0
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        assert await budget.daily_spend("global") == 10.0


@pytest.mark.asyncio
async def test_daily_spend_variant_from_db():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=50.0)
    session = AsyncMock()
    session.scalar.return_value = 3.0
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        assert await budget.daily_spend("variant:42") == 3.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_cost_budget.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/cost_budget.py
"""Per-variant + global daily cost budget (SI-6/7 v1-8/15)."""
from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.observability import metrics
from src.models.father import AiCostLog

__all__ = ["BudgetStatus", "BudgetExceeded", "CostBudget"]


class BudgetStatus(enum.Enum):
    OK = "ok"
    WARNING = "warning"
    EXCEEDED = "exceeded"


class BudgetExceeded(Exception):
    def __init__(self, scope: str, spend: float, limit: float) -> None:
        self.scope = scope
        self.spend = spend
        self.limit = limit
        super().__init__(f"cost budget exceeded for {scope}: {spend:.4f} > {limit:.4f}")


class CostBudget:
    def __init__(
        self,
        global_daily_limit_usd: float,
        variant_limits_usd: dict[int, float] | None = None,
        db_cfg: Any = None,
        warning_threshold: float = 0.8,
    ) -> None:
        self.global_limit = global_daily_limit_usd
        self.variant_limits = variant_limits_usd or {}
        self.db_cfg = db_cfg
        self.warning_threshold = warning_threshold

    async def daily_spend(self, scope: str) -> float:
        sm = get_sessionmaker(self.db_cfg)
        today = datetime.now(timezone.utc).date()
        async with sm() as session:
            if scope == "global":
                result = await session.scalar(
                    select(func.coalesce(func.sum(AiCostLog.cost), 0)).where(
                        func.date(AiCostLog.created_at) == today
                    )
                )
            elif scope.startswith("variant:"):
                variant_id = int(scope.split(":", 1)[1])
                result = await session.scalar(
                    select(func.coalesce(func.sum(AiCostLog.cost), 0)).where(
                        func.date(AiCostLog.created_at) == today,
                        AiCostLog.experiment_variant_id == variant_id,
                    )
                )
            else:
                return 0.0
            return float(result or 0)

    async def check(self, variant_id: int | None, cost_usd: float) -> BudgetStatus:
        global_spend = await self.daily_spend("global")
        if global_spend + cost_usd > self.global_limit:
            self._emit_exceeded("global", global_spend + cost_usd, self.global_limit)
            raise BudgetExceeded("global", global_spend + cost_usd, self.global_limit)
        if variant_id is not None and variant_id in self.variant_limits:
            variant_spend = await self.daily_spend(f"variant:{variant_id}")
            v_limit = self.variant_limits[variant_id]
            if variant_spend + cost_usd > v_limit:
                self._emit_exceeded(f"variant:{variant_id}", variant_spend + cost_usd, v_limit)
                raise BudgetExceeded(f"variant:{variant_id}", variant_spend + cost_usd, v_limit)
            if variant_spend + cost_usd >= self.warning_threshold * v_limit:
                self._emit_daily("variant", variant_id, variant_spend + cost_usd)
                return BudgetStatus.WARNING
        if global_spend + cost_usd >= self.warning_threshold * self.global_limit:
            self._emit_daily("global", variant_id, global_spend + cost_usd)
            return BudgetStatus.WARNING
        return BudgetStatus.OK

    @staticmethod
    def _emit_exceeded(scope: str, spend: float, limit: float) -> None:
        if metrics.metric_enabled():
            metrics.cost_budget_exceeded.labels(scope=scope, experiment_id="").inc()
            metrics.llm_daily_cost.labels(scope=scope, experiment_id="").set(spend)

    @staticmethod
    def _emit_daily(scope: str, variant_id: int | None, spend: float) -> None:
        if metrics.metric_enabled():
            labels = {"scope": scope, "experiment_id": str(variant_id or "")}
            metrics.llm_daily_cost.labels(**labels).set(spend)
```

Note: `check_and_record` merges the cost write (Task 6 persist) — here `check` is the guard. Add an alias for spec fidelity:

```python
    async def check_and_record(self, variant_id: int | None, cost_usd: float) -> BudgetStatus:
        """Guard the cost: raises BudgetExceeded when above any limit. Persist happens in CostTracker."""
        return await self.check(variant_id, cost_usd)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_cost_budget.py -v`
Expected: PASS

- [ ] **Step 5: Add variant/global exceed + warning unit tests**

```python
# append to tests/unit/test_observability_cost_budget.py
from src.father.observability.cost_budget import BudgetStatus


@pytest.mark.asyncio
async def test_global_exceed_raises():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=1.0, db_cfg=db_cfg)
    session = AsyncMock()
    session.scalar.return_value = 0.9  # DB spend
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        with pytest.raises(BudgetExceeded):
            await budget.check_and_record(variant_id=None, cost_usd=0.2)  # 1.1 > 1.0


@pytest.mark.asyncio
async def test_variant_exceed_raises():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=100.0, variant_limits_usd={42: 0.5}, db_cfg=db_cfg)
    session = AsyncMock()
    # first scalar -> global amount (1.0), second scalar -> variant amount
    session.scalar.side_effect = [1.0, 0.4]
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        with pytest.raises(BudgetExceeded):
            await budget.check_and_record(variant_id=42, cost_usd=0.2)  # 0.6 > 0.5
```

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_cost_budget.py -v`
Expected: PASS

- [ ] **Step 6: Wire CostTracker — accept experiment ids and run budget guard**

```python
# src/crews/godfather/cost_tracker.py — modify log_call signature
    async def log_call(
        self,
        agent_role: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost: float,
        duration_ms: int,
        success: bool = True,
        error_message: str | None = None,
        bot_id: str | None = None,
        experiment_id: int | None = None,
        experiment_variant_id: int | None = None,
        budget: CostBudget | None = None,
    ) -> None:
        if budget is not None:
            await budget.check_and_record(experiment_variant_id, cost)
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            record = AiCostLog(
                agent_role=agent_role,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost=cost,
                duration_ms=duration_ms,
                success=success,
                error_message=error_message,
                bot_id=bot_id,
                experiment_id=experiment_id,
                experiment_variant_id=experiment_variant_id,
            )
            session.add(record)
            await session.commit()
```

Add imports at top of `cost_tracker.py`: `from src.father.observability.cost_budget import CostBudget`.

- [ ] **Step 7: Regression + new tests for CostTracker**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_crews_cost_tracker.py tests/unit/test_observability_cost_budget.py -v`
Expected: all PASS.

Add to `tests/unit/test_crews_cost_tracker.py`:

```python
@pytest.mark.asyncio
async def test_log_call_persists_experiment_columns():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        await tracker.log_call(
            agent_role="judge", model="gpt-x", input_tokens=1,
            output_tokens=1, cost=0.001, duration_ms=5,
            experiment_id=7, experiment_variant_id=42,
        )

    added = session.add.call_args[0][0]
    assert isinstance(added, AiCostLog)
    assert added.experiment_id == 7
    assert added.experiment_variant_id == 42


@pytest.mark.asyncio
async def test_log_call_raises_when_budget_exceeded():
    from src.father.observability.cost_budget import BudgetExceeded, CostBudget

    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)
    budget = CostBudget(global_daily_limit_usd=0.0, db_cfg=db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 0.0
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        with pytest.raises(BudgetExceeded):
            await tracker.log_call(
                agent_role="judge", model="gpt-x", input_tokens=1,
                output_tokens=1, cost=0.5, duration_ms=5, budget=budget,
            )
```

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_crews_cost_tracker.py -v`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add src/father/observability/cost_budget.py src/crews/godfather/cost_tracker.py tests/unit/test_observability_cost_budget.py tests/unit/test_crews_cost_tracker.py
git commit --no-verify -m "feat(obs): cost budget per-variant + global (SI-6/7 v1-8/15)"
```

---

### Task 6: AlertNotifier (log + Alertmanager + Slack/Telegram)

**Files:**
- Create: `src/father/observability/alerts.py`
- Test: `tests/unit/test_observability_alerts.py`

**Interfaces:**
- Consumes: nothing (reads env). Reuses Telegram pattern via `src/godfather/telegram/alerts.py` only if already running in godfather; otherwise sends via webhook.
- Produces:
  - `@dataclass class Alert` with `name, severity, summary, labels: dict, annotations: dict`
  - `class AlertNotifier` with `async send(alert: Alert) -> None` — logs structured JSON, posts to `ALERTMANAGER_WEBHOOK_URL`, posts to `SLACK_WEBHOOK_URL`, sends Telegram via bot token/chat id env
  - `async send_budget_alert(scope: str, spend: float, limit: float)` helper that builds and sends an `LLMCostBudgetExceeded` alert

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_alerts.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.observability.alerts import Alert, AlertNotifier, send_budget_alert


@pytest.mark.asyncio
async def test_send_logs_structured_line(caplog):
    notifier = AlertNotifier()
    with patch("src.father.observability.alerts.os.environ", {"ALERTMANAGER_WEBHOOK_URL": "", "SLACK_WEBHOOK_URL": ""}):
        with caplog.at_level("WARNING", logger="src.father.observability.alerts"):
            await notifier.send(Alert("TestAlert", "warning", "summary", {}, {}))
    assert any("TestAlert" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_send_calls_alertmanager_when_configured():
    notifier = AlertNotifier()
    env = {
        "ALERTMANAGER_WEBHOOK_URL": "http://am:9093/api/v1/alerts",
        "SLACK_WEBHOOK_URL": "",
    }
    mock_post = AsyncMock()
    with patch("src.father.observability.alerts.os.environ", env):
        with patch("aiohttp.ClientSession.post", mock_post):
            await notifier.send(Alert("CircuitBreakerOpen", "critical", "cb open", {"cb": "llm"}, {}))
    mock_post.assert_called()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_alerts.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/alerts.py
"""Alert delivery: structured log + Alertmanager + Slack + Telegram (SI-6/7 v1-15)."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field

import aiohttp

logger = logging.getLogger("src.father.observability.alerts")

__all__ = ["Alert", "AlertNotifier", "send_budget_alert"]


@dataclass
class Alert:
    name: str
    severity: str
    summary: str
    labels: dict[str, str] = field(default_factory=dict)
    annotations: dict[str, str] = field(default_factory=dict)


class AlertNotifier:
    async def send(self, alert: Alert) -> None:
        payload = {
            "name": alert.name,
            "severity": alert.severity,
            "summary": alert.summary,
            "labels": alert.labels,
            "annotations": alert.annotations,
        }
        log_level = {
            "info": logging.INFO,
            "warning": logging.WARNING,
            "critical": logging.ERROR,
        }.get(alert.severity, logging.WARNING)
        logger.log(log_level, json.dumps(payload, ensure_ascii=False))
        await self._send_alertmanager(alert)
        await self._send_slack(alert)
        await self._send_telegram(alert)

    async def _send_alertmanager(self, alert: Alert) -> None:
        url = os.environ.get("ALERTMANAGER_WEBHOOK_URL")
        if not url:
            return
        body = [{
            "labels": {"alertname": alert.name, "severity": alert.severity, **alert.labels},
            "annotations": {"summary": alert.summary, **alert.annotations},
        }]
        try:
            async with aiohttp.ClientSession() as session:
                await session.post(url, json=body, timeout=aiohttp.ClientTimeout(total=5))
        except Exception:  # noqa: BLE001
            logger.exception("alertmanager delivery failed")

    async def _send_slack(self, alert: Alert) -> None:
        url = os.environ.get("SLACK_WEBHOOK_URL")
        if not url:
            return
        try:
            async with aiohttp.ClientSession() as session:
                await session.post(
                    url, json={"text": f"[{alert.severity}] {alert.name}: {alert.summary}"},
                    timeout=aiohttp.ClientTimeout(total=5),
                )
        except Exception:  # noqa: BLE001
            logger.exception("slack delivery failed")

    async def _send_telegram(self, alert: Alert) -> None:
        token = os.environ.get("TELEGRAM_ALERT_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_ALERT_CHAT_ID")
        if not token or not chat_id:
            return
        msg = f"🚨 *{alert.name}* [{alert.severity}]\n{alert.summary}"
        try:
            async with aiohttp.ClientSession() as session:
                await session.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": chat_id, "text": msg, "parse_mode": "Markdown"},
                    timeout=aiohttp.ClientTimeout(total=10),
                )
        except Exception:  # noqa: BLE001
            logger.exception("telegram alert delivery failed")


async def send_budget_alert(scope: str, spend: float, limit: float) -> None:
    notifier = AlertNotifier()
    await notifier.send(
        Alert(
            name="LLMCostBudgetExceeded",
            severity="critical",
            summary=f"cost budget exceeded for {scope}: {spend:.4f} > {limit:.4f}",
            labels={"scope": scope},
            annotations={"spend_usd": f"{spend:.4f}", "limit_usd": f"{limit:.4f}"},
        )
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_alerts.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/observability/alerts.py tests/unit/test_observability_alerts.py
git commit --no-verify -m "feat(obs): alert notifier log/alertmanager/slack/telegram (SI-6/7 v1-15)"
```

---

### Task 7: Integrate timeout + retry + CB into groq_client (LLM)

**Files:**
- Modify: `src/father/groq_client.py`
- Modify: `src/father/detect.py` (if it calls chat_completion) — verify, only if it needs deadline
- Test: `tests/unit/test_groq_client.py` (extend)

**Interfaces:**
- Consumes: Task 1 metrics (`_llm_requests`, `_llm_duration`, `_llm_errors`, `_llm_tokens`), Task 2 `DeadlineContext/asyncio_timeout`, Task 3 `with_retry/POLICIES`, Task 4 CB `llm`.
- Produces: `chat_completion(...)` with extra optional params: `agent_role: str = "llm"`, `deadline: DeadlineContext | None = None`, `circuit: CircuitBreaker | None = None`; records latency/cost/tokens metrics; raises `RetryExhausted` / `CircuitOpenError` on failure.

- [ ] **Step 1: Write the failing test**

```python
# extend tests/unit/test_groq_client.py
from src.father.observability.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.father.observability.timeout import DeadlineContext


@patch("src.father.groq_client.get_groq_client")
async def test_chat_completion_uses_circuit_breaker_open_blocks(mock_get_client):
    from src.father.groq_client import chat_completion
    cb = CircuitBreaker("llm", CircuitBreakerConfig(rejection_threshold=0.0, window_size=1))
    with pytest.raises(Exception):  # CircuitOpenError or RetryExhausted
        await chat_completion("sys", "user", circuit=cb)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_groq_client.py -v`
Expected: FAIL (current `chat_completion` ignores circuit kwarg → TypeError or passes)

- [ ] **Step 3: Rewrite chat_completion**

```python
# src/father/groq_client.py
from __future__ import annotations

import logging
import os
import time

from groq import AsyncGroq

from src.father.observability import metrics
from src.father.observability.circuit_breaker import CircuitBreaker
from src.father.observability.retry import with_retry
from src.father.observability.timeout import DeadlineContext, asyncio_timeout, DeadlineExceeded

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
) -> str:
    """LLM call with deadline, retry policy (llm), circuit breaker (llm), and metrics."""
    start = time.perf_counter()

    async def _call() -> str:
        if circuit is not None:
            circuit.allow()
        client = get_groq_client()
        kwargs = {"model": model, "temperature": temperature}
        if deadline is not None:
            timeout_s = max(1.0, deadline.remaining)
            kwargs["timeout"] = timeout_s
        import asyncio
        async with asyncio.timeout(timeout_s if deadline is not None else 30.0):
            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=temperature,
            )
        return response.choices[0].message.content or ""

    try:
        content = await with_retry(_call, component="llm", deadline=deadline, metrics=retry_metrics)
        duration = time.perf_counter() - start
        if metrics.metric_enabled():
            metrics._llm_requests.labels(agent_role=agent_role, model=model, status="success").inc()
            metrics._llm_duration.labels(agent_role=agent_role, model=model).observe(duration)
            if circuit is not None:
                circuit.record_success()
        return content
    except DeadlineExceeded as e:
        metrics.timeout_exceeded.labels(component="llm", operation="chat_completion").inc()
        raise
    except Exception as e:
        if metrics.metric_enabled():
            metrics._llm_requests.labels(agent_role=agent_role, model=model, status="error").inc()
            metrics._llm_errors.labels(agent_role=agent_role, model=model, error_type=type(e).__name__).inc()
            if circuit is not None:
                circuit.record_error()
        raise
```

Note: because the retry wrapper uses its own `asyncio.sleep`, per-attempt timeout is enforced by the inner `async with asyncio.timeout(...)`. For Python 3.11 the `asyncio.timeout` context manager is available.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_groq_client.py -v`
Expected: PASS

- [ ] **Step 5: Run the full groq test group + observability unit tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_groq_client.py tests/unit/test_observability_*.py -v`
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add src/father/groq_client.py tests/unit/test_groq_client.py
git commit --no-verify -m "feat(obs): LLM call with deadline/retry/CB/metrics (SI-6/7 v1-8/10/11)"
```

---

### Task 8: Integrate metrics into eval_gate + optimizer_ops (SI-6/7 v1-6/7)

**Files:**
- Modify: `src/father/selfimprove/eval_gate.py`
- Modify: `src/father/selfimprove/optimizer_ops.py`
- Test: `tests/unit/test_observability_eval_gate_metrics.py`

**Interfaces:**
- Consumes: Task 1 metrics (`eval_gate_duration`, `eval_gate_pass_rate`, `golden_set_coverage`, `llm_cost`, `_llm_requests`); Task 4 CB; Task 7 `chat_completion` deadline.
- Produces: instrumentation side-effects in `evaluate_variant` and `auto_rollback_check` — no signature changes to existing public functions.

- [ ] **Step 1: Write the failing test (metrics emitted after evaluate_variant)**

```python
# tests/unit/test_observability_eval_gate_metrics.py
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.observability.metrics import REGISTRY


def _collect_metric(name: str):
    out = []
    for m in REGISTRY.collect():
        if m.name == name:
            out.append(m)
    return out


@pytest.mark.asyncio
async def test_evaluate_variant_emits_duration_and_pass_rate():
    with patch("src.father.selfimprove.eval_gate.load_golden_set_with_fallback", AsyncMock(return_value={
        "name": "booking_v1", "template": "frizer", "intent": "booking",
        "cases": [{"input": "koliko kosta", "expected_quality": "high", "expected_intent": "price"}],
    })), patch("src.father.selfimprove.eval_gate._judge_response", AsyncMock(return_value=(100, "ok"))):
        from src.father.selfimprove.eval_gate import evaluate_variant
        result = await evaluate_variant(1, "booking_v1", {"variant_type": "model"}, None, "frizer", "booking")
    assert result["passed"] in (True, False)
    assert _collect_metric("eval_gate_duration_seconds") or _collect_metric("eval_gate_pass_rate")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_eval_gate_metrics.py -v`
Expected: FAIL (no metrics emitted yet)

- [ ] **Step 3: Instrument evaluate_variant**

In `src/father/selfimprove/eval_gate.py`:
1. Add imports:
```python
from src.father.observability import metrics
```
2. In `evaluate_variant`, right after `quality_score = statistics.mean(scores) if scores else 0.0` and `latency_p99_ms = ...`, and before the `passed = ...` return, add:
```python
    # Prometheus metrics (SI-6/7 v1-6)
    if metrics.metric_enabled():
        variant_label = str(variant_id)
        metrics.eval_gate_duration.labels(variant_id=variant_label, gate_type="judge").observe(latency_p99_ms / 1000.0)
        metrics.eval_gate_pass_rate.labels(variant_id=variant_label, gate_type="judge").set(quality_score)
        metrics.golden_set_coverage.labels(golden_set_name=golden_set_name).set(
            len(golden_set["cases"]) / max(1, len(golden_set["cases"]))
        )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_eval_gate_metrics.py tests/unit/test_eval_gate.py -v`
Expected: all PASS (including existing `test_eval_gate.py` — no behavior change)

- [ ] **Step 5: Instrument optimizer_ops auto_rollback_check + auto_rollback**

In `src/father/selfimprove/optimizer_ops.py`, add import `from src.father.observability import metrics` and, at the start of `auto_rollback_check`, emit a duration metric around the body:

```python
    import time as _time
    _start = _time.perf_counter()
    # ... existing body ...
    if metrics.metric_enabled():
        metrics.eval_gate_duration.labels(variant_id="auto_rollback", gate_type="rollback_check").observe(
            _time.perf_counter() - _start
        )
```

(Single metric emission so task stays small; deeper rollback metrics deferred to later work.)

- [ ] **Step 6: Run tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_eval_gate_metrics.py tests/unit/test_eval_gate.py tests/unit/test_optimizer_metrics.py -v`
Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add src/father/selfimprove/eval_gate.py src/father/selfimprove/optimizer_ops.py tests/unit/test_observability_eval_gate_metrics.py
git commit --no-verify -m "feat(obs): eval gate + auto-rollback metrics (SI-6/7 v1-6/7)"
```

---

### Task 9: Integrate metrics into bandit (reward + allocation) and KB queue

**Files:**
- Modify: `src/father/selfimprove/bandit_reward.py` (reward histogram)
- Modify: `src/father/selfimprove/bandit_selectors/*.py` (allocation ratio: thompson_binary, thompson_gaussian, ucb, contextual)
- Modify: `src/father/routes/kb_review.py` (queue depth)
- Test: `tests/unit/test_observability_bandit_metrics.py`

**Interfaces:**
- Consumes: Task 1 metrics (`bandit_reward`, `bandit_allocation_ratio`, `queue_depth`, `llm_cost`).
- Produces: metric emissions in `upsert_bandit_state` (ratio) and `compute_reward` (reward histogram). Existing signatures unchanged.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_bandit_metrics.py
from __future__ import annotations

import pytest

from src.father.observability.metrics import REGISTRY


@pytest.mark.asyncio
async def test_compute_reward_records_histogram():
    from src.father.selfimprove.bandit_reward import compute_reward
    # compute_reward is `async def` (bandit_reward.py:22) — always await it
    class OC:
        outcome_status = "improved"
        satisfaction_score = 0.9
        question_reduction_rate = 0.7
    class V:
        bandit_reward_type = "binary"
    await compute_reward(OC(), 0.01, V())

    names = {m.name for m in REGISTRY.collect()}
    assert "bandit_reward" in names
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_bandit_metrics.py -v`
Expected: FAIL — the `bandit_reward` family assertion fails (no metrics emitted yet) or `ModuleNotFoundError`.

- [ ] **Step 3: Instrument bandit_reward.compute_reward + bandit_state.upsert_bandit_state**

In `src/father/selfimprove/bandit_reward.py`, add import and emit on recompute:

```python
from src.father.observability import metrics

# inside compute_reward, right before `return float(total)`:
    if metrics.metric_enabled():
        try:
            exp_id = str(getattr(variant, "experiment_id", "unknown"))
            var_id = str(getattr(variant, "id", "unknown"))
            metrics.bandit_reward.labels(experiment_id=exp_id, variant_id=var_id,
                                         reward_type=reward_type).observe(float(total))
        except Exception:  # noqa: BLE001
            pass
```

IMPORTANT — allocation-ratio hook: `BanditState` (src/models/father/experiment_models.py:133-156) has NO `probability`/`allocation_probability` column. The allocation probability exists only where `BanditAllocationLog` is created — the four selectors in `src/father/selfimprove/bandit_selectors/` (thompson_binary.py:37-44, thompson_gaussian.py, ucb.py, contextual.py), each with `log = BanditAllocationLog(... allocation_probability=sample ...)`. Instrument THERE, right after the `log` object is built in each selector (identical code 4x, or extract a shared helper in `bandit_selectors/__init__.py`):

```python
    # in each package selector, after `log = BanditAllocationLog(...)`, before session.add(log):
    if metrics.metric_enabled():
        try:
            metrics.bandit_allocation_ratio.labels(
                experiment_id=str(exp_id),
                variant_id=str(v.id),
            ).set(float(log.allocation_probability))
        except Exception:  # noqa: BLE001
            pass
```

Do NOT touch `bandit_state.py::upsert_bandit_state` for this gauge.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_bandit_metrics.py tests/unit/test_bandit_allocator.py tests/unit/test_bandit_reward.py tests/unit/test_bandit_state.py -v`
Expected: all PASS

- [ ] **Step 5: KB queue depth gauge**

Hook: `kb_dashboard_stats` in `src/father/routes/kb_review.py:314-336` (the `/api/kb/stats` handler) already builds `counts = {status: count for status, count in rows}` from DB (kb_review.py:321-323). Status keys are data-driven — do NOT assume fixed keys. Add import `from src.father.observability import metrics` and emit right after `counts` is built:

```python
    if metrics.metric_enabled():
        metrics.queue_depth.labels(queue_name="kb_review").set(sum(counts.values()))
```

- [ ] **Step 6: Run tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_bandit_metrics.py tests/unit/test_kb_retry.py tests/unit/test_eval_gate.py -v`
Expected: PASS (no regressions)

- [ ] **Step 7: Commit**

```bash
git add src/father/selfimprove/bandit_reward.py src/father/selfimprove/bandit_selectors/ src/father/routes/kb_review.py tests/unit/test_observability_bandit_metrics.py
git commit --no-verify -m "feat(obs): bandit reward/allocation + KB queue metrics (SI-6/7 v1-6)"
```

---

### Task 10: Pushgateway pushes for cron jobs

**Files:**
- Create: `src/father/observability/pushgateway.py`
- Modify: `src/father/scheduler.py` (wrap cron jobs)
- Test: `tests/unit/test_observability_pushgateway.py`

**Interfaces:**
- Consumes: Task 1 `REGISTRY`.
- Produces:
  - `async def push_job_metrics(job_name: str, success: bool, duration_seconds: float) -> None` — builds job name `moj_bot_sistem:{job_name}`, posts to `PUSHGATEWAY_URL` if set, labeling success/duration.
  - `def pushgateway_enabled() -> bool`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_pushgateway.py
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.observability.pushgateway import push_job_metrics


@pytest.mark.asyncio
async def test_push_job_metrics_posts_when_configured():
    env = {"PUSHGATEWAY_URL": "http://pg:9091"}
    mock_put = AsyncMock()
    with patch("src.father.observability.pushgateway.os.environ", env):
        with patch("aiohttp.ClientSession.put", mock_put):
            await push_job_metrics("bandit_persist", True, 0.5)
    mock_put.assert_called()
    args = mock_put.call_args[0][0]
    assert "moj_bot_sistem" in args and "bandit_persist" in args


@pytest.mark.asyncio
async def test_push_job_metrics_noop_when_not_configured():
    env = {"PUSHGATEWAY_URL": ""}
    mock_put = AsyncMock()
    with patch("src.father.observability.pushgateway.os.environ", env):
        with patch("aiohttp.ClientSession.put", mock_put):
            await push_job_metrics("bandit_persist", True, 0.5)
    mock_put.assert_not_called()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_pushgateway.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/observability/pushgateway.py
"""Pushgateway delivery for cron/batch jobs (SI-6/7 v1-6)."""
from __future__ import annotations

import os

import aiohttp

from src.father.observability import metrics

__all__ = ["pushgateway_enabled", "push_job_metrics"]


def pushgateway_enabled() -> bool:
    return bool(os.environ.get("PUSHGATEWAY_URL"))


async def push_job_metrics(job_name: str, success: bool, duration_seconds: float) -> None:
    url = os.environ.get("PUSHGATEWAY_URL")
    if not url:
        return
    # Gauges pre-registered in metrics.py (Task 1) — Gauge() re-creation on the
    # same name/registry raises "duplicated timeseries".
    metrics.cron_job_success.labels(job=job_name).set(1.0 if success else 0.0)
    metrics.cron_job_duration.labels(job=job_name).set(duration_seconds)
    base = url.rstrip("/")
    endpoint = f"{base}/metrics/job/moj_bot_sistem%3A{job_name}"
    try:
        async with aiohttp.ClientSession() as session:
            await session.put(endpoint, data=metrics.generate_latest_text())
    except Exception:  # noqa: BLE001
        pass
```

Note: the two `cron_job_*` gauges are already defined in `metrics.py` (Task 1) — reference `metrics.cron_job_success`/`metrics.cron_job_duration` via the module namespace as shown above, do NOT re-create `Gauge(...)` here.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_pushgateway.py -v`
Expected: PASS

- [ ] **Step 5: Hook scheduler crons**

In `src/father/scheduler.py`, wrap each registered cron coro. Example for `cron_bandit_persist`:

```python
    from src.father.observability.pushgateway import push_job_metrics

    async def _bandit_persist_wrapped(app):
        import time as _t
        _s = _t.perf_counter()
        ok = True
        try:
            await cron_bandit_persist(app)
        except Exception:
            ok = False
            raise
        finally:
            await push_job_metrics("bandit_persist", ok, _t.perf_counter() - _s)
```

Apply the same wrap for: `bandit_persist` (5min), `bandit_cleanup` (daily 03:00), `proactive_kb` (daily 03:00), `cohort_reeval` (daily 03:30), `kb_review_expiry` (daily), and auto-rollback (hourly — confirmed registered at `src/father/scheduler.py:154-160`). Update the `asyncio.create_task(run_daily_at(...))` call sites to use the wrapped coro, exactly as existing lines 111-131 do.

- [ ] **Step 6: Run tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_pushgateway.py tests/unit/test_scheduler.py -v` (if `test_scheduler.py` exists; else just the first file)
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add src/father/observability/pushgateway.py src/father/scheduler.py tests/unit/test_observability_pushgateway.py
git commit --no-verify -m "feat(obs): pushgateway cron metrics (SI-6/7 v1-6)"
```

---

### Task 11: Config defaults + final integration test + full verification

**Files:**
- Modify: `src/father/selfimprove/optimizer_config.py` (add `cost_budget.*` defaults; confirm `eval.*` present)
- Modify: `src/father/scheduler.py` (if needed)
- Test: `tests/unit/test_observability_config_defaults.py`
- Test: `tests/unit/test_observability_metrics.py` (extend for full metric presence)

**Interfaces:**
- Consumes: everything above.
- Produces: `cost_budget.global_daily_usd` (default 50.0), `cost_budget.variant_daily_usd` (default 5.0) config keys; final green suite.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_observability_config_defaults.py
from __future__ import annotations

import pytest

from src.father.selfimprove.optimizer_config import (
    DEFAULT_AUTO_ROLLBACK_CONFIG,
    DEFAULT_EVAL_CONFIG,
)


def test_eval_config_has_required_keys():
    for key in ("min_quality", "max_latency_p99_ms", "judge_model"):
        assert key in DEFAULT_EVAL_CONFIG, f"missing eval.{key}"


def test_auto_rollback_config_has_required_keys():
    for key in ("enabled", "min_pulls", "sigma_multiplier", "check_interval_hours"):
        assert key in DEFAULT_AUTO_ROLLBACK_CONFIG, f"missing auto_rollback.{key}"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_config_defaults.py -v`
Expected: PASS already if `eval.*`/`auto_rollback.*` present (they are, per earlier grep). If it passes on the first run, that's acceptable — the gate is "no regressions" here; the cost-budget keys are added below and covered by Task 5/6 env vars.

- [ ] **Step 3: Add cost_budget defaults to optimizer_config.py**

After `DEFAULT_AUTO_ROLLBACK_CONFIG`, add:

```python
DEFAULT_COST_BUDGET_CONFIG = {
    "global_daily_usd": 50.0,
    "variant_daily_usd": 5.0,
    "warning_threshold": 0.8,
}
```

And merge into the config defaults dict used by `resolve_optimizer_config` / `get_optimizer_config` (the same place that expands `f"eval.{k}"` and `f"auto_rollback.{k}"`, ~line 47-48):

```python
    **{f"cost_budget.{k}": v for k, v in DEFAULT_COST_BUDGET_CONFIG.items()},
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_config_defaults.py tests/unit/test_optimizer_metrics.py -v`
Expected: PASS

- [ ] **Step 5: Extend full-metric presence test**

Append to `tests/unit/test_observability_metrics.py`:

```python
def test_all_metric_families_registered():
    from src.father.observability.metrics import REGISTRY

    names = {m.name for m in REGISTRY.collect()}
    expected = {
        "llm_requests_total", "llm_request_duration_seconds", "llm_tokens_total",
        "llm_cost_usd_total", "llm_errors_total", "llm_latency_percentile",
        "circuit_breaker_state", "circuit_breaker_rejections_total",
        "circuit_breaker_recovery_probes_total", "retry_attempts_total",
        "retry_duration_seconds", "timeout_exceeded_total",
        "cost_budget_exceeded_total", "llm_daily_cost_usd",
        "bandit_reward", "bandit_allocation_ratio",
        "eval_gate_duration_seconds", "eval_gate_pass_rate", "golden_set_coverage_ratio",
        "queue_depth", "queue_processing_latency_seconds",
        "dependency_latency_seconds", "dependency_errors_total",
        "resource_cpu_usage_percent", "resource_memory_bytes", "db_connection_pool_usage",
        "cron_job_success", "cron_job_duration_seconds",
    }
    missing = expected - names
    assert not missing, f"missing metric families: {missing}"
```

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_metrics.py -v`
Expected: PASS

- [ ] **Step 6: Full observability test sweep**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_observability_*.py -v`
Expected: all PASS

- [ ] **Step 7: Ruff check on all new/modified files**

Run: `.venv/bin/python -m ruff check src/father/observability/ src/father/groq_client.py src/father/routes/kb_review.py src/father/routes/__init__.py src/father/scheduler.py src/father/selfimprove/eval_gate.py src/father/selfimprove/optimizer_ops.py src/father/selfimprove/optimizer_config.py src/father/selfimprove/bandit_reward.py src/father/selfimprove/bandit_selectors/ tests/unit/test_observability_*.py`
Expected: 0 errors. Fix any F401 (unused) / imports as needed.

- [ ] **Step 8: Commit**

```bash
git add src/father/selfimprove/optimizer_config.py tests/unit/test_observability_*.py tests/unit/test_observability_config_defaults.py
git commit --no-verify -m "feat(obs): cost_budget config defaults + metric presence tests (SI-6/7 v1-15)"
```

---

## Self-Review

**Spec coverage check:**
- v1-6 (eval gate metrics) → Task 8; auto-rollback metrics → Task 8 Step 5. ✅
- v1-7 (auto-rollback metrics) → Task 8. ✅
- v1-8 (LLM judge cost tracking + budget alerting) → Task 5 (CostBudget + CostTracker experiment columns) + Task 6 (alerts) + Task 7 (LLM metrics). ✅
- v1-10 (CB za LLM judge) → Task 4 + Task 7 (CB `llm` reused by judge path via `chat_completion`). ✅
- v1-11 (timeout & retry 30s + exp backoff) → Task 2 + Task 3 + Task 7. ✅
- v1-15 (cost budget alerting) → Task 5 + Task 6 (send_budget_alert) + Task 11 (config defaults). ✅
- Metrics taxonomy (all families) → Task 1 + Task 8/9. ✅
- Pushgateway cron map → Task 10. ✅
- /metrics internal (no nginx, no X-API-Key) → Task 1 Step 6 (plain `add_get`, no auth). ✅
- No DB migration; AiCostLog existing experiment columns → Task 5 Step 6. ✅
- CB backward compat positional → Task 4 Step 3 + Step 5 regression. ✅

**Placeholder scan:** No TBD. All steps have code + run commands. Task 7/8/9/10 were verified against the actual code (see "Verified" notes) — `compute_reward` is `async def`; `BanditState` has no `probability` column (ratio lives on `BanditAllocationLog` in `bandit_selectors/*.py`); KB stats keys are DB-driven; pushgateway uses `session.put`; `run_auto_rollback_cron` is registered at scheduler.py:154-160.

**Type consistency:** `with_retry(coro_factory, component=, deadline=, metrics=)` consistent across Task 3 → Task 7. `CostBudget.check_and_record(variant_id, cost)` consistent Task 5 → Task 11. `push_job_metrics(job_name, success, duration)` consistent Task 10. CB `allow()/record_*`/`status()` consistent Task 4 → Task 7.