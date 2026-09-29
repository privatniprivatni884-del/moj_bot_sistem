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
