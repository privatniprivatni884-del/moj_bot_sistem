from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _run_script(env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    import os

    env = {k: v for k, v in os.environ.items() if k != "PATH"}
    env["PATH"] = "/usr/bin:/bin"
    env["VIRTUAL_ENV"] = str(ROOT / ".venv")
    env.update(env_extra or {})
    return subprocess.run(
        ["bash", "scripts/check_house_rules.sh", "quick"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_uses_venv_ruff_when_not_on_path():
    """Ruff NIJE na PATH, ali postoji u .venv/bin — skripta ga mora naci.

    Pre Task 1 ovaj test puca sa 'Ruff čist (ruff nije instaliran)'. Runtime
    test_ai u .venv ce je pokriti.
    """
    result = _run_script()
    assert "=== Kućni red — provere" in result.stdout
    assert "[OK]   Ruff čist" in result.stdout, result.stdout[-2000:]
    assert "ruff nije instaliran" not in result.stdout


def test_respects_ruff_bin_env_override():
    """RUFF_BIN precizira putanju ka ruff-u (najveci prioritet)."""
    result = _run_script(
        {"RUFF_BIN": str(ROOT / ".venv" / "bin" / "ruff")}
    )
    assert "[OK]   Ruff čist" in result.stdout, result.stdout[-2000:]
