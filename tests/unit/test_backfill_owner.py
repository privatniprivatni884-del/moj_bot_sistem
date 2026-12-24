"""backfill_owner_settings (F2.6): toml [bot] settings → Owner kolone (plan).

Brief Task 12: skript čita stare toml-ove `[bot]` settings → UPDATE Owner
kolona; `--dry-run` default. Testiraju se ČISTE plan funkcije (tmp_path
toml + lažni redovi) — DB izvršavanje je tanak sloj iznad plana (isti
uzorak kao migrate_tokens_to_db / test_migrate_tokens, F1.6).
"""

import toml

from scripts.backfill_owner_settings import (
    DEFAULT_SETTINGS,
    SETTINGS_KEYS,
    plan_backfill,
    read_bot_settings,
)


def _write_toml(tmp_path, bot_id, bot_section):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(exist_ok=True)
    path = cfg_dir / f"{bot_id}.toml"
    with open(path, "w") as f:
        toml.dump({"bot": bot_section}, f)
    return path


def test_read_bot_settings_extracts_keys_and_defaults(tmp_path):
    path = _write_toml(
        tmp_path,
        "bot-a",
        {
            "owner_id": 42,
            "booking_horizon_days": 45,
            "cancel_deadline_min": 90,
            "base_currency": "EUR",
        },
    )
    info = read_bot_settings(path)
    assert info is not None
    assert info["owner_id"] == 42
    s = info["settings"]
    # eksplicitne toml vrednosti
    assert s["booking_horizon_days"] == 45
    assert s["cancel_deadline_min"] == 90
    assert s["base_currency"] == "EUR"
    # key-ovi odsutni u toml-u → modeli/defaulti (F2.1)
    assert s["booking_type"] == DEFAULT_SETTINGS["booking_type"]
    assert s["buffer_minutes"] == DEFAULT_SETTINGS["buffer_minutes"]
    assert s["display_currency"] == DEFAULT_SETTINGS["display_currency"]
    assert set(s) == set(SETTINGS_KEYS)


def test_read_bot_settings_no_bot_section(tmp_path):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    path = cfg_dir / "bot-x.toml"
    with open(path, "w") as f:
        toml.dump({"database": {"host": "h"}}, f)
    assert read_bot_settings(path) is None


def test_read_bot_settings_no_owner_id(tmp_path):
    path = _write_toml(tmp_path, "bot-y", {"template": "frizer"})
    assert read_bot_settings(path) is None


def test_plan_backfill_update_vs_skip_no_owner():
    toml_settings = {
        "bot-a": {"owner_id": 1, "settings": dict(DEFAULT_SETTINGS)},
        "bot-b": {"owner_id": 2, "settings": dict(DEFAULT_SETTINGS)},
    }
    # bot-b šema ne sadrži owner red (lažni redovi)
    db_owners = {"bot-a": {1}, "bot-b": set()}

    items = plan_backfill(toml_settings, db_owners)

    by_bot = {it["bot_id"]: it for it in items}
    assert by_bot["bot-a"]["status"] == "update"
    assert by_bot["bot-b"]["status"] == "skip-no-owner"
    # settings nose kroz plan (za --apply)
    assert by_bot["bot-a"]["settings"] == DEFAULT_SETTINGS


def test_plan_backfill_unknown_bot_skips():
    """bot čija šema uopšte ne postoji u db_owners → skip-no-owner (ne crash)."""
    toml_settings = {
        "bot-c": {"owner_id": 3, "settings": dict(DEFAULT_SETTINGS)},
    }
    items = plan_backfill(toml_settings, {})
    assert items[0]["status"] == "skip-no-owner"


def test_plan_backfill_deterministic_order():
    toml_settings = {
        "z-bot": {"owner_id": 1, "settings": dict(DEFAULT_SETTINGS)},
        "a-bot": {"owner_id": 2, "settings": dict(DEFAULT_SETTINGS)},
    }
    items = plan_backfill(toml_settings, {"z-bot": {1}, "a-bot": {2}})
    assert [it["bot_id"] for it in items] == ["a-bot", "z-bot"]
