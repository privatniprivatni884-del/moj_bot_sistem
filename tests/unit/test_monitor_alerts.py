from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from src.monitoring.alerts import AlertsMonitor, _incident_key


def test_incident_key_normalizes():
    assert _incident_key("child-bot@abc", "down") == "child-bot@abc|down"
    assert _incident_key("father-bot", "down") == "father-bot|down"


def test_dedup_within_window():
    mon = AlertsMonitor(dedup_minutes=30)
    k = _incident_key("father-bot", "down")
    assert mon.should_alert(k)

    # Prva poruka je poslata — odmah ne sme ponovo
    mon.record_sent(k)
    assert not mon.should_alert(k)

    # Posle 29 min i dalje ne sme (window nije istekao)
    future_recent = datetime.now(timezone.utc) - timedelta(minutes=1)
    mon.alert_times[k] = future_recent
    assert not mon.should_alert(k)

    # Posle 31 min sme ponovo
    old = datetime.now(timezone.utc) - timedelta(minutes=31)
    mon.alert_times[k] = old
    assert mon.should_alert(k)


@pytest.mark.asyncio
async def test_run_once_with_no_failures(monkeypatch):
    mon = AlertsMonitor()
    async def _health_ok():
        return {"father": True, "godfather": True}

    monkeypatch.setattr(mon, "check_health", _health_ok)
    monkeypatch.setattr(mon, "check_services", lambda: [])
    messages = []
    monkeypatch.setattr(mon, "send_alert", lambda text, **kw: messages.append(text))
    await mon.run_once()
    assert messages == []


def test_check_services_uses_active_column_and_all(monkeypatch):
    monkeypatch.setattr(
        "src.monitoring.alerts.subprocess.run",
        lambda *a, **kw: subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(
                "father-bot.service loaded active running\n"
                "godfather-bot.service loaded active exited\n"
                "child-bot@abc.service loaded failed failed\n"
                "child-bot@def.service loaded inactive dead\n"
                "unrelated.service loaded active running\n"
            ),
        ),
    )
    down = AlertsMonitor().check_services()
    assert down == ["child-bot@abc.service", "child-bot@def.service"]


def test_check_services_falls_back_to_system_scope(monkeypatch):
    """Ako user scope nema botove, mora da proba system scope (/etc/systemd/system)."""
    calls = []

    def _fake_run(args, **kw):
        calls.append(args)
        if "--user" in args:
            return subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout="unrelated.service loaded active running\n",
            )
        return subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(
                "father-bot.service loaded active running\n"
                "godfather-bot.service loaded failed failed\n"
            ),
        )

    monkeypatch.setattr("src.monitoring.alerts.subprocess.run", _fake_run)
    down = AlertsMonitor().check_services()
    assert down == ["godfather-bot.service"]
    # mora da je probao oba scope-a: --user pa system (bez --user)
    assert any("--user" in args for args in calls)
    assert any("--user" not in args for args in calls)
