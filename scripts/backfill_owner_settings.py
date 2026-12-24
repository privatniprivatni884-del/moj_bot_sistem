"""Backfill Owner settings kolona iz starih toml-ova (F2.6; spec F2).

Čita `config/<bot_id>.toml` `[bot]` settings → UPDATE `owners` kolona u
child šemi svakog bota (booking_type, buffer_minutes, booking_horizon_days,
cancel_deadline_min, base_currency, display_currency). Key-ovi odsutni u
toml-u dobijaju F2.1 defaulte (iste kao BotConfig/model).

`--dry-run` je DEFAULT (izveštaj bez upisa); `--apply` izvršava UPDATE.

Upotreba:
    python3 scripts/backfill_owner_settings.py --dry-run
    python3 scripts/backfill_owner_settings.py --apply
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import toml
from sqlalchemy import text

# Ensure project root in path (kućni pattern, migrate_tokens_to_db.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SETTINGS_KEYS = (
    "booking_type",
    "buffer_minutes",
    "booking_horizon_days",
    "cancel_deadline_min",
    "base_currency",
    "display_currency",
)

# F2.1 defaulti — isti u modelu, _setup_db ALTER-u i BotConfig-u
DEFAULT_SETTINGS = {
    "booking_type": "fixed",
    "buffer_minutes": 0,
    "booking_horizon_days": 30,
    "cancel_deadline_min": 120,
    "base_currency": "RSD",
    "display_currency": "RSD",
}

_UPDATE_SQL = text(
    "UPDATE owners SET booking_type = :booking_type,"
    " buffer_minutes = :buffer_minutes,"
    " booking_horizon_days = :booking_horizon_days,"
    " cancel_deadline_min = :cancel_deadline_min,"
    " base_currency = :base_currency,"
    " display_currency = :display_currency"
    " WHERE telegram_id = :owner_id"
)


def read_bot_settings(toml_path: Path) -> dict | None:
    """`[bot]` settings iz toml-a; None ako nema [bot] sekcije/owner_id."""
    raw = toml.load(toml_path)
    bot = raw.get("bot")
    if not isinstance(bot, dict) or "owner_id" not in bot:
        return None
    settings = {k: bot.get(k, DEFAULT_SETTINGS[k]) for k in SETTINGS_KEYS}
    return {"owner_id": int(bot["owner_id"]), "settings": settings}


def plan_backfill(
    toml_settings: dict[str, dict], db_owners: dict[str, set[int]]
) -> list[dict]:
    """Čist plan: {bot_id: read_bot_settings result} × postojeći Owner redovi.

    status: `update` (Owner red postoji u child šemi) ili `skip-no-owner`
    (šema nepostojeca/Owner red odsutan — glasno u izveštaju, bez crash-a).
    """
    items = []
    for bot_id in sorted(toml_settings):
        info = toml_settings[bot_id]
        if info is None:
            continue
        owners = db_owners.get(bot_id, set())
        status = "update" if info["owner_id"] in owners else "skip-no-owner"
        items.append(
            {
                "bot_id": bot_id,
                "status": status,
                "owner_id": info["owner_id"],
                "settings": dict(info["settings"]),
            }
        )
    return items


def _child_tomls(config_dir: Path) -> list[Path]:
    """Svi <bot_id>.toml u config_dir osim infra config.toml."""
    if not config_dir.is_dir():
        return []
    return sorted(
        p for p in config_dir.glob("*.toml") if p.stem != "config"
    )


async def _db_owners(db_cfg, bot_ids: list[str]) -> dict[str, set[int]]:
    """{bot_id: {Owner.telegram_id}} — po child šemi; greška → prazan skup."""
    from sqlalchemy import select

    from src.database import child_session
    from src.models.child import Owner

    result: dict[str, set[int]] = {}
    for bot_id in bot_ids:
        try:
            async with child_session(db_cfg, bot_id) as session:
                rows = (
                    await session.execute(select(Owner.telegram_id))
                ).scalars().all()
                result[bot_id] = set(rows)
        except Exception:
            result[bot_id] = set()
    return result


async def _apply_updates(items: list[dict], db_cfg) -> int:
    """UPDATE Owner kolona za svaki `update` item; vraća broj commit-ovih redova."""
    from src.database import child_session

    count = 0
    for item in items:
        if item["status"] != "update":
            continue
        params = {"owner_id": item["owner_id"], **item["settings"]}
        async with child_session(db_cfg, item["bot_id"]) as session:
            result = await session.execute(_UPDATE_SQL, params)
            await session.commit()
            count += result.rowcount
    return count


async def _backfill(
    db_cfg, toml_settings: dict, do_apply: bool
) -> tuple[list[dict], int]:
    """JEDAN event loop (DGR-48): engine keš u src.database vezuje se za loop
    — dva asyncio.run poziva pucaju 'Future attached to a different loop'
    (isti razlog kao token_resolver.py dizajn-napomena)."""
    db_owners = await _db_owners(db_cfg, list(toml_settings))
    items = plan_backfill(toml_settings, db_owners)

    print(f"=== Backfill Owner settings ({len(items)} bot-ova) ===")
    for item in items:
        mark = "UPDATE" if item["status"] == "update" else "SKIP (nema Owner reda)"
        s = item["settings"]
        print(
            f"  {item['bot_id']}: {mark} — owner_id={item['owner_id']}, "
            f"booking_type={s['booking_type']}, buffer={s['buffer_minutes']}, "
            f"horizon={s['booking_horizon_days']}, "
            f"cancel_deadline={s['cancel_deadline_min']}, "
            f"base={s['base_currency']}, display={s['display_currency']}"
        )

    count = 0
    if do_apply:
        count = await _apply_updates(items, db_cfg)
        print(f"=== --apply: UPDATE commits na {count} red-ova ===")
    else:
        n_update = sum(1 for i in items if i["status"] == "update")
        print(f"(dry-run) update kandidata: {n_update} — za upis koristi --apply")
    return items, count


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Backfill Owner settings iz toml-ova (F2.6)"
    )
    parser.add_argument("--config-dir", default="config")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run", action="store_true", help="samo izveštaj (default)"
    )
    group.add_argument(
        "--apply", action="store_true", help="izvrši UPDATE Owner kolona"
    )
    args = parser.parse_args()

    config_dir = Path(args.config_dir)
    tomls = _child_tomls(config_dir)
    toml_settings = {
        p.stem: read_bot_settings(p) for p in tomls
    }
    toml_settings = {k: v for k, v in toml_settings.items() if v is not None}

    if not toml_settings:
        print("Nema <bot_id>.toml sa [bot] sekcijom — nema šta da se backfill-uje.")
        return 0

    from src.config import load_config

    db_cfg = load_config("config").database
    asyncio.run(_backfill(db_cfg, toml_settings, args.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
