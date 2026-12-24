"""_on_startup puni DB keš (F2.4, brief Task 10 test (b)).

Pravi _setup_db + pravi refresh_bot_config_cache (assemble) nad test bazom:
seed registry (loud-bot) + child šema loud_bot sa Owner redom → posle
_on_startup: get_bot_config_cache("loud-bot") nije None + _owner_id/_owner_db_id
iz DB. Teški spoljašnji efekti (father registracija, health server, loop-ovi)
su mock-ovani — testira se DB put, ne mreža.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlparse

import pytest
import pytest_asyncio
import toml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.child import Location, Owner, Schedule, Service

pytestmark = pytest.mark.postgres

BOT_ID = "loud-bot"
SCHEMA = "loud_bot"
OWNER_TG = 555001

CHILD_TABLES = [
    Owner.__table__,
    Service.__table__,
    Schedule.__table__,
    Location.__table__,
]


@pytest_asyncio.fixture(params=[True, False], ids=["with_toml", "no_toml"])
async def loud_bot_env(request, pg_url, father_session, tmp_path, monkeypatch):
    """Seed okruženja; params=[True, False] → test se TWOJ PUT: sa bot toml-om
    i BEZ njega (spec §7 F2 "start bez toml-a"; production shape: infra
    config.toml uvek postoji u CWD-u, bot toml opcion)."""
    write_bot_toml = request.param
    engine = create_async_engine(pg_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
            # FK stub za f_optimizer_change_proposals (_setup_db create_all)
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS father"))
            await conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS father.f_golden_set_metadata"
                    " (id SERIAL PRIMARY KEY)"
                )
            )
            await conn.execute(text(f"SET search_path TO {SCHEMA}"))
            await conn.run_sync(
                Base.metadata.create_all, tables=CHILD_TABLES, checkfirst=True
            )
        sm = async_sessionmaker(engine, expire_on_commit=False)
        async with sm() as s:
            await s.execute(text(f"SET search_path TO {SCHEMA}"))
            s.add(Owner(telegram_id=OWNER_TG, name="Loud Owner"))
            await s.commit()

        from src.models.father import BotRegistry

        async with father_session() as s:
            s.add(
                BotRegistry(
                    bot_id=BOT_ID,
                    token_encrypted="enc-loud",
                    owner_telegram_id=OWNER_TG,
                    template="frizer",
                )
            )
            await s.commit()

        u = urlparse(pg_url)
        cfg_dir = tmp_path / "config"
        cfg_dir.mkdir()
        db_section = {
            "host": u.hostname or "127.0.0.1",
            "port": u.port or 5432,
            "user": u.username or "bot",
            "password": u.password or "",
            "database": (u.path or "/moj_bot_sistem_test").lstrip("/"),
        }
        # infra config.toml — production shape (repo root ga uvek ima)
        with open(cfg_dir / "config.toml", "w") as f:
            toml.dump({"database": {**db_section, "db_schema": "public"}}, f)
        if write_bot_toml:
            with open(cfg_dir / f"{BOT_ID}.toml", "w") as f:
                toml.dump(
                    {
                        "bot": {"owner_id": OWNER_TG, "template": "frizer"},
                        "database": {**db_section, "db_schema": SCHEMA},
                    },
                    f,
                )
        monkeypatch.chdir(tmp_path)
        yield
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await conn.execute(
                text("DROP TABLE IF EXISTS father.f_golden_set_metadata")
            )
        await engine.dispose()
        import src.config as config_mod

        config_mod._BOT_CONFIG_CACHE.clear()


async def test_on_startup_fills_config_cache(loud_bot_env):
    # Ruling: startup_mod._on_startup (ne from-import) — ista modul GENERACIja
    # kao patch-ovi resolved u with-bloku (conftest clear_module_cache trap).
    import src.bot.child.startup as startup_mod
    from src.config import get_bot_config_cache

    app = SimpleNamespace(bot_data={"_bot_id": BOT_ID})

    with (
        patch(
            "src.services.registry_client.register_with_father",
            AsyncMock(return_value=True),
        ),
        patch(
            "src.bot.child.health.start_health_server",
            AsyncMock(return_value=MagicMock()),
        ),
        patch("src.services.reminders.reminder_loop", AsyncMock()),
        patch("src.services.client_history.no_show_loop", AsyncMock()),
        patch("src.services.reporter.daily_report_loop", AsyncMock()),
        patch.object(startup_mod, "questions_loop", AsyncMock()),
        patch("src.services.registry_client.event_flush_loop", AsyncMock()),
        patch("src.services.registry_client.init_event_queue"),
        patch(
            "src.services.owner_settings.get_owner_is_worker",
            AsyncMock(return_value=False),
        ),
    ):
        await startup_mod._on_startup(app)

    cached = get_bot_config_cache(BOT_ID)
    assert cached is not None, "_on_startup nije punio DB keš (F2.4)"
    assert cached.bot.owner_id == OWNER_TG
    assert cached.bot.template == "frizer"
    assert app.bot_data["_owner_id"] == OWNER_TG
    assert app.bot_data["_owner_db_id"] is not None
