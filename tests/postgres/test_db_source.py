"""assemble_bot_config (F2.2): DB→Config assembly iz child šeme + father registry.

Brief Task 8: `assemble_bot_config(bot_id, db_cfg) -> Config | None`; konzumira
`child_session(db_cfg, bot_id)` + `BotRegistry` (father) + Owner/Service/Schedule/
Location (child). Review focus #5: izolacija šema (drugog biza ne vidi).
"""

from contextlib import asynccontextmanager
from datetime import time as dtime
from urllib.parse import urlparse

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.child import Location, Owner, Schedule, Service

pytestmark = pytest.mark.postgres

BOT_A, SCHEMA_A = "db-src-a", "db_src_a"
BOT_B, SCHEMA_B = "db-src-b", "db_src_b"
# registry BEZ owner reda → None (šema C postoji i provisioned je, ali PRAZNA:
# brief slučaj "owner red ne postoji"; missing-šema je drugi, glasan edge)
BOT_C, SCHEMA_C = "db-src-c", "db_src_c"

CHILD_TABLES = [
    Owner.__table__,
    Service.__table__,
    Schedule.__table__,
    Location.__table__,
]


def _db_cfg(pg_url):
    from src.config import DatabaseConfig

    u = urlparse(pg_url)
    return DatabaseConfig(
        host=u.hostname or "127.0.0.1",
        port=u.port or 5432,
        user=u.username or "bot",
        password=u.password or "",
        database=(u.path or "/moj_bot_sistem_test").lstrip("/"),
        db_schema="father",
    )


@asynccontextmanager
async def _bot_session(engine, schema):
    """Session sa search_path na bot-šemi (child tabele su schema-less)."""
    sm = async_sessionmaker(engine, expire_on_commit=False)
    async with sm() as session:
        await session.execute(text(f"SET search_path TO {schema}"))
        yield session


async def _seed_bot_a(engine):
    # Ruling (ledger): bulk add_all([owner, children]) u OVOJ metadata grafi
    # flush-uje children PRE ownera (anomalija SA sort-a; minimalni repro radi,
    # produkcija je ne dira jer sync_config_to_db flush-uje roditelja prvo).
    # Seed koristi PRODUCTION pattern: flush ownera → children sa owner.id.
    async with _bot_session(engine, SCHEMA_A) as session:
        owner = Owner(
            telegram_id=1001,
            name="Owner A",
            timezone="Europe/Belgrade",
            language="sr",
            booking_type="fixed",
            buffer_minutes=5,
            booking_horizon_days=45,
            cancel_deadline_min=90,
            base_currency="EUR",
            display_currency="EUR",
        )
        session.add(owner)
        await session.flush()
        session.add_all(
            [
                Service(
                    owner_id=owner.id, name="Usluga A1", description="d1",
                    duration_minutes=30, price=10.0,
                ),
                Service(
                    owner_id=owner.id, name="Usluga A2", description="",
                    duration_minutes=45, price=20.0,
                ),
                Schedule(owner_id=owner.id, day_of_week=1,
                         start_time=dtime(9, 0), end_time=dtime(17, 0)),
                Schedule(owner_id=owner.id, day_of_week=2,
                         start_time=dtime(10, 0), end_time=dtime(18, 0)),
                Location(owner_id=owner.id, name="Salon A", address="Ulica 1"),
            ]
        )
        await session.commit()


async def _seed_bot_b(engine):
    async with _bot_session(engine, SCHEMA_B) as session:
        owner = Owner(telegram_id=2002, name="Owner B")
        session.add(owner)
        await session.flush()
        session.add_all(
            [
                Service(owner_id=owner.id, name="Usluga B1",
                        duration_minutes=60, price=30.0),
                Schedule(owner_id=owner.id, day_of_week=3,
                         start_time=dtime(8, 0), end_time=dtime(16, 0)),
                Location(owner_id=owner.id, name="Salon B", address="Druga 2"),
            ]
        )
        await session.commit()


