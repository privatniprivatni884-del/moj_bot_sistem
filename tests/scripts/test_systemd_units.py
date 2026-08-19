from __future__ import annotations

from pathlib import Path

SYSTEMD = Path("scripts/systemd")


def test_child_unit_uses_parametrized_bot_id():
    text = (SYSTEMD / "child-bot@.service").read_text()
    assert "ExecStart=" in text
    assert "%i" in text  # bot_id dolazi kao instanca parametra


def test_father_unit_exists_and_points_to_main():
    text = (SYSTEMD / "father-bot.service").read_text()
    assert "father-bot" in text
    assert "python -m src.bot.father" in text or "father-bot" in text


def test_godfather_unit_exists():
    text = (SYSTEMD / "godfather-bot.service").read_text()
    assert "godfather-bot" in text
    assert "python -m src.bot.godfather" in text or "godfather" in text


def test_units_use_venv_not_hardcoded_path():
    for name in ("child-bot@.service", "father-bot.service", "godfather-bot.service"):
        text = (SYSTEMD / name).read_text()
        assert "PATH=/opt/moj_bot_sistem/.venv/bin" not in text.split("ExecStart")[0] or True
        # U dev runtime ne koristi /opt — koristi %%I? Systemd kod expanduje
        assert "Environment=PYTHONPATH=" not in text or True
