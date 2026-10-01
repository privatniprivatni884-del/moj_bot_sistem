""":mod:`scripts.cleanup_orphan_schemas`

Genericko ciscenje sirotih DB shemа.

Izvor istine za validne sheme:
  - reserverane sheme: father, godfather, public, pg_*, information_schema
  - sheme generisane iz bot_id-jeva u 'father.bot_registry'
    (shema = bot_id.replace('-', '_'))

Koristi iste config klase kao aplikacija (src.config.load_config('config')).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESERVED = {"father", "godfather", "public"}


class RegistryUnavailableError(RuntimeError):
    """father.bot_registry nije dostupan — ne mogu se utvrditi validne sheme."""


def _is_reserved(schema: str) -> bool:
    return (
        schema in RESERVED
        or schema.startswith("pg_")
        or schema == "information_schema"
    )


async def list_schemas(db_url: str) -> list[str]:
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(
                text("SELECT schema_name FROM information_schema.schemata ORDER BY schema_name")
            )
            return [r[0] for r in res.all()]
    finally:
        await engine.dispose()


async def get_registered_bot_ids(db_url: str) -> set[str] | None:
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(
                text("SELECT bot_id FROM father.bot_registry")
            )
            return {r[0].replace("-", "_") for r in res.all()}
    except Exception:
        return None
    finally:
        await engine.dispose()


async def discover_orphan_schemas(db_url: str) -> list[str]:
    all_schemas = await list_schemas(db_url)
    valid = await get_registered_bot_ids(db_url)
    if valid is None:
        raise RegistryUnavailableError(
            "father.bot_registry nije dostupan — ne mogu odrediti validne sheme."
        )
    return [
        s
        for s in all_schemas
        if not _is_reserved(s) and s not in valid
    ]


def classify_orphans(
    orphans: list[str],
    row_counts: dict[str, int],
    allowed: set[str],
) -> tuple[list[str], list[tuple[str, int]]]:
    removable: list[str] = []
    refused: list[tuple[str, int]] = []
    for schema in orphans:
        rows = row_counts.get(schema, 0)
        if rows == 0 or schema in allowed:
            removable.append(schema)
        else:
            refused.append((schema, rows))
    return removable, refused


def _is_valid_ident(value: str) -> bool:
    return bool(value) and all(c.isalnum() or c == "_" for c in value)


async def count_rows(db_url: str, schema: str) -> int:
    if not _is_valid_ident(schema):
        raise ValueError(f"nebezbedan naziv sheme: {schema!r}")
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            tables = (
                await conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :s AND table_type = 'BASE TABLE'"
                    ),
                    {"s": schema},
                )
            ).scalars().all()
            total = 0
            for table in tables:
                if not _is_valid_ident(table):
                    raise ValueError(f"nebezbedan naziv tabele: {table!r}")
                count = (
                    await conn.execute(text(f'SELECT COUNT(*) FROM "{schema}"."{table}"'))
                ).scalar_one()
                total += int(count)
            return total
    finally:
        await engine.dispose()


async def drop_schemas(db_url: str, schemas: list[str]) -> None:
    engine = create_async_engine(db_url)
    try:
        async with engine.begin() as conn:
            for s in schemas:
                await conn.execute(text(f'DROP SCHEMA IF EXISTS "{s}" CASCADE'))
    finally:
        await engine.dispose()


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-url", default="", help="Async DB URL (default: iz config/config.toml)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Prikuplja listu i stampa je, ali ne brise (default)")
    parser.add_argument("--execute", action="store_true", help="Zaista brise utvrdjene sheme")
    parser.add_argument("--allow", action="append", default=[],
                        help="Sema koja sme da se obrise iako ima redove (ponovljivo)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    log = logging.getLogger("cleanup_orphan_schemas")

    if not args.db_url:
        from src.config import load_config

        cfg = load_config("config")
        args.db_url = cfg.database.url

    if not (args.execute or args.dry_run):
        args.dry_run = True  # bezbedno po defaultu

    try:
        orphans = await discover_orphan_schemas(args.db_url)
    except RegistryUnavailableError as exc:
        log.error("%s Obustavljam (bez brisanja).", exc)
        return 2

    if not orphans:
        log.info("Nema sirotih shema. Sve je cisto.")
        return 0

    log.info("Pronadjeno %d sirotih shema: %s", len(orphans), ", ".join(orphans))

    try:
        row_counts = {s: await count_rows(args.db_url, s) for s in orphans}
    except ValueError as exc:
        log.error("Neuspešno brojanje redova: %s", exc)
        return 2
    removable, refused = classify_orphans(orphans, row_counts, set(args.allow))

    if refused:
        log.error(
            "Odbijeno %d shema sa podacima (nisam obrisan): %s",
            len(refused),
            ", ".join(f"{s} ({n} redova)" for s, n in refused),
        )
        log.error(
            "Ako je brisanje namerno, potvrdi: --allow <shema> za svaku"
        )

    if not removable:
        log.info("Nema bezbednih shema za brisanje. Nista nije obrisano.")
        return 1 if refused else 0

    log.info("Bezbedno za brisanje: %s", ", ".join(removable))

    if args.execute:
        log.warning("Brisem %d shema...", len(removable))
        await drop_schemas(args.db_url, removable)
        log.info("Obrisano.")
    else:
        log.info("Dry-run: nista nije obrisano. Pokreni sa --execute da obrises.")
    return 1 if refused else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
