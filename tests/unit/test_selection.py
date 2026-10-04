"""Tests for pick_father with FOR UPDATE SKIP LOCKED."""
from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from src.config import DatabaseConfig
from src.godfather.orchestrator.selection import pick_father
from src.models.godfather import FatherRegistry


class SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


def _sqlite_cfg(tmp_path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/t.db",
    )


@pytest_asyncio.fixture
async def db(tmp_path):
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import src.database as db_mod

    # Import father models to register BotRegistry table in Base.metadata
    import src.models.father.bot_models  # noqa: F401
    import src.models.godfather  # noqa: F401
    from src.models.base import Base

    cfg = _sqlite_cfg(tmp_path, "father")
    db_path = tmp_path / "t.db"
    father_path = tmp_path / "t_father.db"
    godfather_path = tmp_path / "t_godfather.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{db_path}' AS father2")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync,
                tables=[
                    t
                    for t in Base.metadata.sorted_tables
                    if t.schema in ("father", "godfather")
                ],
            )
        )
        await conn.execute(
            text(
                'CREATE TABLE "father2".bot_registry '
                'AS SELECT * FROM "father".bot_registry WHERE 0'
            )
        )

    sm = async_sessionmaker(engine, expire_on_commit=False)
    key = db_mod._engine_key(cfg)
    db_mod._engines[key] = engine
    db_mod._sessionmakers[key] = sm

    yield cfg

    db_mod._engines.pop(key, None)
    db_mod._sessionmakers.pop(key, None)
    await engine.dispose()


async def seed_father(cfg, father_id, schema, bots=0, status="active"):
    import src.database as db_mod

    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=father_id,
                api_key_hash="",
                status=status,
                port=8001 if schema == "father" else 8010,
                schema_name=schema,
            )
        )
        for i in range(bots):
            await s.execute(
                text(
                    f'INSERT INTO "{schema}".bot_registry '
                    "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, "
                    "cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, "
                    "privacy_missing_service, cross_template_enabled) "
                    f"VALUES ('{father_id}-b{i}', 't', 1, '', 'active', 1, 1, 1, 1, 1, 0)"
                )
            )
        await s.commit()


@pytest.mark.asyncio
async def test_pick_father_uses_for_update_skip_locked(db, monkeypatch):
    """Verify FOR UPDATE SKIP LOCKED is used in the query."""
    from sqlalchemy.sql.selectable import Select

    from src.config import Config, FatherSelectionConfig

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
    )
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0)

    # Capture the compiled SQL to verify FOR UPDATE SKIP LOCKED
    import src.database as db_mod
    original_get_sessionmaker = db_mod.get_sessionmaker
    captured_stmt = None

    def mock_get_sessionmaker(cfg):
        sm = original_get_sessionmaker(cfg)

        class MockSession:
            def __init__(self, real_session):
                self._real = real_session

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                await self._real.__aexit__(*args)

            async def execute(self, stmt, *args, **kwargs):
                nonlocal captured_stmt
                # Capture the first Select statement (the FOR UPDATE one)
                if captured_stmt is None and isinstance(stmt, Select):
                    captured_stmt = stmt
                return await self._real.execute(stmt, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._real, name)

        class MockSessionMaker:
            def __call__(self):
                return MockSession(sm())

        return MockSessionMaker()

    monkeypatch.setattr(db_mod, "get_sessionmaker", mock_get_sessionmaker)

    await pick_father(db)

    # Verify FOR UPDATE SKIP LOCKED was applied to the statement
    assert captured_stmt is not None
    assert captured_stmt._for_update_arg is not None
    assert captured_stmt._for_update_arg.skip_locked is True


@pytest.mark.asyncio
async def test_pick_father_warning_at_80pct(db, monkeypatch, caplog):
    """Warning metric emitted when father at >=80% capacity."""
    import logging

    from src.config import Config, FatherSelectionConfig

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 10
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
    )
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=8)  # 80% capacity

    with caplog.at_level(logging.WARNING):
        got = await pick_father(db)
        assert got is not None
        assert any("80%" in record.message or "capacity" in record.message.lower() for record in caplog.records)


@pytest.mark.asyncio
async def test_pick_father_full_returns_none(db, monkeypatch):
    """All fathers at max_bots -> returns None."""
    from src.config import Config, FatherSelectionConfig

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
    )
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=1)

    # With 1 bot and max_bots_per_father=1, should return None
    result = await pick_father(db)
    assert result is None, f"Expected None when father at capacity, got {result}"


