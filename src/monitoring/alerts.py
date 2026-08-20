"""Monitoring alerts — periodic checks + Telegram obavestavanje.

Proverava:
  - systemd servise (child-bot@*, father-bot, godfather-bot) preko
    `systemctl --user list-units`
  - DB (/health db status) preko HTTP poziva na /health endpoint-e
  - send Telegram poruku vlasniku (operatoru) preko send_telegram

Dedup: max 1 poruka / incident / dedup_minutes.
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import aiohttp

logger = logging.getLogger(__name__)


def _incident_key(target: str, event: str) -> str:
    return f"{target}|{event}"


@dataclass
class AlertsMonitor:
    dedup_minutes: int = 30
    health_urls: list = field(
        default_factory=lambda: [
            "http://127.0.0.1:8001/health",
            "http://127.0.0.1:8002/health",
        ]
    )
    alert_times: dict = field(default_factory=dict)
    owner_id: int | None = None
    telegram_token: str | None = None

    def __post_init__(self) -> None:
        if self.owner_id is None:
            self.owner_id = int(os.environ.get("ALERT_OWNER_ID", "0") or 0)
        if self.telegram_token is None:
            self.telegram_token = os.environ.get("ALERT_TELEGRAM_TOKEN", "") or None

    def should_alert(self, incident_key: str) -> bool:
        last = self.alert_times.get(incident_key)
        if last is None:
            return True
        age = datetime.now(timezone.utc) - last
        return age >= timedelta(minutes=self.dedup_minutes)

    def record_sent(self, incident_key: str) -> None:
        self.alert_times[incident_key] = datetime.now(timezone.utc)

    def check_services(self) -> list[str]:
        """Vraca listu down servisa (imena)."""

        expected_patterns = ("father-bot", "godfather-bot", "child-bot@")

        def _probe(scope: list[str]) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["systemctl", *scope, "list-units", "--type=service",
                 "--all", "--no-legend", "--plain"],
                capture_output=True,
                text=True,
                timeout=10,
            )

        def _has_bots(stdout: str) -> bool:
            return any(
                parts and parts[0].startswith(expected_patterns)
                for line in stdout.splitlines()
                for parts in [line.split()]
            )

        # Botovi mogu biti u user ili system scope; koristi onaj gde su prisutni.
        result = None
        for scope in (["--user"], []):
            res = _probe(scope)
            if res.returncode != 0:
                logger.warning("systemctl nije dostupan: %s", res.stderr.strip())
                continue
            if _has_bots(res.stdout):
                result = res
                break
        if result is None:
            return []
        down = []
        for line in result.stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            name, state = parts[0], (parts[2] if len(parts) > 2 else "")
            if not any(name.startswith(p) for p in expected_patterns):
                continue
            if state not in ("active", "activating"):
                down.append(name)
        return down

    async def check_health(self) -> dict[str, bool]:
        """Vraca mapu url -> is_ok."""

        results: dict[str, bool] = {}
        async with aiohttp.ClientSession() as session:
            for url in self.health_urls:
                try:
                    async with session.get(url, timeout=5) as resp:
                        data = await resp.json()
                        results[url] = resp.status == 200 and data.get("db") is True
                except Exception:
                    results[url] = False
        return results

    async def send_alert(self, text: str) -> bool:
        if not self.telegram_token or not self.owner_id:
            logger.warning("ALERT_TELEGRAM_TOKEN ili ALERT_OWNER_ID nisu postavljeni — ne saljem")
            return False
        from src.services.telegram_sender import send_telegram

        return await send_telegram(self.telegram_token, self.owner_id, text)

    async def run_once(self) -> list[str]:
        """Pokrece jednu proveru, salje poruke za nove/ponovljene incidente."""

        sent: list[str] = []
        for service in self.check_services():
            key = _incident_key(service, "down")
            if self.should_alert(key):
                msg = f"⚠️ Servis *{service}* nije aktivan."
                ok = await self.send_alert(msg)
                if ok:
                    self.record_sent(key)
                    sent.append(key)

        health = await self.check_health()
        for url, ok in health.items():
            if not ok:
                key = _incident_key(url, "unhealthy")
                if self.should_alert(key):
                    msg = f"⚠️ Health check *{url}* je neuspeo."
                    ok_sent = await self.send_alert(msg)
                    if ok_sent:
                        self.record_sent(key)
                        sent.append(key)
        return sent
