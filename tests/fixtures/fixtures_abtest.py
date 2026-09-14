"""Shared fixtures and seed helpers for the SI-5 A/B testing lifecycle.

Mirrors the sqlite/JSONB conventions used by the experiment unit tests: schemas
are stripped for sqlite, JSONB is compiled to JSON, table keys are re-registered
without the ``father.`` prefix, and ``get_sessionmaker`` in every selfimprove
module is routed at the in-memory session maker so the real orchestration flow
runs against a throwaway database.
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.models import (
    AiCostLog,
    AiDecision,
    BotRegistry,
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
    OutcomeMeasurement,
    QuestionLog,
)
from src.models.base import Base


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


#: ``father.``-prefixed table keys re-registered without the schema prefix.
_ABTEST_TABLES = {
    "f_experiments",
    "f_experiment_variants",
    "f_experiment_assignments",
    "f_experiment_events",
    "f_experiment_results",
    "bot_registry",
    "f_ai_decisions",
    "ai_cost_log",
    "f_outcome_measurements",
    "f_question_log",
}

_ABTEST_TABLES_TO_CREATE = [
    Experiment.__table__,
    ExperimentVariant.__table__,
    ExperimentAssignment.__table__,
    ExperimentEvent.__table__,
    ExperimentResult.__table__,
    BotRegistry.__table__,
    AiDecision.__table__,
    AiCostLog.__table__,
    OutcomeMeasurement.__table__,
    QuestionLog.__table__,
]


def _fix_metadata_keys() -> None:
    """Re-key ``father.`` tables to schema-less names after the schema strip."""
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in _ABTEST_TABLES:
            Base.metadata._add_table(key.replace("father.", "", 1), table.schema, table)


@pytest.fixture
async def abtest_sm():
    """In-memory sqlite session maker with every A/B lifecycle table registered."""
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas: dict[str, str] = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    _fix_metadata_keys()
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=_ABTEST_TABLES_TO_CREATE)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


SELFIMPROVE_MODULES = (
    "src.father.selfimprove.experiment",
    "src.father.selfimprove.assignment",
    "src.father.selfimprove.analysis",
    "src.father.selfimprove.guardrails",
    "src.father.selfimprove.experiment_scheduler",
    "src.father.selfimprove.outcome_tracker",
)


@pytest.fixture
def abtest_patch(abtest_sm, monkeypatch):
    """Route get_sessionmaker in every selfimprove module at the in-memory sm."""
    for module_name in SELFIMPROVE_MODULES:
        module = importlib.import_module(module_name)
        monkeypatch.setattr(module, "get_sessionmaker", lambda _cfg, _sm=abtest_sm: _sm)
    return abtest_sm


async def seed_bots(sm, *, template: str = "ab_lifecycle", count: int = 2) -> list[str]:
    """Insert ``count`` active BotRegistry bots and return their bot_ids."""
    bot_ids = [f"bot_{i + 1}" for i in range(count)]
    async with sm() as session:
        for i, bot_id in enumerate(bot_ids):
            session.add(
                BotRegistry(
                    bot_id=bot_id,
                    token_encrypted="",
                    owner_telegram_id=i + 1,
                    template=template,
                    is_active=True,
                )
            )
        await session.commit()
    return bot_ids


@pytest.fixture
async def abtest_bean(abtest_sm, abtest_patch):
    """Seeded bots plus a draft experiment with control/treatment variants."""
    from src.config import DatabaseConfig
    from src.father.selfimprove.experiment import create_experiment

    bots = await seed_bots(abtest_sm, template="ab_lifecycle")
    db_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    exp = await create_experiment(db_cfg, {
        "name": "ab_lifecycle",
        "description": "Full lifecycle experiment",
        "variant_type": "prompt",
        "variants": [
            _variant_spec("control", _CONTROL_PROMPT, is_control=True),
            _variant_spec("treatment", _TREATMENT_PROMPT, is_control=False),
        ],
        "config": _EXPERIMENT_CONFIG,
    })
    async with abtest_sm() as session:
        variants = (
            (
                await session.execute(
                    select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
                )
            )
            .scalars()
            .all()
        )
    control = next(v for v in variants if v.is_control)
    treatment = next(v for v in variants if not v.is_control)
    return _LifecycleBean(
        sm=abtest_sm,
        exp=exp,
        exp_id=exp.id,
        bots=bots,
        variants=variants,
        control=control,
        treatment=treatment,
    )


_CONTROL_PROMPT = "You are the neutral control assistant."
_TREATMENT_PROMPT = "You are the concise assertive treatment assistant."
_EXPERIMENT_CONFIG: dict[str, Any] = {
    "traffic_allocation": {"control": 0.5, "treatment": 0.5},
    "holdout_percentage": 0.0,
    "guardrail_config": {"enabled": True, "max_cost": 1000.0},
}


def _variant_spec(name: str, prompt: str, *, is_control: bool) -> dict[str, Any]:
    return {
        "name": name,
        "config": {"prompt": prompt},
        "weight": 1.0,
        "is_control": is_control,
    }


class _LifecycleBean:
    """Value object bundling the seeded lifecycle environment for a test."""

    def __init__(
        self,
        *,
        sm: Any,
        exp: Experiment,
        exp_id: int,
        bots: list[str],
        variants: list[ExperimentVariant],
        control: ExperimentVariant,
        treatment: ExperimentVariant,
    ) -> None:
        self.sm = sm
        self.exp = exp
        self.exp_id = exp_id
        self.bots = bots
        self.variants = variants
        self.control = control
        self.treatment = treatment
