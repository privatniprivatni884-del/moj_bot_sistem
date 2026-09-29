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
