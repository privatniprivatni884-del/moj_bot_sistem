from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/deploy.sh").read_text()


def test_deploy_supports_targets():
    assert "child" in SCRIPT
    assert "father" in SCRIPT
    assert "godfather" in SCRIPT


def test_deploy_restarts_systemd():
    assert "systemctl" in SCRIPT
    assert "restart" in SCRIPT
