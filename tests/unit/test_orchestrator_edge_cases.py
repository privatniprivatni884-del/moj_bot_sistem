"""F6-8: Edge case tests for orchestrator functions."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.config import Config
from src.godfather.orchestrator import (
    OrchestratorError,
    _api_url,
    _safe_schema,
    pick_father,
    takeover,
)
from src.godfather.orchestrator import selection as selection_mod
from src.godfather.orchestrator import spawn as spawn_mod
from src.models.base import Base
from src.models.godfather import FatherRegistry
from tests.helpers import SqliteDbCfg


def _sqlite_cfg(tmp_path: Path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/edge.db",
    )


@pytest_asyncio.fixture
async def db(tmp_path):
    cfg = _sqlite_cfg(tmp_path, "father")
    edge_path = tmp_path / "edge.db"
    father_path = tmp_path / "edge_father.db"
    godfather_path = tmp_path / "edge_godfather.db"
    father2_path = tmp_path / "edge_father2.db"
    father3_path = tmp_path / "edge_father3.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{edge_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{father2_path}' AS father2")
        cur.execute(f"ATTACH DATABASE '{father3_path}' AS father3")
        cur.close()

    # Bind father tables to "father" schema so they get created in the attached DB
    for t in Base.metadata.tables.values():
        if t.name in ("bot_registry", "bot_questions", "bot_answers", "bot_deployments",
                      "bot_events", "daily_reports", "analytics_aggregates", "extension_logs",
                      "monthly_reports", "feature_requests_father", "f_ai_insights", "f_ai_decisions",
                      "f_ai_cost_logs", "f_ai_decision_logs", "cross_bot_conflicts",
                      "cross_bot_experiment_entries", "cross_bot_kb_entries", "cross_bot_patterns",
                      "cross_bot_quality_gates", "cross_bot_review_queue", "missing_service_candidates",
                      "cross_bot_experiments", "cross_bot_rate_limit_states", "cross_template_bridges",
                      "cross_template_bridge_logs", "cohort_definitions", "cohort_assignments",
                      "user_cohorts", "user_cohort_history", "cohort_health", "cohort_assignment_ttl",
                      "conflict_model_registry", "conflict_resolution_training",
                      "bandit_states", "bandit_allocation_logs", "experiments", "experiment_variants",
                      "experiment_assignments", "experiment_events", "experiment_results",
                      "proactive_kb_configs", "proactive_kb_queues", "question_counters",
                      "kb_review_audits", "kb_quality_gate_logs", "kb_review_configs",
                      "golden_set_metadata", "evaluation_history", "optimizer_configs",
                      "prompt_versions", "model_registry_rows", "optimizer_change_proposals",
                      "ai_insights", "ai_decisions", "ai_cost_logs", "ai_decision_logs"):
            t.schema = "father"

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
        await conn.execute(
            text(
                'CREATE TABLE "father3".bot_registry '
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
    # Restore father tables to default schema (None)
    for t in Base.metadata.tables.values():
        if t.schema == "father":
            t.schema = None
    await engine.dispose()


async def seed_father(cfg, father_id, schema, bots=0, status="active", port=0):
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=father_id,
                api_key_hash="",
                status=status,
                port=port or (8001 if schema == "father" else 8010),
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
async def test_pick_father_excludes_dead_fathers(db, monkeypatch):
    """pick_father excludes dead/failed fathers."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0, status="dead")
    await seed_father(db, "father2", "father2", bots=0, status="active")

    got = await pick_father(db)
    assert got is not None
    assert got[0] == "father2"


@pytest.mark.asyncio
async def test_pick_father_excludes_failed_fathers(db, monkeypatch):
    """pick_father excludes failed fathers (status='failed')."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0, status="failed")
    await seed_father(db, "father2", "father2", bots=0, status="active")

    got = await pick_father(db)
    assert got is not None
    assert got[0] == "father2"


@pytest.mark.asyncio
async def test_pick_father_respects_max_bots_limit(db, monkeypatch):
    """pick_father respects max_bots_per_father limit."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 2
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=2)  # at limit
    await seed_father(db, "father2", "father2", bots=1)  # under limit

    got = await pick_father(db)
    assert got is not None
    assert got[0] == "father2"


