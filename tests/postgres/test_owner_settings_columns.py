"""Owner settings kolone (F2.1): model + _setup_db ALTER + BotConfig field.

Brief Task 7: Owner +6 kolona (booking_type, buffer_minutes, booking_horizon_days,
cancel_deadline_min, base_currency, display_currency; defaulti = BotConfig/toml).
Nalaz pri pre-flight: `cancel_deadline_min` NEMA u BotConfig → toml vrednost (120)
se tiho gubila (getattr(...,0) → otkazivanje uvek dozvoljeno) — Ruling u ledgeru:
Field se deklariše u BotConfig (Task 7 scope), inače Task 8 assembly nema mapping.
"""

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.postgres

SCHEMA = "owner_settings_test"

OLD_OWNERS_DDL = f"""
    CREATE TABLE {SCHEMA}.owners (
        id SERIAL PRIMARY KEY,
        telegram_id BIGINT NOT NULL UNIQUE,
        name VARCHAR(255) NOT NULL,
        phone VARCHAR(50) DEFAULT '',
        email VARCHAR(255) DEFAULT '',
        business_name VARCHAR(255) DEFAULT '',
        timezone VARCHAR(50) DEFAULT 'Europe/Belgrade',
        language VARCHAR(10) DEFAULT 'sr',
        is_active BOOLEAN DEFAULT TRUE,
        accepts_online_payment BOOLEAN DEFAULT FALSE,
        is_worker BOOLEAN DEFAULT FALSE,
        onboarding_complete BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
"""

NEW_COLUMNS = (
    "booking_type",
    "buffer_minutes",
    "booking_horizon_days",
    "cancel_deadline_min",
    "base_currency",
    "display_currency",
)


async def _columns(engine, table):
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    f"WHERE table_schema='{SCHEMA}' AND table_name=:t"
                ),
                {"t": table},
            )
        ).scalars().all()
    return rows


@pytest_asyncio.fixture
async def owner_schema(pg_url):
    """Šema sa STARIM Owner oblikom + seed red (za ALTER-defaults proveru)."""
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
            # child FK stub (isti razlog kao u drift testu)
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS father"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS father.f_golden_set_metadata"
                    " (id SERIAL PRIMARY KEY)"
                )
            )
            await conn.execute(text(OLD_OWNERS_DDL))
            await conn.execute(
                text(
                    f"INSERT INTO {SCHEMA}.owners (telegram_id, name)"
                    " VALUES (424242, 'Stari Owner')"
                )
            )
    finally:
        await engine.dispose()
    yield pg_url
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(
                text("DROP TABLE IF EXISTS father.f_golden_set_metadata")
            )
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def fresh_schema(pg_url):
    """Sveža šema BEZ owners tabele — create_all put (nove instalacije)."""
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS father"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS father.f_golden_set_metadata"
                    " (id SERIAL PRIMARY KEY)"
                )
            )
    finally:
        await engine.dispose()
    yield pg_url
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(
                text("DROP TABLE IF EXISTS father.f_golden_set_metadata")
            )
    finally:
        await engine.dispose()


def _cfg_from(pg_url):
    from urllib.parse import urlparse

    from src.config import BotConfig, Config, DatabaseConfig

    u = urlparse(pg_url)
    return Config(
        bot=BotConfig(),
        database=DatabaseConfig(
            host=u.hostname or "127.0.0.1",
            port=u.port or 5432,
            user=u.username or "bot",
            password=u.password or "",
            database=(u.path or "/moj_bot_sistem_test").lstrip("/"),
            db_schema=SCHEMA,
        ),
    )


async def test_setup_db_adds_owner_settings_columns_with_defaults(owner_schema):
    """STARA šema → _setup_db ALTER dodaje 6 kolona; POSTOJEĆI red dobija defaulte."""
    from src.bot.child.startup import _setup_db

    await _setup_db(_cfg_from(owner_schema))

    engine = create_async_engine(owner_schema)
    try:
        cols = await _columns(engine, "owners")
        for col in NEW_COLUMNS:
            assert col in cols, f"_setup_db nije dodao kolonu {col}"
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT booking_type, buffer_minutes, booking_horizon_days,"
                        " cancel_deadline_min, base_currency, display_currency"
                        f" FROM {SCHEMA}.owners WHERE telegram_id = 424242"
                    )
                )
            ).one()
    finally:
        await engine.dispose()

    assert row == ("fixed", 0, 30, 120, "RSD", "RSD"), (
        f"postojeći red nema defaulte iz ALTER-a: {row}"
    )


async def test_create_all_fresh_schema_includes_owner_settings_columns(fresh_schema):
    """SVEŽA šema → create_all_kreira owners SA 6 kolona (nove instalacije)."""
    from src.bot.child.startup import _setup_db

    await _setup_db(_cfg_from(fresh_schema))

    engine = create_async_engine(fresh_schema)
    try:
        cols = await _columns(engine, "owners")
    finally:
        await engine.dispose()

    for col in NEW_COLUMNS:
        assert col in cols, f"create_all nije uključio kolonu {col}"


def test_botconfig_declares_cancel_deadline_min():
    """Ruling: BotConfig deklariše cancel_deadline_min (toml value se ranije gubila)."""
    from src.config import BotConfig

    assert "cancel_deadline_min" in BotConfig.model_fields
    assert BotConfig().cancel_deadline_min == 120
    # toml dict put: vrednost se ZADRŽAVA (ranije: pydantic extra=ignore → gubitak)
    assert BotConfig(cancel_deadline_min=120).cancel_deadline_min == 120
