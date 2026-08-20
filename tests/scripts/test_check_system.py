from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_check_system_lists_units_dynamically():
    source = (ROOT / "scripts" / "check_system.sh").read_text()
    assert "child-frizer" not in source, "ne sme da hardkoduje child-frizer"
    assert "list-units" in source
    assert "child-bot@" in source
    assert "father-bot" in source
    assert "godfather-bot" in source


def test_check_system_probes_both_scopes():
    source = (ROOT / "scripts" / "check_system.sh").read_text()
    # Botovi mogu biti u user scope ili system scope (/etc/systemd/system).
    assert "probe_scope" in source, "mora da proba oba scope-a"
    assert "--user" in source
    assert "systemctl $probe_scope list-units" in source
    assert "BOT_SCOPE" in source


def test_check_system_reads_health_json():
    source = (ROOT / "scripts" / "check_system.sh").read_text()
    assert "curl" in source
    assert "/health" in source
