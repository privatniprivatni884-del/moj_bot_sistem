from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/backup.sh").read_text()


def test_backup_includes_config():
    assert "config" in SCRIPT.lower()
    assert "*.toml" in SCRIPT or "config/*.toml" in SCRIPT


def test_backup_includes_env():
    assert ".env" in SCRIPT
