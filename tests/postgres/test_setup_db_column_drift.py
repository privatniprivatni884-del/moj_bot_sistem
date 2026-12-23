"""_setup_db dodaje kolone koje model ima a postojaloj šemi nedostaje (drift fix).

Root cause 23.12 (incident): `frizer_e276ed25.knowledge_base` (avgust) nema
`quality_gate_result/score` + `calibrated_confidence` — alembic migracija
20260922_120000 dirala je samo aktivnu šemu (`schema=None`), a `_setup_db`
ALTER lista (kućni mehanizam za child šeme) nije imala te kolone → father
`/api/fallback` 500 (UndefinedColumn).
"""

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.postgres

OLD_KB_COLUMNS = """
    id SERIAL PRIMARY KEY,
    owner_id INTEGER,
    question TEXT DEFAULT '',
    answer TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
"""


@pytest_asyncio.fixture
async def drift_schema(pg_url):
    # Sve radi na test bazi (pg_url), NE na /postgres — _setup_db vezuje
    # engine na database iz pg_url.
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS drift_test CASCADE"))
            await conn.execute(text("CREATE SCHEMA drift_test"))
            # child tabele imaju FK reference na "father" šemu (u produkciji
            # postoji; u test bazi mora postojati stub za create_all:
            # f_optimizer_change_proposals.golden_set_version_id →
            # father.f_golden_set_metadata.id)
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS father"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS father.f_golden_set_metadata"
                    " (id SERIAL PRIMARY KEY)"
                )
            )
            await conn.execute(
                text(f"CREATE TABLE drift_test.knowledge_base ({OLD_KB_COLUMNS})")
            )
    finally:
        await engine.dispose()
    yield pg_url
    engine = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS drift_test CASCADE"))
            # stub tabelu poništavamo; "father" šemu NE brisemo — mogu na njoj
            # zavisiti drugi testovi
            await conn.execute(
                text("DROP TABLE IF EXISTS father.f_golden_set_metadata")
            )
    finally:
        await engine.dispose()


async def test_setup_db_adds_kb_quality_columns(drift_schema):
    from urllib.parse import urlparse

    from src.bot.child.startup import _setup_db
    from src.config import BotConfig, Config, DatabaseConfig

    u = urlparse(drift_schema)
    cfg = Config(
        bot=BotConfig(),
        database=DatabaseConfig(
            host=u.hostname or "127.0.0.1",
            port=u.port or 5432,
            user=u.username or "bot",
            password=u.password or "",
            database=(u.path or "/moj_bot_sistem_test").lstrip("/"),
            db_schema="drift_test",
        ),
    )

    await _setup_db(cfg)

    engine = create_async_engine(drift_schema)
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema='drift_test' AND table_name='knowledge_base'"
                    )
                )
            ).scalars().all()
    finally:
        await engine.dispose()

    for col in ("quality_gate_result", "quality_gate_score", "calibrated_confidence"):
        assert col in rows, f"_setup_db nije dodao kolonu {col} (drift fix paleo)"
