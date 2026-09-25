from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from aiohttp import web
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from src.config import Config
from src.database import get_sessionmaker
from src.godfather import orchestrator as orch
from src.models import Base
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry
from tests.integration.conftest import SqliteDbCfg


def _cfg(path, schema):
    return SqliteDbCfg(
        host="", port=0, user="", password="", db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{path}",
    )


@pytest_asyncio.fixture
async def orch_env(app_db, monkeypatch):
    """Use app_db but create a separate database file for father2 and attach it."""
    cfg = _cfg(app_db.path, "father")
    app_db.register(cfg)

    db_path = app_db.path
    engine: AsyncEngine = app_db.engine

    # Create a separate database file for father2
    father2_db = Path(db_path).with_name("father2.db")
    father2_db_path = str(father2_db)
    main_db_path = str(db_path)

    # Create tables in father2 database
    engine2 = create_async_engine(f"sqlite+aiosqlite:///{father2_db_path}")

    # Strip schemas for SQLite and create tables in father2 database
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None

    async with engine2.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Restore schemas for other tests
    for t, s in original_schemas.items():
        if t in Base.metadata.tables:
            Base.metadata.tables[t].schema = s

    # Also create bot_registry in father2 schema (in the father2 database file)
    async with engine2.connect() as conn:
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS bot_registry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                bot_id VARCHAR(255) UNIQUE NOT NULL,
                token_encrypted VARCHAR(255) NOT NULL,
                owner_telegram_id BIGINT NOT NULL,
                template VARCHAR(255) DEFAULT '',
                status VARCHAR(20) DEFAULT 'active',
                last_report_at DATETIME,
                last_event_at DATETIME,
                last_analyzed_at DATETIME,
                is_active BOOLEAN DEFAULT 1,
                cross_learning_enabled BOOLEAN DEFAULT 1 NOT NULL,
                industry_category VARCHAR(100),
                language_preference VARCHAR(10),
                privacy_kb_propagation BOOLEAN DEFAULT 1 NOT NULL,
                privacy_schedule_mining BOOLEAN DEFAULT 1 NOT NULL,
                privacy_missing_service BOOLEAN DEFAULT 1 NOT NULL,
                cross_template_enabled BOOLEAN DEFAULT 0 NOT NULL,
                experiment_bucket VARCHAR(20)
            )
        """))
        await conn.commit()
        # Verify table exists in father2 database
        result = await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='bot_registry'"))
        table = result.fetchone()
        print(f"bot_registry table in father2.db: {table}")

    # Attach father2 database to main engine as father2 schema
    main_db_path = str(db_path)
    father2_db_path = str(father2_db)

    @event.listens_for(engine.sync_engine, "connect")
    def _attach_f2(dbapi_conn, _rec):
        print("ATTACH f2 event firing")
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father2_db_path}' AS father2")
        cur.close()

    # Add checkout event listener to attach schemas for every connection
    @event.listens_for(engine.sync_engine, "checkout")
    def _checkout(dbapi_conn, _rec, _proxy):
        print("CHECKOUT event firing")
        cur = dbapi_conn.cursor()
        # Check if already attached
        cur.execute("PRAGMA database_list")
        dbs = [row[1] for row in cur.fetchall()]
        if "father" not in dbs:
            cur.execute(f"ATTACH DATABASE '{main_db_path}' AS father")
        if "godfather" not in dbs:
            cur.execute(f"ATTACH DATABASE '{main_db_path}' AS godfather")
        if "father2" not in dbs:
            cur.execute(f"ATTACH DATABASE '{father2_db_path}' AS father2")
        cur.close()

    # Also attach for the current connection - checkout event will handle this
    # async with engine.begin() as conn:
    #     await conn.exec_driver_sql(f"ATTACH DATABASE '{father2_db_path}' AS father2")

    # Create father schema tables using a fresh connection with the father schema attached
    # The app_db fixture attaches the main database as "father" schema
    # We need to create the tables in the "father" schema explicitly
    async with engine.connect() as conn:
        # Check if father schema is attached
        result = await conn.execute(text("PRAGMA database_list"))
        dbs = result.fetchall()
        print("Database list:", dbs)

        # Create bot_registry in father schema
        await conn.execute(text(f"""
            CREATE TABLE IF NOT EXISTS "{FATHER_SCHEMA}".bot_registry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                bot_id VARCHAR(255) UNIQUE NOT NULL,
                token_encrypted VARCHAR(255) NOT NULL,
                owner_telegram_id BIGINT NOT NULL,
                template VARCHAR(255) DEFAULT '',
                status VARCHAR(20) DEFAULT 'active',
                last_report_at DATETIME,
                last_event_at DATETIME,
                last_analyzed_at DATETIME,
                is_active BOOLEAN DEFAULT 1,
                cross_learning_enabled BOOLEAN DEFAULT 1 NOT NULL,
                industry_category VARCHAR(100),
                language_preference VARCHAR(10),
                privacy_kb_propagation BOOLEAN DEFAULT 1 NOT NULL,
                privacy_schedule_mining BOOLEAN DEFAULT 1 NOT NULL,
                privacy_missing_service BOOLEAN DEFAULT 1 NOT NULL,
                cross_template_enabled BOOLEAN DEFAULT 0 NOT NULL,
                experiment_bucket VARCHAR(20)
            )
        """))
        await conn.commit()
        print(f"Created bot_registry in {FATHER_SCHEMA} schema")

        # Check if table exists
        result = await conn.execute(text(f'SELECT name FROM "{FATHER_SCHEMA}".sqlite_master WHERE type="table"'))
        tables = result.fetchall()
        print(f"Tables in {FATHER_SCHEMA}:", [t[0] for t in tables])

        # Also create bot_registry in father2 schema in the main database
        await conn.execute(text(f"""
            CREATE TABLE IF NOT EXISTS "{FATHER_SCHEMA}2".bot_registry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                bot_id VARCHAR(255) UNIQUE NOT NULL,
                token_encrypted VARCHAR(255) NOT NULL,
                owner_telegram_id BIGINT NOT NULL,
                template VARCHAR(255) DEFAULT '',
                status VARCHAR(20) DEFAULT 'active',
                last_report_at DATETIME,
                last_event_at DATETIME,
                last_analyzed_at DATETIME,
                is_active BOOLEAN DEFAULT 1,
                cross_learning_enabled BOOLEAN DEFAULT 1 NOT NULL,
                industry_category VARCHAR(100),
                language_preference VARCHAR(10),
                privacy_kb_propagation BOOLEAN DEFAULT 1 NOT NULL,
                privacy_schedule_mining BOOLEAN DEFAULT 1 NOT NULL,
                privacy_missing_service BOOLEAN DEFAULT 1 NOT NULL,
                cross_template_enabled BOOLEAN DEFAULT 0 NOT NULL,
                experiment_bucket VARCHAR(20)
            )
        """))
        await conn.commit()
        print(f"Created bot_registry in {FATHER_SCHEMA}2 schema")

        # Verify table exists
        result = await conn.execute(text(f'SELECT name FROM "{FATHER_SCHEMA}2".sqlite_master WHERE type="table" AND name="bot_registry"'))
        table = result.fetchone()
        print(f"bot_registry table in {FATHER_SCHEMA}2: {table}")

        # Also create experiment tables in father schema for the tests
        await conn.execute(text(f"""
            CREATE TABLE IF NOT EXISTS "{FATHER_SCHEMA}".f_experiments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                name VARCHAR(255) NOT NULL,
                template VARCHAR(255),
                status VARCHAR(20) DEFAULT 'draft',
                variant_type VARCHAR(20) DEFAULT 'ab',
                traffic_allocation JSON DEFAULT '{{}}',
                holdout_percentage REAL DEFAULT 0.05,
                bandit_enabled BOOLEAN DEFAULT 0,
                bandit_type VARCHAR(50),
                bandit_config JSON DEFAULT '{{}}',
                bandit_reward_type VARCHAR(20) DEFAULT 'binary',
                burn_in_pulls INTEGER DEFAULT 10,
                exploitation_threshold REAL DEFAULT 0.95,
                created_by VARCHAR(255),
                power_config JSON DEFAULT '{{}}',
                cross_template_enabled BOOLEAN DEFAULT 0,
                source_template VARCHAR(255),
                target_templates JSON DEFAULT '[]',
                bridge_strategy VARCHAR(20),
                propagation_mode VARCHAR(20),
                pause_reason TEXT,
                winner_variant_id BIGINT,
                started_at DATETIME,
                started_by VARCHAR(255),
                paused_at DATETIME,
                paused_by VARCHAR(255),
                concluded_at DATETIME,
                concluded_by VARCHAR(255),
                summary TEXT
            )
        """))

        await conn.execute(text(f"""
            CREATE TABLE IF NOT EXISTS "{FATHER_SCHEMA}".f_experiment_variants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                experiment_id BIGINT NOT NULL,
                name VARCHAR(255) NOT NULL,
                config JSON DEFAULT '{{}}',
                weight REAL DEFAULT 1.0,
                is_control BOOLEAN DEFAULT 0,
                bandit_reward_type VARCHAR(20) DEFAULT 'binary'
            )
        """))
        await conn.commit()

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    try:
        yield cfg
    finally:
        await engine2.dispose()


async def seed_father(cfg, fid, schema, status="active", port=0):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=fid, api_key_hash="", status=status,
            port=port or (8001 if schema == "father" else 8040),
            schema_name=schema,
        ))
        await s.commit()


@pytest.mark.asyncio
async def test_limit_overflow_routes_to_second_father(orch_env, tmp_path, monkeypatch):
    cfg = orch_env
    from sqlalchemy import text

    import src.database as db_mod
    import src.godfather.orchestrator as orch
    from src.services.bot_publisher import create_bot

    # Patch pick_father to use a session with attached schema
    # original_pick_father = orch.pick_father  # unused, kept for reference

    async def patched_pick_father(db_cfg):
        # Get sessionmaker and create session with attached schema
        sm = db_mod.get_sessionmaker(db_cfg)
        async with sm() as session:
            # Attach schemas for this connection (check if already attached)
            db_path = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            father2_db_path = db_path.replace('integration.db', 'father2.db')

            # Check and attach father
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if "father" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
            if "godfather" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
            if "father2" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

            # Now run the pick_father logic directly with this session
            max_bots = orch._gf_cfg().godfather.max_bots_per_father
            best = None
            best_count = -1
            rows = (
                await session.execute(
                    select(orch.FatherRegistry).where(
                        orch.FatherRegistry.is_active.is_(True),
                        orch.FatherRegistry.status.in_(("active", "starting")),
                    )
                )
            ).scalars().all()
            for row in rows:
                schema = orch._safe_schema(row.schema_name or orch.FATHER_SCHEMA)
                count = (
                    await session.execute(
                        text(f'SELECT COUNT(*) FROM "{schema}".bot_registry')
                    )
                ).scalar_one()
                if count >= max_bots:
                    continue
                if best is None or count < best_count:
                    best = (row.father_id, orch._api_url(row), schema)
                    best_count = count
            return best

    monkeypatch.setattr(orch, "pick_father", patched_pick_father)

    await seed_father(cfg, "father1", "father")
    await seed_father(cfg, "father2", "father2")  # rezerva pod limitом

    conf = tmp_path / "conf"
    first = await create_bot(
        "bot-a", "123:AAA", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )

    second = await create_bot(
        "bot-b", "123:BBB", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )
    assert first["success"] and second["success"]

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        a = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father\".bot_registry WHERE bot_id = 'bot-a'"
        ))).scalar_one()
        b = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'bot-b'"
        ))).scalar_one()
    assert (a, b) == (1, 1)


@pytest.mark.asyncio
async def test_takeover_end_to_end_via_http(orch_env, tmp_path, monkeypatch):
    """Mrtav father (niko ne sluša port) → 3 health iteracije → takeover na živог."""
    cfg = orch_env
    from aiohttp.test_utils import TestClient, TestServer
    from sqlalchemy import text


    happ = web.Application()
    happ.router.add_get("/health", lambda req: web.json_response({"status": "ok"}))
    client = TestClient(TestServer(happ))
    await client.start_server()
    live_url = str(client.make_url("/")).rstrip("/")
    live_port = live_url.rsplit(":", 1)[1]

    # Use unique father_ids to avoid conflicts with other tests
    await seed_father(cfg, "takeover_father1", "father", port=8099)  # niko ne sluša
    await seed_father(cfg, "takeover_father2", "father2", port=int(live_port))

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        # Attach schemas for this session
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, privacy_missing_service, cross_template_enabled) "
            "VALUES ('orphan-1', 'tok', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
        ))
        await s.commit()

    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "orphan-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n', encoding="utf-8"
    )

    original_ping = orch._ping

    async def smart_ping(url):
        return await original_ping(live_url if ":8040" in url else url)

    monkeypatch.setattr(orch, "_ping", smart_ping)
    async def mock_pick_father(db_cfg):
        return ("takeover_father2", live_url, "father2")
    monkeypatch.setattr(orch, "pick_father", mock_pick_father)
    try:
        for _ in range(3):
            flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")
    finally:
        await client.close()

    assert flipped == ["takeover_father1"]
    async with sm() as s:
        dead = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "takeover_father1")
        )).scalar_one()
        assert dead.status == "dead"
        copied = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'orphan-1'"
        ))).scalar_one()
    assert copied == 1

    import toml as toml_mod

    child = toml_mod.load(conf / "orphan-1.toml")
    assert child["father"]["api_url"].endswith(str(int(live_port)))


@pytest.mark.asyncio
async def test_restart_policy_enforced_in_integration(orch_env, tmp_path, monkeypatch):
    """Managed father dies -> restart up to 3 times -> then stays dead."""
    cfg = orch_env
    from sqlalchemy import text
    import src.godfather.orchestrator as orch
    import src.database as db_mod

    # Patch pick_father to return our test father
    async def mock_pick_father(db_cfg):
        sm = db_mod.get_sessionmaker(db_cfg)
        async with sm() as session:
            db_path = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            father2_db_path = db_path.replace('integration.db', 'father2.db')
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if "father" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
            if "godfather" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
            if "father2" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == "test_father")
                )
            ).scalar_one_or_none()
            if row:
                return (row.father_id, orch._api_url(row), row.schema_name or orch.FATHER_SCHEMA)
        return None

    monkeypatch.setattr(orch, "pick_father", mock_pick_father)

    # Create a managed father that will die immediately
    await seed_father(cfg, "test_father", "father", status="active", port=8999)

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        # Update to managed_by=orchestrator
        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test_father")
            )
        ).scalar_one()
        row.managed_by = "orchestrator"
        row.restart_count = 0
        row.restart_window_start = None
        await s.commit()

    # Mock spawn_father to always fail (simulate immediate death)
    original_spawn = orch.spawn_father
    spawn_attempts = []

    async def failing_spawn(db_cfg, procs=None):
        spawn_attempts.append(len(spawn_attempts) + 1)
        raise orch.OrchestratorError("father failed to start")

    monkeypatch.setattr(orch, "spawn_father", failing_spawn)

    # Mock _ping to always return False (father is dead)
    async def always_fail_ping(url):
        return False

    monkeypatch.setattr(orch, "_ping", always_fail_ping)

    # Run check_all_fathers multiple times to trigger restarts
    # First 3 health checks should fail and increment fail_count
    for i in range(3):
        flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")

    # Father should be dead now
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test_father")
            )
        ).scalar_one()
        assert row.status == "dead"
        assert row.fail_count >= 3

    # Now trigger restart attempts (check_all_fathers also attempts restarts for dead managed fathers)
    # We need to run check_all_fathers again to trigger restart logic
    for attempt in range(3):
        flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")
        # Each call should attempt a restart

    # Verify 3 restart attempts were made
    assert len(spawn_attempts) == 3

    # 4th attempt should be blocked by restart policy
    flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")
    assert len(spawn_attempts) == 3  # No more attempts

    # Verify father is still dead and restart_count is 3
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test_father")
            )
        ).scalar_one()
        assert row.status == "dead"
        assert row.restart_count == 3


@pytest.mark.asyncio
async def test_restart_counter_resets_after_10min_integration(orch_env, tmp_path, monkeypatch):
    """Restart counter resets after 10 minutes."""
    cfg = orch_env
    from sqlalchemy import text
    from datetime import datetime, timezone, timedelta
    import src.godfather.orchestrator as orch
    import src.database as db_mod

    # Patch pick_father
    async def mock_pick_father(db_cfg):
        sm = db_mod.get_sessionmaker(db_cfg)
        async with sm() as session:
            db_path = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            father2_db_path = db_path.replace('integration.db', 'father2.db')
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if "father" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
            if "godfather" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
            if "father2" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == "test_father2")
                )
            ).scalar_one_or_none()
            if row:
                return (row.father_id, orch._api_url(row), row.schema_name or orch.FATHER_SCHEMA)
        return None

    monkeypatch.setattr(orch, "pick_father", mock_pick_father)

    # Create a managed father with restart_count=3 and old restart_window_start
    await seed_father(cfg, "test_father2", "father", status="dead", port=8998)

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test_father2")
            )
        ).scalar_one()
        row.managed_by = "orchestrator"
        row.restart_count = 3
        # Set restart_window_start to 11 minutes ago (expired window)
        row.restart_window_start = datetime.now(timezone.utc) - timedelta(minutes=11)
        row.last_restart_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        await s.commit()

    # Mock spawn_father to succeed this time
    spawn_called = []

    async def succeeding_spawn(db_cfg, procs=None):
        spawn_called.append(True)
        return {"father_id": "test_father2", "api_url": "http://127.0.0.1:8998", "db_schema": "father"}

    monkeypatch.setattr(orch, "spawn_father", succeeding_spawn)

    # Mock _ping to return False (father still dead)
    async def always_fail_ping(url):
        return False

    monkeypatch.setattr(orch, "_ping", always_fail_ping)

    # Run check_all_fathers - should attempt restart since window expired
    flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")

    # Should have attempted restart (window expired, counter reset)
    assert len(spawn_called) == 1

    # Verify restart_count was reset and new attempt counted
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test_father2")
            )
        ).scalar_one()
        # After window reset, restart_count should be 1 (new attempt)
        assert row.restart_count == 1


@pytest.mark.asyncio
async def test_takeover_copies_bots_and_updates_toml(orch_env, tmp_path, monkeypatch):
    """Takeover copies bots and updates child TOML [father] api_url."""
    cfg = orch_env
    from sqlalchemy import text
    import src.godfather.orchestrator as orch
    import src.database as db_mod
    import toml as toml_mod

    # Setup: two fathers, one with bots, one dies
    await seed_father(cfg, "dead_father", "father", status="dead", port=8997)
    await seed_father(cfg, "live_father", "father2", status="active", port=8041)

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        # Add bots to dead father's schema
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, privacy_missing_service, cross_template_enabled) "
            "VALUES ('bot-1', 'tok1', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
        ))
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, privacy_missing_service, cross_template_enabled) "
            "VALUES ('bot-2', 'tok2', 43, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
        ))
        await s.commit()

    # Create child TOML files
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "bot-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n', encoding="utf-8"
    )
    (conf / "bot-2.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 43\n', encoding="utf-8"
    )

    # Mock pick_father to return live_father
    async def mock_pick_father(db_cfg):
        sm = db_mod.get_sessionmaker(db_cfg)
        async with sm() as session:
            db_path = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            father2_db_path = db_path.replace('integration.db', 'father2.db')
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if "father" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
            if "godfather" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
            if "father2" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == "live_father")
                )
            ).scalar_one_or_none()
            if row:
                return (row.father_id, orch._api_url(row), row.schema_name or orch.FATHER_SCHEMA)
        return None

    monkeypatch.setattr(orch, "pick_father", mock_pick_father)

    # Trigger takeover
    result = await orch.takeover(cfg, "dead_father", config_dir=conf)

    # Verify result
    assert result["moved"] == 2
    assert result["target"] == "live_father"

    # Verify bots copied to live_father's schema (father2)
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        count = (
            await s.execute(text('SELECT COUNT(*) FROM "father2".bot_registry WHERE bot_id IN ("bot-1", "bot-2")'))
        ).scalar_one()
        assert count == 2

    # Verify child TOML files updated with new father api_url
    for bot_id in ["bot-1", "bot-2"]:
        child = toml_mod.load(conf / f"{bot_id}.toml")
        assert "father" in child
        assert child["father"]["api_url"] == "http://127.0.0.1:8041"

    # Verify dead father's child_bot_count is 0
    async with sm() as s:
        db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))

        dead = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "dead_father")
            )
        ).scalar_one()
        assert dead.child_bot_count == 0

        live = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "live_father")
            )
        ).scalar_one()
        assert live.child_bot_count == 2


@pytest.mark.asyncio
async def test_takeover_when_no_target_father_spawns_new(orch_env, tmp_path, monkeypatch):
    """Takeover spawns new father if no target available."""
    cfg = orch_env
    from sqlalchemy import text, event
    import src.godfather.orchestrator as orch
    import src.database as db_mod

    # Get engine and add checkout listener for new_father schema BEFORE any DB operations
    engine = db_mod._engines.get(db_mod._engine_key(cfg))
    db_path = cfg.url.replace('sqlite+aiosqlite:///', '')
    
    @event.listens_for(engine.sync_engine, "checkout")
    def _attach_new_father(dbapi_conn, _rec, _proxy):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA database_list")
        dbs = [row[1] for row in cur.fetchall()]
        if "new_father" not in dbs:
            cur.execute(f"ATTACH DATABASE '{db_path}' AS new_father")
        cur.close()

    # Setup: one dead father with bots, NO live fathers
    await seed_father(cfg, "lonely_dead", "father", status="dead", port=8996)

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))
        if "new_father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS new_father"))

        # Add a bot to dead father's schema
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, privacy_missing_service, cross_template_enabled) "
            "VALUES ('lonely-bot', 'tok', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
        ))
        await s.commit()

    # Create child TOML file for the bot
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "lonely-bot.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n', encoding="utf-8"
    )

    # Create the bot_registry table in new_father schema
    async with sm() as s:
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "new_father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS new_father"))
        await s.execute(text(
            'CREATE TABLE IF NOT EXISTS "new_father".bot_registry ('
            'id INTEGER PRIMARY KEY AUTOINCREMENT,'
            'created_at DATETIME DEFAULT CURRENT_TIMESTAMP,'
            'updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,'
            'bot_id VARCHAR(255) UNIQUE NOT NULL,'
            'token_encrypted VARCHAR(255) NOT NULL,'
            'owner_telegram_id BIGINT NOT NULL,'
            'template VARCHAR(255) DEFAULT "",'
            'status VARCHAR(20) DEFAULT "active",'
            'last_report_at DATETIME,'
            'last_event_at DATETIME,'
            'last_analyzed_at DATETIME,'
            'is_active BOOLEAN DEFAULT 1,'
            'cross_learning_enabled BOOLEAN DEFAULT 1 NOT NULL,'
            'industry_category VARCHAR(100),'
            'language_preference VARCHAR(10),' 
            'privacy_kb_propagation BOOLEAN DEFAULT 1 NOT NULL,'
            'privacy_schedule_mining BOOLEAN DEFAULT 1 NOT NULL,'
            'privacy_missing_service BOOLEAN DEFAULT 1 NOT NULL,'
            'cross_template_enabled BOOLEAN DEFAULT 0 NOT NULL,'
            'experiment_bucket VARCHAR(20)'
            ')'
        ))
        await s.commit()

    # Mock pick_father to return None (no available fathers)
    async def mock_pick_father_none(db_cfg):
        return None

    monkeypatch.setattr(orch, "pick_father", mock_pick_father_none)

    # Mock spawn_father to succeed and return a new father
    # Also insert the new father into FatherRegistry
    spawned_father = {"father_id": "new_father", "api_url": "http://127.0.0.1:8995", "db_schema": "new_father"}

    async def mock_spawn_father(db_cfg, procs=None):
        # Insert the new father into FatherRegistry
        sm = db_mod.get_sessionmaker(db_cfg)
        async with sm() as session:
            db_path = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if "godfather" not in dbs:
                await session.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
            
            # Check if already exists
            existing = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == "new_father")
                )
            ).scalar_one_or_none()
            if not existing:
                session.add(FatherRegistry(
                    father_id="new_father",
                    api_key_hash="",
                    status="active",
                    managed_by="orchestrator",
                    port=8995,
                    schema_name="new_father",
                ))
                await session.commit()
        return spawned_father

    monkeypatch.setattr(orch, "spawn_father", mock_spawn_father)

    # Trigger takeover
    result = await orch.takeover(cfg, "lonely_dead", config_dir=tmp_path / "conf")

    # Verify new father was spawned and used
    assert result["target"] == "new_father"
    assert result["moved"] == 1

    # Verify bot was copied to new father's schema
    async with sm() as s:
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))
        if "new_father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS new_father"))

        count = (
            await s.execute(text('SELECT COUNT(*) FROM "new_father".bot_registry WHERE bot_id = "lonely-bot"'))
        ).scalar_one()
        assert count == 1

    # Verify dead father's child_bot_count is 0
    async with sm() as s:
        father2_db_path = db_path.replace('integration.db', 'father2.db')
        result = await s.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if "father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS father"))
        if "godfather" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS godfather"))
        if "father2" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{father2_db_path}' AS father2"))
        if "new_father" not in dbs:
            await s.execute(text(f"ATTACH DATABASE '{db_path}' AS new_father"))

        dead = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "lonely_dead")
            )
        ).scalar_one()
        assert dead.child_bot_count == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

