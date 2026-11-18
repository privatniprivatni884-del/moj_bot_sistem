"""Shared Prometheus registry and metric definitions (SI-6/7 v1-6).

Deliberately separate from src/father/selfimprove/metrics.py (business
aggregation facade). This module owns ONLY the Prometheus exposition surface.

Producer/Consumer Table (A22, §9.1):

+--------------------------+-----------+-------------------------+
| Series                   | Producer  | Consumers               |
+==========================+===========+=========================+
| llm_requests_total       | groq_client, openrouter_client | dashboards, alerts |
| llm_request_duration_sec | groq_client, openrouter_client | dashboards, alerts |
| llm_tokens_total         | groq_client, openrouter_client | dashboards, cost calc |
| llm_cost_usd_total       | groq_client, openrouter_client | dashboards, budget alerts |
| llm_errors_total         | groq_client, openrouter_client | dashboards, alerting |
| llm_latency_percentile   | groq_client, openrouter_client | dashboards |
| llm_cost_usd_total       | (no producer) | dashboards, cost budgets |
| llm_latency_percentile   | (no producer) | dashboards |
| dependency_latency_sec   | (no producer) | — |
| dependency_errors_total  | (no producer) | — |
+--------------------------+-----------+-------------------------+

Series with no producer are excluded from alert inputs in this phase.
The single producer (llm_* via groq_client/openrouter_client) is updated atomically.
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
    "llm_requests_total", "LLM calls by role/model/status/provider",
    ["agent_role", "model", "status", "provider"], registry=REGISTRY,
)
_llm_duration = Histogram(
    "llm_request_duration_seconds", "LLM request latency",
    ["agent_role", "model", "provider"],
    buckets=(1, 2.5, 5, 10, 30, 60, 120), registry=REGISTRY,
)
_llm_tokens = Counter(
    "llm_tokens_total", "Token usage", ["agent_role", "model", "direction", "provider"], registry=REGISTRY,
)
_llm_cost = Counter(
    "llm_cost_usd_total", "LLM cost in USD", ["agent_role", "model", "provider"], registry=REGISTRY,
)
_llm_errors = Counter(
    "llm_errors_total", "LLM errors by type", ["agent_role", "model", "error_type", "provider"], registry=REGISTRY,
)
_llm_latency_percentile = Summary(
    "llm_latency_percentile", "LLM latency summary p50/p95/p99",
    ["agent_role", "model", "provider"], registry=REGISTRY,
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

# BotOps Agent metrics (Phase 1)

# Tier escalation
llm_tier_escalation = Counter(
    "llm_tier_escalation_total", "LLM tier escalations",
    ["from_tier", "to_tier", "model"], registry=REGISTRY,
)

# Health checks
llm_health_check = Counter(
    "llm_health_check_total", "LLM health check results",
    ["model", "provider", "status"], registry=REGISTRY,
)

# Rate limit events
llm_rate_limit_hit = Counter(
    "llm_rate_limit_hit_total", "Rate limit hits",
    ["model", "provider"], registry=REGISTRY,
)

# Cost tracking (reuse existing llm_daily_cost)


def metric_enabled() -> bool:
    return os.environ.get("METRICS_ENABLED", "true").lower() not in ("0", "false", "off", "no")


def generate_latest_text() -> bytes:
    return generate_latest(REGISTRY)
