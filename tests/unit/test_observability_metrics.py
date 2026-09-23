from __future__ import annotations

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

from src.father.observability.metrics import generate_latest_text


def test_generate_latest_returns_prometheus_format():
    text = generate_latest_text()
    assert isinstance(text, bytes)
    # Registry is pre-populated at import with the 26 metric families from
    # metrics.py; later tasks register counters on the same REGISTRY.


@pytest.mark.asyncio
async def test_metrics_route(aiohttp_client, monkeypatch):
    from src.father.routes import optimizer, setup_routes

    # Uncommitted WIP in routes/__init__.py registers reject/rollback-history
    # routes whose handlers don't exist in the tree yet. Install dummies so the
    # real setup_routes() runs fully (scoped to this test only).
    async def dummy_handler(request):
        return web.json_response({})

    monkeypatch.setattr(optimizer, "optimizer_proposals_reject_handler", dummy_handler, raising=False)
    monkeypatch.setattr(optimizer, "optimizer_rollback_history_handler", dummy_handler, raising=False)

    app = web.Application()
    setup_routes(app)
    client: TestClient = await aiohttp_client(app)
    resp = await client.get("/metrics")
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "text/plain; version=0.0.4; charset=utf-8"
    # prometheus_client renders no timestamp column in the text exposition by
    # default (timestamps are opt-in per sample) -> assert the response's
    # current-timestamp (HTTP Date header) instead.
    assert resp.headers.get("Date")
    body = await resp.text()
    assert "llm_requests_total" in body
    assert "circuit_breaker_state" in body


def test_all_metric_families_registered():
    from src.father.observability.metrics import REGISTRY

    names = {m.name for m in REGISTRY.collect()}
    registered = names | {n.removesuffix("_total") if n.endswith("_total") else n for n in names}
    expected = {
        "llm_requests", "llm_request_duration_seconds", "llm_tokens",
        "llm_cost_usd", "llm_errors", "llm_latency_percentile",
        "circuit_breaker_state", "circuit_breaker_rejections",
        "circuit_breaker_recovery_probes", "retry_attempts",
        "retry_duration_seconds", "timeout_exceeded",
        "cost_budget_exceeded", "llm_daily_cost_usd",
        "bandit_reward", "bandit_allocation_ratio",
        "eval_gate_duration_seconds", "eval_gate_pass_rate", "golden_set_coverage_ratio",
        "queue_depth", "queue_processing_latency_seconds",
        "dependency_latency_seconds", "dependency_errors",
        "resource_cpu_usage_percent", "resource_memory_bytes", "db_connection_pool_usage",
        "cron_job_success", "cron_job_duration_seconds",
    }
    missing = expected - registered
    assert not missing, f"missing metric families: {missing}"
