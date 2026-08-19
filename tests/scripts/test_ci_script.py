from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_ci_script_exists():
    assert (ROOT / "scripts" / "ci.sh").exists()


def test_ci_script_is_executable():
    p = ROOT / "scripts" / "ci.sh"
    assert (p.stat().st_mode & 0o111) != 0
