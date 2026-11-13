from __future__ import annotations

import importlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import toml
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import src.services.bot_publisher as bot_publisher
from src.config import DatabaseConfig
from src.models.base import Base
from src.security import decrypt_token
from src.services.bot_publisher import create_bot, create_config, get_profile, publish_profile

_DUMMY_CFG = MagicMock()


def _set_key() -> None:
    os.environ["BOT_MASTER_KEY"] = "aa" * 32


def _child_tables():
    names = {
        "owners",
        "services",
        "schedules",
        "locations",
        "employees",
        "employee_schedules",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest_asyncio.fixture
async def child_cm():
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    sm = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def _cm(db_cfg, bot_id):
        async with sm() as session:
            yield session

    yield _cm
    await engine.dispose()


class TestCreateConfig:
    def test_writes_encrypted_token(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        path = create_config(
            bot_id="publisher-1",
            token="secret123",
            owner_id=42,
            template="frizer",
            config_dir=config_dir,
        )
        assert path.exists()
        raw = toml.load(path)
        stored = raw["bot"]["token_encrypted"]
        assert stored != "secret123"
        assert decrypt_token(stored) == "secret123"

    def test_stores_template_and_owner(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="publisher-2",
            token="tok",
            owner_id=7,
            template="frizer",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "publisher-2.toml")
        assert raw["bot"]["template"] == "frizer"
        assert raw["bot"]["owner_id"] == 7


class TestCreateBot:
    def _father_session(self, existing=None):
        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = existing
        session.execute.return_value = result
        session.add = MagicMock()
        session.commit = AsyncMock()
        ctx = MagicMock()
        ctx.__aenter__.return_value = session
        ctx.__aexit__ = AsyncMock(return_value=None)
        sm = MagicMock()
        sm.return_value = ctx
        return session, sm

    async def test_returns_409_when_registry_has_bot_id(self, tmp_path: Path):
        _set_key()
        session, sm = self._father_session(existing=MagicMock())
        with patch.object(bot_publisher, "get_sessionmaker", return_value=sm):
            result = await create_bot(
                "dup-bot",
                "tok",
                1,
                "frizer",
                "client",
                db_cfg=_DUMMY_CFG,
                config_dir=tmp_path / "config",
            )
        assert result["success"] is False
        assert result["code"] == 409
        session.add.assert_not_called()

    async def test_returns_409_when_config_file_exists(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        config_dir.mkdir(parents=True)
        (config_dir / "existing.toml").write_text("x = 1")
        with patch.object(bot_publisher, "get_sessionmaker") as mock_sm:
            result = await create_bot(
                "existing",
                "tok",
                1,
                "frizer",
                "client",
                db_cfg=_DUMMY_CFG,
                config_dir=config_dir,
            )
        assert result["success"] is False
        assert result["code"] == 409
        mock_sm.assert_not_called()

    async def test_rejects_invalid_bot_id_without_writing_config(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        config_dir.mkdir(parents=True)
        with patch.object(bot_publisher, "get_sessionmaker") as mock_sm:
            result = await create_bot(
                "../../etc/passwd",
                "tok",
                1,
                "frizer",
                "client",
                db_cfg=_DUMMY_CFG,
                config_dir=config_dir,
            )
        assert result["success"] is False
        assert result["error"] == "neispravan bot_id"
        assert result["code"] == 400
        mock_sm.assert_not_called()
        assert not (config_dir / "../../etc/passwd.toml").exists()
        assert not list(config_dir.glob("*.toml"))

    async def test_creates_config_and_registers(self, tmp_path: Path, monkeypatch):
        _set_key()
        session, sm = self._father_session(existing=None)
        config_dir = tmp_path / "config"
        # F6-8: create_bot bira fathera preko orkestratora pre upisa.
        # `tests/conftest.py` briše `src.*` iz sys.modules između testova, pa
        # string patch putanja pogodi stari modul dok SUT uvozi svež; zato
        # uvozimo runtime modul i menjamo atribute na njemu.
        orch_runtime = importlib.import_module("src.godfather.orchestrator")
        monkeypatch.setattr(
            orch_runtime,
            "pick_father",
            AsyncMock(return_value=("father1", "http://127.0.0.1:8001", "father")),
        )
        monkeypatch.setattr(orch_runtime, "spawn_father", AsyncMock())
        with patch.object(bot_publisher, "get_sessionmaker", return_value=sm):
            result = await create_bot(
                "new-bot",
                "tok123",
                9,
                "frizer",
                "hosted",
                db_cfg=_DUMMY_CFG,
                config_dir=config_dir,
            )
        assert result["success"] is True
        assert result["bot_id"] == "new-bot"
        assert result["hosting"] == "hosted"
        assert (config_dir / "new-bot.toml").exists()
        call = session.execute.await_args_list[-1]
        sql, params = str(call.args[0]), call.args[1]
        assert 'INSERT INTO "father".bot_registry' in sql
        assert params["b"] == "new-bot"
        assert params["o"] == 9
        assert params["tp"] == "frizer"
        assert params["t"] != "tok123"
        session.commit.assert_awaited_once()

    async def test_returns_503_when_spawn_father_fails(self, tmp_path: Path, monkeypatch):
        _set_key()
        session, sm = self._father_session(existing=None)
        orch_runtime = importlib.import_module("src.godfather.orchestrator")
        monkeypatch.setattr(orch_runtime, "pick_father", AsyncMock(return_value=None))
        monkeypatch.setattr(
            orch_runtime,
            "spawn_father",
            AsyncMock(
                side_effect=orch_runtime.OrchestratorError(
                    "father nije mogao da se pokrene"
                )
            ),
        )
        config_dir = tmp_path / "config"
        with patch.object(bot_publisher, "get_sessionmaker", return_value=sm):
            result = await create_bot(
                "spawn-fail",
                "tok123",
                9,
                "frizer",
                "hosted",
                db_cfg=_DUMMY_CFG,
                config_dir=config_dir,
            )
        assert result["success"] is False
        assert result["error"] == "father nije mogao da se pokrene"
        assert result["code"] == 503
        session.commit.assert_not_awaited()
        assert not list(config_dir.glob("*.toml"))


class TestPublishProfile:
    async def test_upserts_owner_and_services(self, child_cm):
        with (
            patch.object(bot_publisher, "child_session", new=child_cm),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
        ):
            result = await publish_profile(
                "bot-1",
                123,
                "frizer",
                db_cfg=_DUMMY_CFG,
            )
        assert result["owner"] == 123
        assert result["services_created"] == 3

    async def test_upserts_employees(self, child_cm):
        with (
            patch.object(bot_publisher, "child_session", new=child_cm),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
        ):
            result = await publish_profile(
                "bot-2",
                456,
                "frizer",
                employees=[{"name": "Marko"}, {"name": "Ana"}],
                db_cfg=_DUMMY_CFG,
            )
        assert result["employees"] == ["Marko", "Ana"]

    async def test_second_call_is_idempotent(self, child_cm):
        with (
            patch.object(bot_publisher, "child_session", new=child_cm),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
        ):
            first = await publish_profile("bot-3", 789, "frizer", db_cfg=_DUMMY_CFG)
            second = await publish_profile("bot-3", 789, "frizer", db_cfg=_DUMMY_CFG)
        assert first["services_created"] == 3
        assert second["services_created"] == 0

    async def test_rejects_invalid_bot_id(self):
        result = await publish_profile("../../etc", 1, "frizer", db_cfg=_DUMMY_CFG)
        assert result["success"] is False
        assert result["error"] == "neispravan bot_id"
        assert result["code"] == 400


class TestGetProfile:
    async def test_returns_profile(self, child_cm):
        with (
            patch.object(bot_publisher, "child_session", new=child_cm),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
        ):
            await publish_profile(
                "bot-4",
                111,
                "frizer",
                employees=[{"name": "Marko"}],
                db_cfg=_DUMMY_CFG,
            )
            profile = await get_profile("bot-4", db_cfg=_DUMMY_CFG)
        assert profile["owner"]["telegram_id"] == 111
        assert len(profile["services"]) == 3
        assert profile["employees"] == ["Marko"]

    async def test_rejects_invalid_bot_id(self):
        with pytest.raises(RuntimeError, match="neispravan bot_id"):
            await get_profile("../../etc", db_cfg=_DUMMY_CFG)


class TestRegistrySchemaScoping:
    async def test_registry_read_uses_father_schema_regardless_of_caller(
        self, tmp_path: Path
    ):
        _set_key()
        seen: list[str] = []

        def _capture(cfg):
            seen.append(cfg.db_schema)
            ctx = MagicMock()
            session = AsyncMock()
            result = MagicMock()
            result.scalar_one_or_none.return_value = MagicMock()
            session.execute.return_value = result
            session.commit = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=session)
            ctx.__aexit__ = AsyncMock(return_value=None)
            return MagicMock(return_value=ctx)

        caller_cfg = DatabaseConfig(db_schema="godfather")

        with patch.object(bot_publisher, "get_sessionmaker", side_effect=_capture):
            await create_bot(
                "dup-schema",
                "tok",
                1,
                "frizer",
                "client",
                db_cfg=caller_cfg,
                config_dir=tmp_path / "config",
            )

        assert seen, "get_sessionmaker nije pozvan"
        assert seen == ["father"], f"registry upit koristi {seen}, ocekivano ['father']"
        assert caller_cfg.db_schema == "godfather", (
            "create_bot je mutirao db_cfg pozivaoca; "
            "pick_father/spawn_father moraju dobiti originalni cfg"
        )
