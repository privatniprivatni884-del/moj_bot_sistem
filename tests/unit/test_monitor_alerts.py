from __future__ import annotations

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
