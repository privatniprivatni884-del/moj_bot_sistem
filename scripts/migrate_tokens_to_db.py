#!/usr/bin/env python3
"""Token migracija u DB (F1.6; spec A1) — dry-run je default, `--apply`.

Skenira config/*.toml (samo child botovi — infra toml-ovi isključeni) i
poređuje sa father.bot_registry:
  - token u toml-u + nema DB reda    -> insert (ako je dešifrujući aktuelnim ključem)
  - token u toml-u + DB red postoji  -> skip (DB exists)
  - prazan token                     -> skip (skip-empty-token)
  - ne-dešifrujući                   -> skip + report (ručno; npr. stari ključ)

Usage:
    python3 scripts/migrate_tokens_to_db.py --dry-run
    python3 scripts/migrate_tokens_to_db.py --apply
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path

import toml

# Load .env automatically (isti pattern kao update_bot_token.py)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass  # dotenv nije instaliran, pretpostavi da je env već postavljen

# Ensure project root in path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

INFRA_TOMLS = {"config.toml", "father.toml", "godfather.toml", "botops.toml"}


@dataclass(frozen=True)
class PlanItem:
    bot_id: str
    action: str  # insert | skip-db-exists | skip-empty-token | skip-undecryptable | skip-error
    detail: str = ""


def plan_migration(toml_paths, db_rows) -> list[PlanItem]:
    """Čista plan-funkcija: (putanje do toml-ova, bot_ids iz registry-a) -> PlanItems.

    Redosled provera: prazan token -> DB red postoji -> dešifririvost -> insert.
    """
    from src.security import decrypt_token

    existing = set(db_rows)
    items: list[PlanItem] = []
    for p in toml_paths:
        bot_id = Path(p).stem
        try:
            cfg = toml.load(p)
        except Exception as e:  # prikaži, ne lomi plan
            items.append(PlanItem(bot_id, "skip-error", str(e)[:80]))
            continue
        enc = (cfg.get("bot") or {}).get("token_encrypted", "")
        if not enc:
            items.append(PlanItem(bot_id, "skip-empty-token"))
            continue
        if bot_id in existing:
            items.append(PlanItem(bot_id, "skip-db-exists"))
            continue
        try:
            decrypt_token(enc)
        except Exception:
            items.append(
                PlanItem(bot_id, "skip-undecryptable", "stari ključ/garbage — ručno")
            )
            continue
        items.append(PlanItem(bot_id, "insert", f"cipher_len={len(enc)}"))
    return items


def _child_tomls(config_dir: Path) -> list[Path]:
    return sorted(p for p in config_dir.glob("*.toml") if p.name not in INFRA_TOMLS)


async def _db_bot_ids(db_cfg) -> set[str]:
    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.models.father import BotRegistry

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (await session.execute(select(BotRegistry.bot_id))).scalars().all()
    return set(rows)


async def _apply_inserts(items: list[PlanItem], db_cfg, config_dir: Path) -> int:
    """Insert item-a sa akcijom `insert` u father.bot_registry."""
    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.models.father import BotRegistry

    inserts = [i for i in items if i.action == "insert"]
    if not inserts:
        return 0
    sm = get_sessionmaker(db_cfg)
    done = 0
    async with sm() as session:
        for item in inserts:
            cfg = toml.load(config_dir / f"{item.bot_id}.toml")
            bot = cfg.get("bot") or {}
            enc = bot.get("token_encrypted", "")
            owner_id = int(bot.get("owner_id") or 0)
            if owner_id <= 0:
                raise ValueError(
                    f"migrate: {item.bot_id} — owner_id nedostaje/neispravan u "
                    "toml-u (fail-fast; odbijam insert sa sentinelom 0)"
                )
            existing = (
                await session.execute(
                    select(BotRegistry).where(BotRegistry.bot_id == item.bot_id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue  # trka: već postoji
            session.add(
                BotRegistry(
                    bot_id=item.bot_id,
                    token_encrypted=enc,
                    owner_telegram_id=owner_id,
                    template=bot.get("template", ""),
                    status="active",
                    is_active=True,
                )
            )
            done += 1
        await session.commit()
    return done


def main() -> int:
    parser = argparse.ArgumentParser(description="Token migracija u DB (F1.6)")
    parser.add_argument("--config-dir", default="config")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="samo izveštaj (default)")
    group.add_argument("--apply", action="store_true", help="ubaci nedostajuće redove")
    args = parser.parse_args()

    config_dir = Path(args.config_dir)
    toml_paths = _child_tomls(config_dir)
    if not toml_paths:
        print("Nema child toml-ova za migraciju.")
        return 0

    from src.config import load_config

    db_cfg = load_config("config").database
    db_rows = asyncio.run(_db_bot_ids(db_cfg))
    items = plan_migration(toml_paths, db_rows)

    print(f"{'bot_id':<28} {'akcija':<22} detail")
    for it in items:
        print(f"{it.bot_id:<28} {it.action:<22} {it.detail}")

    if args.apply:
        n = asyncio.run(_apply_inserts(items, db_cfg, config_dir))
        print(f"✅ Applied: {n} insert(ova)")
    else:
        n_ins = sum(1 for i in items if i.action == "insert")
        print(f"(dry-run) insert kandidata: {n_ins} — za upis koristi --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
