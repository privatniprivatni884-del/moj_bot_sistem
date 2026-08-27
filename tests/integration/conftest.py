from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from telegram import Bot

import src.bot.child as child_pkg
import src.config as config_mod
import src.handlers.booking as booking_pkg
from src import database as db_mod
from src.config import (
    BotConfig,
    Config,
    DatabaseConfig,
    GodfatherConfig,
    ScheduleItem,
    ServiceItem,
)
from src.models.base import Base
from src.security import encrypt_token

MASTER_KEY_HEX = "ab" * 32


@pytest.fixture(autouse=True)
def master_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", MASTER_KEY_HEX)


class SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


def make_child_cfg(db_path: Path, owner_id: int = 555000111) -> Config:
    db_cfg = SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema="testbot",
        url_override=f"sqlite+aiosqlite:///{db_path}",
    )
    return Config(
        bot=BotConfig(
            token_encrypted=encrypt_token("123456:TEST-TOKEN"),
            owner_id=owner_id,
            template="frizer",
            location="Centar",
            booking_horizon_days=30,
            services=[ServiceItem(name="Šišanje", duration_minutes=30, price=1500)],
            schedule=[
                ScheduleItem(day_of_week=d, start_time="09:00", end_time="17:00") for d in range(7)
            ],
        ),
        database=db_cfg,
        godfather=GodfatherConfig(api_key=MASTER_KEY_HEX),
    )


@pytest_asyncio.fixture
async def app_db(tmp_path: Path):
    db_path = tmp_path / "integration.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{db_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{db_path}' AS godfather")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(engine, expire_on_commit=False)

    def register(cfg: DatabaseConfig) -> None:
        key = db_mod._engine_key(cfg)
        db_mod._engines[key] = engine
        db_mod._sessionmakers[key] = sm

    yield SimpleNamespace(engine=engine, sm=sm, path=db_path, register=register)

    await engine.dispose()
    db_mod._engines.clear()
    db_mod._sessionmakers.clear()


@pytest.fixture
def patch_config(monkeypatch, app_db):
    def _patch(cfg: Config) -> Config:
        app_db.register(cfg.database)

        def fake_load(bot_id: str) -> Config:
            return cfg

        monkeypatch.setattr(config_mod, "load_config", fake_load)
        monkeypatch.setattr(child_pkg, "load_config", fake_load)
        monkeypatch.setattr(booking_pkg, "load_config", fake_load)
        return cfg

    return _patch


@pytest_asyncio.fixture
async def child_app(patch_config, app_db):
    from unittest.mock import AsyncMock

    from src.bot.child.main import build_app

    cfg = patch_config(make_child_cfg(app_db.path))
    app = build_app("testbot")
    # Offline initialize(): Bot.initialize() zove get_me() na mreži i test token bi
    # bio odbačen (InvalidToken); updater drži svoju referencu na bot pa zamena
    # app.bot-a nije dovoljna — patchujemo Bot.get_me samo tokom initialize().
    from telegram import User

    _orig_get_me = Bot.get_me
    Bot.get_me = AsyncMock(
        return_value=User(
            id=999000222, first_name="TestBot", username="test_child_bot", is_bot=True
        )
    )
    try:
        await app.initialize()
    finally:
        Bot.get_me = _orig_get_me

    app.bot = AsyncMock(spec=Bot)
    app.bot.id = 999000222
    app.bot.username = "test_child_bot"
    # Startup kontrakt (src/bot/child/startup.py:55) bez post_init-a:
    app.bot_data["_sessionmaker"] = app_db.sm
    app.bot_data["_owner_id"] = cfg.bot.owner_id
    
    ns = SimpleNamespace(app=app, cfg=cfg, bot=app.bot)
    try:
        yield ns
    finally:
        # Disable persistence to avoid update_persistence issues during teardown
        # (bot_data contains non-pickleable objects like sessionmaker)
        app.persistence = None
        await app.shutdown()


@pytest_asyncio.fixture
async def seed_child(child_app, app_db):
    from src.models.child import Employee, EmployeeService, Owner, Service

    ns = child_app
    async with app_db.sm() as session:
        owner = Owner(telegram_id=ns.cfg.bot.owner_id, name="Vlasnik")
        session.add(owner)
        await session.flush()
        svc = Service(
            owner_id=owner.id,
            name="Šišanje",
            duration_minutes=30,
            price=1500,
            is_active=True,
        )
        session.add(svc)
        await session.flush()
        emp = Employee(owner_id=owner.id, name="Mika", telegram_id=888777, is_active=True)
        session.add(emp)
        await session.flush()
        session.add(EmployeeService(employee_id=emp.id, service_id=svc.id))
        await session.commit()
        ids = {"owner": owner.id, "service": svc.id, "employee": emp.id}
    # queries (_get_overrides) i notifikacije čitaju _owner_db_id iz bot_data:
    ns.app.bot_data["_owner_db_id"] = ids["owner"]
    ns.ids = ids
    return ns
