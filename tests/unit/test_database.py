from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.database import close_all, get_engine, get_session, get_sessionmaker, init_schema


@pytest.fixture(autouse=True)
def _clear_caches():
    from src.database import _engines, _sessionmakers

    _engines.clear()
    _sessionmakers.clear()
    yield
    _engines.clear()
    _sessionmakers.clear()


def _make_cfg(url: str = "postgresql+asyncpg://bot:pass@localhost:5432/test") -> DatabaseConfig:
    return DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="pass",
        database="test",
    )


class TestGetEngine:
    def test_creates_new_engine(self):
        cfg = _make_cfg()
        engine = get_engine(cfg)
        assert engine.dialect.name == "postgresql"

    def test_returns_cached_engine(self):
        cfg = _make_cfg()
        e1 = get_engine(cfg)
        e2 = get_engine(cfg)
        assert e1 is e2


class TestGetSessionmaker:
    def test_creates_new_sessionmaker(self):
        cfg = _make_cfg()
        sm = get_sessionmaker(cfg)
        assert sm is not None

    def test_returns_cached_sessionmaker(self):
        cfg = _make_cfg()
        sm1 = get_sessionmaker(cfg)
        sm2 = get_sessionmaker(cfg)
        assert sm1 is sm2


class TestGetSession:
    async def test_yields_session(self):
        mock_session = AsyncMock()
        mock_cm = MagicMock()
        mock_cm.__aenter__.return_value = mock_session
        mock_cm.__aexit__.return_value = None

        sm_mock = MagicMock()
        sm_mock.return_value = mock_cm

        with patch("src.database.get_sessionmaker", return_value=sm_mock):
            gen = get_session(_make_cfg())
            session = await gen.__anext__()
            assert session is mock_session


class TestInitSchema:
    async def test_executes_schema_sql(self):
        conn_mock = AsyncMock()
        conn_mock.dialect.identifier_preparer.quote_schema.return_value = '"test_schema"'

        begin_cm = AsyncMock()
        begin_cm.__aenter__.return_value = conn_mock

        engine_mock = MagicMock()
        engine_mock.begin.return_value = begin_cm

        await init_schema(engine_mock, "test_schema")

        conn_mock.dialect.identifier_preparer.quote_schema.assert_called_once_with("test_schema")
        assert conn_mock.execute.call_count == 2


class TestCloseAll:
    async def test_disposes_all_engines(self):
        engine_mock = AsyncMock()
        from src.database import _engines, _sessionmakers

        _engines["test"] = engine_mock
        _sessionmakers["test"] = MagicMock()

        await close_all()

        engine_mock.dispose.assert_awaited_once()
        assert len(_engines) == 0
        assert len(_sessionmakers) == 0


class TestKeyingBySchema:
    def test_engines_distinct_per_schema_same_url(self):
        cfg_a = _make_cfg()
        cfg_b = _make_cfg().model_copy(update={"db_schema": "other_schema"})
        e_a = get_engine(cfg_a)
        e_b = get_engine(cfg_b)
        assert e_a is not e_b

    def test_engines_cached_same_schema(self):
        cfg = _make_cfg()
        assert get_engine(cfg) is get_engine(cfg)

    def test_sessionmakers_distinct_per_schema_same_url(self):
        cfg_a = _make_cfg()
        cfg_b = _make_cfg().model_copy(update={"db_schema": "other_schema"})
        sm_a = get_sessionmaker(cfg_a)
        sm_b = get_sessionmaker(cfg_b)
        assert sm_a is not sm_b


class TestSetConnectSearchPath:
    def test_quotes_schema_and_executes(self):
        from src.database import _set_connect_search_path

        dbapi_conn = MagicMock()
        engine = MagicMock()
        engine.dialect.identifier_preparer.quote_schema.return_value = '"frizer_e276ed25"'

        _set_connect_search_path(dbapi_conn, engine, "frizer_e276ed25")

        dbapi_conn._connection.execute.assert_called_once_with(
            'SET search_path TO "frizer_e276ed25"'
        )
        dbapi_conn.await_.assert_called_once()

    def test_engine_registers_connect_search_path_listener(self):
        import sqlalchemy.event.api as event_api

        engine = MagicMock()
        dbapi_conn = MagicMock()

        with (
            patch("src.database.create_async_engine", return_value=engine),
            patch.object(event_api, "listen") as mock_listen,
            patch("src.database._set_connect_search_path") as mock_set,
        ):
            cfg = _make_cfg().model_copy(update={"db_schema": "test_schema"})
            get_engine(cfg)

            mock_listen.assert_called_once()
            target, identifier, fn = mock_listen.call_args.args
            assert target is engine.sync_engine
            assert identifier == "connect"

            fn(dbapi_conn, None)

            mock_set.assert_called_once_with(dbapi_conn, engine, "test_schema")