@pytest.mark.asyncio
async def test_pick_father_excludes_starting_at_limit(db, monkeypatch):
    """pick_father excludes starting fathers at limit."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=1, status="starting")

    assert await pick_father(db) is None


@pytest.mark.asyncio
async def test_spawn_father_cleans_up_on_health_timeout(db, monkeypatch):
    """spawn_father does NOT register father in DB if health check fails."""
    db_cfg = MagicMock()
    db_cfg.db_schema = "godfather"

    proc = MagicMock()
    proc.returncode = None
    proc.terminate = MagicMock()
    proc.kill = MagicMock()
    proc.wait = AsyncMock(return_value=0)

    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_timeout(url, **kw):
        return False

    # Patch na vlasnički modul: `spawn.py` zove svoj `_wait_healthy`, a
    # `_free_port` uvozi iz `selection` unutar poziva.
    monkeypatch.setattr(spawn_mod, "_wait_healthy", fake_health_timeout)
    monkeypatch.setattr(selection_mod, "_free_port", lambda start=8001: 8077)

    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    session.add = MagicMock()
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(spawn_mod, "get_sessionmaker", lambda cfg: sm)

    with pytest.raises(OrchestratorError):
        await spawn_mod.spawn_father(db_cfg)

    proc.terminate.assert_called_once()
    # Registry row should NOT be added (add called only on success)
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_takeover_when_target_at_limit(db, tmp_path, monkeypatch):
    """Takeover picks different target if chosen one is at limit."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "dead_father", "father", bots=0, status="dead")
    await seed_father(db, "father_full", "father2", bots=1, port=8020)  # at limit
    await seed_father(db, "father_empty", "father3", bots=0, port=8030)  # empty

    # Add bot to dead father's schema
    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        await s.execute(
            text(
                'INSERT INTO "father".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, "
                "cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, "
                "privacy_missing_service, cross_template_enabled) "
                "VALUES ('bot-1', 'tok', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
            )
        )
        await s.commit()

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "bot-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n',
        encoding="utf-8",
    )

    result = await takeover(db, "dead_father", config_dir=cfg_dir)
    # Should pick father_empty (father3) since father_full (father2) is at limit
    assert result["target"] == "father_empty"


@pytest.mark.asyncio
async def test_takeover_idempotent_on_existing_bots(db, tmp_path, monkeypatch):
    """Takeover skips bots that already exist in target schema."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    # `_gf_cfg` se patcha na modulu koji ga stvarno zove (`selection`), ne na
    # paketu — paket je samo re-export i patch na njemu je tihi no-op.
    monkeypatch.setattr(selection_mod, "_gf_cfg", lambda: fake)

    await seed_father(db, "dead_father", "father", bots=0, status="dead")
    await seed_father(db, "target_father", "father2", bots=0, port=8020)

    # Add bot to dead father's schema
    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        await s.execute(
            text(
                'INSERT INTO "father".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, "
                "cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, "
                "privacy_missing_service, cross_template_enabled) "
                "VALUES ('bot-1', 'tok', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
            )
        )
        # Pre-existing bot in target schema
        await s.execute(
            text(
                'INSERT INTO "father2".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active, "
                "cross_learning_enabled, privacy_kb_propagation, privacy_schedule_mining, "
                "privacy_missing_service, cross_template_enabled) "
                "VALUES ('bot-1', 'tok', 42, 'frizer', 'active', 1, 1, 1, 1, 1, 0)"
            )
        )
        await s.commit()

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "bot-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n',
        encoding="utf-8",
    )

    result = await takeover(db, "dead_father", config_dir=cfg_dir)
    assert result["target"] == "target_father"
    # moved counts TOML updates, not inserts; check that no duplicate insert happened
    async with sm() as s:
        copied = (
            await s.execute(text('SELECT COUNT(*) FROM "father2".bot_registry WHERE bot_id = "bot-1"'))
        ).scalar_one()
        assert copied == 1  # still only one, no duplicate insert
        # Also verify child_bot_count wasn't incremented
        tgt_row = (
            await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == "target_father"))
        ).scalar_one()
        assert tgt_row.child_bot_count == 0  # no new bots added


@pytest.mark.asyncio
async def test_safe_schema_rejects_invalid_names():
    """_safe_schema rejects invalid schema names."""
    assert _safe_schema("valid") == "valid"
    assert _safe_schema("valid123") == "valid123"
    assert _safe_schema("a") == "a"

    with pytest.raises(OrchestratorError):
        _safe_schema("1bad")  # starts with digit

    with pytest.raises(OrchestratorError):
        _safe_schema("bad;")  # contains semicolon

    with pytest.raises(OrchestratorError):
        _safe_schema("")  # empty

    with pytest.raises(OrchestratorError):
        _safe_schema("bad-name")  # contains hyphen

    with pytest.raises(OrchestratorError):
        _safe_schema("bad.name")  # contains dot

    with pytest.raises(OrchestratorError):
        _safe_schema("bad name")  # contains space

    with pytest.raises(OrchestratorError):
        _safe_schema("bád")  # non-ASCII


@pytest.mark.asyncio
async def test_api_url_handles_missing_port():
    """_api_url returns default when port is None."""
    from src.config import DEFAULT_FATHER_API_URL

    row = FatherRegistry(father_id="test", port=None)
    assert _api_url(row) == DEFAULT_FATHER_API_URL

    row2 = FatherRegistry(father_id="test2", port=8080)
    assert _api_url(row2) == "http://127.0.0.1:8080"
