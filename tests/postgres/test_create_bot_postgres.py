"""Postgres regresija za DGR-43: bot_publisher upisuje prave booleane.

Rationala: jedini postojeci testni backend je SQLite, koji za INTEGER 1/0 u
boolean kolonu tiho prodje. Postgres odbija (`psycopg` ne konvertuje int u
bool), pa je DGR-43 ostao nevidljiv do zive produkcije. Ovaj test poziva
`create_bot` protiv pravog Postgresa i pada ako se booleani vrate na 1/0.

Skipsa se ako TEST_DATABASE_URL nije podesen.
"""

import os
import uuid
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.models.father.bot_models import BotRegistry

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(
        not os.environ.get("TEST_DATABASE_URL"),
        reason="TEST_DATABASE_URL nije podesen (pravi Postgres za testove)",
    ),
]

BOT_ID = "test-dgr43"
FATHER_ID = "father-test"

DDL = """
CREATE TABLE IF NOT EXISTS bot_registry (
  bot_id VARCHAR(64) PRIMARY KEY,
  token_encrypted TEXT NOT NULL,
  owner_telegram_id BIGINT NOT NULL,
  template VARCHAR(64) NOT NULL,
  status VARCHAR(32) NOT NULL,
  is_active BOOLEAN NOT NULL,
  cross_learning_enabled BOOLEAN NOT NULL,
  privacy_kb_propagation BOOLEAN NOT NULL,
  privacy_schedule_mining BOOLEAN NOT NULL,
  privacy_missing_service BOOLEAN NOT NULL,
  cross_template_enabled BOOLEAN NOT NULL,
  father_id VARCHAR(64)
)
"""


def _db_cfg() -> DatabaseConfig:
    """TEST_DATABASE_URL -> DatabaseConfig (bot_publisher sam pravi sessionmaker)."""
    u = urlparse(os.environ["TEST_DATABASE_URL"])
    return DatabaseConfig(
        host=u.hostname or "127.0.0.1",
        port=u.port or 5432,
        user=u.username or "bot",
        password=u.password or "",
        database=(u.path or "/moj_bot_sistem").lstrip("/"),
    )


@pytest.fixture
async def pg_father(tmp_path, monkeypatch):
    """Pravi Postgres, father shema, cist red i cist config dir; cisti za sobom."""
    engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
    async with engine.begin() as conn:
        await conn.execute(text('CREATE SCHEMA IF NOT EXISTS "father"'))
        await conn.execute(text('SET search_path TO "father"'))
        await conn.execute(text(DDL))
        await conn.execute(text("DELETE FROM bot_registry WHERE bot_id = :b"), {"b": BOT_ID})

    monkeypatch.setenv("BOT_MASTER_KEY", os.urandom(32).hex())
    yield engine, tmp_path

    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM bot_registry WHERE bot_id = :b"), {"b": BOT_ID})
    await engine.dispose()


async def test_create_bot_upisuje_prave_booleane(pg_father):
    """DGR-43: 1/0 umesto True/False pada na Postgresu (500 pre INSERT-a)."""
    from src.services.bot_publisher import create_bot

    engine, config_dir = pg_father
    father = (FATHER_ID, "http://127.0.0.1:8099", "father")

    with patch(
        "src.godfather.orchestrator.pick_father", new=AsyncMock(return_value=father)
    ):
        result = await create_bot(
            bot_id=BOT_ID,
            token=f"{uuid.uuid4().hex}:TESTTOKEN",
            owner_id=555000111,
            template="frizer",
            hosting="client",
            db_cfg=_db_cfg(),
            config_dir=config_dir,
        )

    assert result["success"] is True, f"create_bot pao: {result}"

    sm = async_sessionmaker(engine, expire_on_commit=False)
    async with sm() as session:
        row = (
            await session.execute(select(BotRegistry).where(BotRegistry.bot_id == BOT_ID))
        ).scalar_one()

    for name in (
        "is_active",
        "cross_learning_enabled",
        "privacy_kb_propagation",
        "privacy_schedule_mining",
        "privacy_missing_service",
    ):
        assert getattr(row, name) is True, f"{name} nije True (dobio {getattr(row, name)!r})"
    assert row.cross_template_enabled is False, "cross_template_enabled nije False"
    assert row.father_id == FATHER_ID
    assert row.status == "active"
