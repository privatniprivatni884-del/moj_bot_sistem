"""F6-8: Edge case tests for orchestrator functions."""
from __future__ import annotations

from pathlib import Path

import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.godfather.orchestrator import (
    pick_father,
)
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
async def db(tmp_path, tmp_db_path):
    cfg = _sqlite_cfg(tmp_path, "father")
    father_path = tmp_path / "edge_father.db"
    godfather_path = tmp_path / "edge_godfather.db"
    father2_path = tmp_path / "edge_father2.db"
    father3_path = tmp_path / "edge_father3.db"
    engine = create_async_engine(tmp_db_path)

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
    await engine.dispose()


async def seed_father(cfg, father_id, schema, bots=0, status="active"):
    from sqlalchemy import insert

    import src.database as db_mod

    sm = db_mod._sessionmakers.get(db_mod._engine_key(cfg))
    if sm is None:
        raise RuntimeError("db fixture not initialized")

    async with sm() as session:
        stmt = insert(FatherRegistry).values(
            father_id=father_id,
            name=f"father_{father_id}",
            api_key_hash="hash",
            status=status,
        )
        await session.execute(stmt)
        await session.commit()


async def test_pick_father_returns_father_with_fewest_bots(tmp_path, db):
    """pick_father should return the father with the fewest active bots."""
    from src.godfather.orchestrator.selection import pick_father

    # Seed fathers
    await seed_father(db, "father_1", "father", bots=5)
    await seed_father(db, "father_2", "father", bots=2)
    await seed_father(db, "father_3", "father", bots=7)

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked == "father_2"


async def test_pick_father_skips_inactive_fathers(tmp_path, db):
    """Inactive fathers should not be picked."""
    await seed_father(db, "father_active", "father", bots=0, status="active")
    await seed_father(db, "father_inactive", "father", bots=0, status="inactive")

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked == "father_active"


async def test_pick_father_returns_none_when_all_full(tmp_path, db):
    """If all fathers have max bots, return None."""
    await seed_father(db, "father_1", "father", bots=100)
    await seed_father(db, "father_2", "father", bots=100)

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked is None