@pytest.mark.asyncio
async def test_pick_father_lock_timeout_applied(monkeypatch):
    """Verify lock_timeout_ms is applied as statement_timeout for PostgreSQL."""
    from sqlalchemy.sql.elements import TextClause

    from src.config import Config, DatabaseConfig, FatherSelectionConfig
    from src.models.godfather import FatherRegistry

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
        lock_timeout_ms=3000,
    )
    # Use PostgreSQL URL so pick_father detects it and applies statement_timeout
    class PostgresDbCfg(DatabaseConfig):
        @property
        def url(self) -> str:
            return "postgresql+asyncpg://user:pass@localhost/db"
    fake.database = PostgresDbCfg()
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    # Use the same PostgreSQL config for db_cfg parameter
    test_db = PostgresDbCfg()

    # Mock the sessionmaker to capture statements without real DB
    import src.database as db_mod
    executed_statements = []
    father_rows = [FatherRegistry(
        father_id="father1",
        api_key_hash="",
        status="active",
        port=8001,
        schema_name="father",
    )]

    class MockResult:
        def __init__(self, rows=None):
            self._rows = rows or []

        def scalars(self):
            class Scalars:
                def __init__(self, rows):
                    self._rows = rows
                def all(self):
                    return self._rows
            return Scalars(self._rows)

        def scalar_one(self):
            return 0  # bot count = 0

    class MockSession:
        def __init__(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, stmt, *args, **kwargs):
            if isinstance(stmt, TextClause):
                stmt_str = str(stmt)
                executed_statements.append(stmt_str)
                if "statement_timeout" in stmt_str:
                    return MockResult()
            elif hasattr(stmt, '_for_update_arg'):  # FOR UPDATE query
                return MockResult(father_rows)
            return MockResult()

    class MockSessionMaker:
        def __call__(self):
            return MockSession()

    monkeypatch.setattr(db_mod, "get_sessionmaker", lambda cfg: MockSessionMaker())

    await pick_father(test_db)

    # Verify SET LOCAL statement_timeout was executed with lock_timeout_ms
    timeout_stmts = [s for s in executed_statements if "statement_timeout" in s]
    assert len(timeout_stmts) == 1
    assert "3000" in timeout_stmts[0]


@pytest.mark.asyncio
async def test_pick_father_starting_counts_toward_capacity(db, monkeypatch):
    """Father with status='starting' counts toward capacity."""
    from src.config import Config, FatherSelectionConfig

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
    )
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0, status="starting")

    got = await pick_father(db)
    assert got is not None
    assert got[0] == "father1"


@pytest.mark.asyncio
async def test_pick_father_retry_on_lock_timeout(db, monkeypatch):
    """Retry logic on lock timeout (3 attempts)."""
    from sqlalchemy.sql.selectable import Select

    from src.config import Config, FatherSelectionConfig

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    fake.godfather.warning_utilization_pct = 80
    fake.godfather.father_selection = FatherSelectionConfig(
        use_select_for_update=True,
        skip_locked=True,
        lock_timeout_ms=5000,
        retry_attempts=3,
        retry_delay_ms=100,
    )
    monkeypatch.setattr("src.godfather.orchestrator.selection._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0)

    # Mock the session.execute to raise OperationalError on first 2 FOR UPDATE calls
    import src.database as db_mod
    original_get_sessionmaker = db_mod.get_sessionmaker
    lock_call_count = 0

    def mock_get_sessionmaker(cfg):
        nonlocal lock_call_count
        sm = original_get_sessionmaker(cfg)

        class MockSession:
            def __init__(self, real_session):
                self._real = real_session

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                await self._real.__aexit__(*args)

            async def execute(self, stmt, *args, **kwargs):
                nonlocal lock_call_count
                # Only count the FOR UPDATE select statement (the one that acquires the lock)
                if isinstance(stmt, Select) and stmt._for_update_arg is not None:
                    lock_call_count += 1
                    if lock_call_count <= 2:
                        raise OperationalError("Lock timeout", "", None)
                return await self._real.execute(stmt, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._real, name)

        class MockSessionMaker:
            def __call__(self):
                return MockSession(sm())

        return MockSessionMaker()

    monkeypatch.setattr(db_mod, "get_sessionmaker", mock_get_sessionmaker)

    got = await pick_father(db)
    assert got is not None
    assert lock_call_count == 3  # 3 attempts (2 failures + 1 success)
