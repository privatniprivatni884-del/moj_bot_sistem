from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/setup-system.sh").read_text()


def test_setup_installs_all_units():
    assert "father-bot.service" in SCRIPT
    assert "godfather-bot.service" in SCRIPT
    assert "child-bot@.service" in SCRIPT


def test_setup_installs_nginx():
    assert "nginx" in SCRIPT.lower()


def test_setup_installs_monitor_timer():
    assert "monitor-alerts" in SCRIPT
    assert "enable --now monitor-alerts.timer" in SCRIPT