@pytest_asyncio.fixture
async def seeded(pg_url, father_session):
    """Šeme A/B + child tabele + seed redova + registry (A, B, C-registr-only)."""
    engine = create_async_engine(pg_url)
    try:
        async with engine.begin() as conn:
            for schema in (SCHEMA_A, SCHEMA_B, SCHEMA_C):
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
                await conn.execute(text(f"CREATE SCHEMA {schema}"))
                await conn.execute(text(f"SET search_path TO {schema}"))
                await conn.run_sync(
                    Base.metadata.create_all, tables=CHILD_TABLES, checkfirst=True
                )
        await _seed_bot_a(engine)
        await _seed_bot_b(engine)

        from src.models.father import BotRegistry

        async with father_session() as session:
            session.add_all(
                [
                    BotRegistry(bot_id=BOT_A, token_encrypted="enc-a",
                                owner_telegram_id=1001, template="frizer"),
                    BotRegistry(bot_id=BOT_B, token_encrypted="enc-b",
                                owner_telegram_id=2002, template="kozmeticki"),
                    BotRegistry(bot_id=BOT_C, token_encrypted="enc-c",
                                owner_telegram_id=3003, template="frizer"),
                ]
            )
            await session.commit()
        yield engine
    finally:
        async with engine.begin() as conn:
            for schema in (SCHEMA_A, SCHEMA_B, SCHEMA_C):
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


async def test_assemble_bot_config_exact_fields(seeded):
    from src.config.db_source import assemble_bot_config

    cfg = await assemble_bot_config(BOT_A, _db_cfg(url_of(seeded)))

    assert cfg is not None
    bot = cfg.bot
    assert bot.token_encrypted == "enc-a"
    assert bot.template == "frizer"
    assert bot.owner_id == 1001
    assert bot.owner_telegram_id == 1001
    assert bot.timezone == "Europe/Belgrade"
    assert bot.language == "sr"
    # F2.1 Owner kolone → BotConfig polja
    assert bot.booking_type == "fixed"
    assert bot.buffer_minutes == 5
    assert bot.booking_horizon_days == 45
    assert bot.cancel_deadline_min == 90
    assert bot.base_currency == "EUR"
    assert bot.display_currency == "EUR"
    # servisi (uredjeni po imenu)
    assert [(s.name, s.duration_minutes, s.price, s.description)
            for s in bot.services] == [
        ("Usluga A1", 30, 10.0, "d1"),
        ("Usluga A2", 45, 20.0, ""),
    ]
    # raspored (HH:MM stringovi)
    assert [(x.day_of_week, x.start_time, x.end_time) for x in bot.schedule] == [
        (1, "09:00", "17:00"),
        (2, "10:00", "18:00"),
    ]
    # lokacije
    assert bot.locations == {"Salon A": {"address": "Ulica 1"}}
    assert bot.location == "Ulica 1"
    # database propusnik
    assert cfg.database.password


def url_of(engine) -> str:
    return engine.url.render_as_string(hide_password=False)


async def test_assemble_isolates_other_bot_rows(seeded):
    """Review focus #5: bot A ne vidi redove bot-a B (izolacija šema)."""
    from src.config.db_source import assemble_bot_config

    cfg = await assemble_bot_config(BOT_A, _db_cfg(url_of(seeded)))

    assert cfg is not None
    names = {s.name for s in cfg.bot.services}
    assert names == {"Usluga A1", "Usluga A2"}
    assert len(cfg.bot.schedule) == 2
    assert set(cfg.bot.locations) == {"Salon A"}
    assert cfg.bot.token_encrypted != "enc-b"
    assert cfg.bot.owner_id != 2002


async def test_assemble_no_owner_row_returns_none(seeded):
    """Registry red postoji, Owner ne → None (glasno, ne prazan Config)."""
    from src.config.db_source import assemble_bot_config

    assert await assemble_bot_config(BOT_C, _db_cfg(url_of(seeded))) is None


async def test_assemble_no_registry_returns_none(seeded):
    """Nepoznat bot_id (nema registry reda) → None."""
    from src.config.db_source import assemble_bot_config

    assert await assemble_bot_config("db-src-zzz", _db_cfg(url_of(seeded))) is None
