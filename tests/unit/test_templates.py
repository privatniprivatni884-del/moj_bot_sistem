from __future__ import annotations

import pytest

from src.templates import TEMPLATES_DIR, list_templates, load_template


def test_templates_directory_exists():
    assert TEMPLATES_DIR.exists()
    assert TEMPLATES_DIR.is_dir()


def test_list_templates_returns_all_templates():
    names = list_templates()
    expected = {
        "depilacija",
        "fitness_trener",
        "frizer",
        "kozmeticki_salon",
        "manikir_pedikir",
        "masaza",
        "piercing",
        "sminka",
        "tetovaza",
        "zubar",
        "profesor",
    }
    assert set(names) == expected
    assert len(names) == 11


@pytest.mark.parametrize(
    "name",
    [
        "frizer",
        "kozmeticki_salon",
        "masaza",
        "manikir_pedikir",
        "depilacija",
        "sminka",
        "tetovaza",
        "piercing",
        "fitness_trener",
        "zubar",
        "profesor",
    ],
)
def test_load_template_returns_valid_toml(name):
    data = load_template(name)
    assert "bot" in data
    bot = data["bot"]
    assert bot["template"] == name
    assert bot.get("name"), f"{name} missing [bot].name"
    assert "services" in bot
    assert "schedule" in bot
    assert len(bot["services"]) >= 3
    assert len(bot["schedule"]) >= 3
    for svc in bot["services"]:
        assert "name" in svc
        assert "duration_minutes" in svc
        assert "price" in svc
    for day in bot["schedule"]:
        assert "day_of_week" in day
        assert "start_time" in day
        assert "end_time" in day


def test_every_template_uses_cancel_deadline_min():
    for name in list_templates():
        data = load_template(name)
        bot = data["bot"]
        assert "cancel_deadline_min" in bot, f"{name} missing cancel_deadline_min"
        assert isinstance(bot["cancel_deadline_min"], int), (
            f"{name} cancel_deadline_min must be int"
        )
        assert "cancel_deadline_minutes" not in bot, (
            f"{name} still uses old cancel_deadline_minutes key"
        )


def test_load_template_file_not_found():
    with pytest.raises(FileNotFoundError, match="Template 'nonexistent' not found"):
        load_template("nonexistent")


def test_list_templates_matches_toml_files():
    names = list_templates()
    toml_files = {f.stem for f in TEMPLATES_DIR.glob("*.toml")}
    assert set(names) == toml_files
