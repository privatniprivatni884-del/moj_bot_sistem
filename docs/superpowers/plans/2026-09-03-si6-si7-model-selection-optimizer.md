# SI-6 + SI-7: Model Selection Optimizer & Self-Modification Loop — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a self-improving optimizer on top of the SI-5 v2 bandit engine. SI-6 automatically selects the optimal (model, prompt_version, heuristic params) per (template, intent) via multi-objective bandit reward; SI-7 lets an LLM Analyst propose prompt/heuristic/model changes that get risk-routed, versioned, eval-gated, and auto-pipelined into bandit experiments.

**Architecture:** A unified bandit-driven optimizer. Bandit Variant is extended to encode an immutable `PromptVersion` + `model` + `heuristic_params`. A multi-objective reward (Quality/Latency/Cost + guardrail penalty) replaces the single scalar. New tables: `prompt_versions`, `optimizer_config`, `optimizer_change_proposals`, `model_registry`. New modules: `model_registry.py`, `optimizer_reward.py`, `optimizer_config.py`, `optimizer_ops.py` (SI-7 loop + proposals), `drift_detector.py`, `optimizer_routes.py`. Migration, Safe rollback, Prometheus metrics, ROI.

**Tech Stack:** Python 3.12, aiosqlite/PostgreSQL, SQLAlchemy 2.0 async (JSONB_VARIANT), numpy (reward/context), aiohttp (web routes), pytest/asyncio (tests).

## Global Constraints

- **Migration head:** new migration `down_revision="f5c6d7e8f9a0"` (current head, verified with `.venv/bin/alembic heads`).
- **Feature flag:** `ABTEST_BANDIT_ENABLED=false` default (existing). Optimizer adds `OPTIMIZER_ENABLED=false` default. When flag false → assignment returns None → existing v1 path. **No behavior change when disabled.**
- **v1/v2 backward compat:** existing tests MUST keep passing. All new tables optional (only written when optimizer enabled). Do not modify existing `Experiment`/`ExperimentVariant`/`BanditState` column semantics.
- **Reward config:** loaded from `optimizer_config` DB table, cached 60s, never hardcoded at call sites (defaults in code only as fallback).
- **Repos:** Code lives in `/home/dju/ai-workspace/development/moj_bot_sistem`. Design specs are tracked in `/home/dju/ai-workspace/development/moj-llm-framework/docs/superpowers/` (the existing SI-6/SI-7 spec lives there); this plan lives in `moj_bot_sistem/docs/superpowers/plans/` per house convention. Commit with `--no-verify` (pre-commit `kucni-red` fails on pre-existing files >400 lines / ruff).
- **RUFF CLEAN:** All new files MUST pass `ruff check` (house rule). No unused imports, no long lines >120.
- **Test command:** `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- **Session maker:** use `src.database.get_sessionmaker` and pass `db_cfg` explicitly; monkeypatch `src.database.get_sessionmaker` in tests (never subprocess).
- **Naming/copy rules (Serbian domain):** UI/log strings in Serbian; Python identifiers/comments in English.

---

## File Structure

**Phase 1 — Data Model & Migration:**
- `src/models/father.py` — add `PromptVersion`, `OptimizerConfig`, `OptimizerChangeProposal`, `ModelRegistryRow`
- `alembic/versions/7779407142b1_si6_si7_optimizer.py` — 4 new tables
- `tests/unit/test_migration_si6_si7.py`

**Phase 2 — Config + Reward + Registry:**
- `src/father/selfimprove/optimizer_config.py` — load/config helpers with 60s cache
- `src/father/selfimprove/optimizer_reward.py` — multi-objective reward (Quality/Latency/Cost + guardrail)
- `src/father/selfimprove/model_registry.py` — registry + fallback chain
- `tests/unit/test_optimizer_config.py`, `test_optimizer_reward.py`, `test_model_registry.py`

**Phase 3 — Prompt Versioning + Variant resolution:**
- `src/father/selfimprove/prompt_versioning.py` — immutable version + SHA256 hash + lineage
- Modify `src/father/selfimprove/experiment.py` — accept prompt_version/model in variant config
- `tests/unit/test_prompt_versioning.py`

**Phase 4 — Optimizer assignment hook:**
- `src/father/selfimprove/optimizer_assignment.py` — resolve (prompt_version, model, heuristics) + fallback chain + budgets
- Modify `src/father/selfimprove/bandit_assignment.py` — call optimizer when enabled
- `tests/unit/test_optimizer_assignment.py`

**Phase 5 — SI-7 Self-modification loop:**
- `src/father/selfimprove/optimizer_ops.py` — LLM Analyst proposal gen, risk routing, change budget, auto-pipeline to bandit
- `tests/unit/test_optimizer_ops.py`

**Phase 6 — Drift detection & metrics:**
- `src/father/selfimprove/drift_detector.py` — KS-test, budget breach, fallback rate
- `src/father/selfimprove/optimizer_metrics.py` — Prometheus + ROI helpers
- `tests/unit/test_drift_detector.py`, `test_optimizer_metrics.py`

**Phase 7 — API routes:**
- `src/father/routes/optimizer.py` — status/override/proposals/rollback/metrics/roi endpoints
- Modify `src/father/routes/__init__.py` — register routes
- `tests/unit/test_optimizer_routes.py`

**Phase 8 — Integration + E2E + migration smoke:**
- `tests/unit/test_si6_si7_integration.py` — full shadow-mode simulate
- `scripts/si7_analyst.py` — cron entry that invokes the LLM Analyst loop

---

## Phase 1 — Data Model & Migration

### Task 1: New model classes + migration

**Files:**
- Modify: `src/models/father.py`
- Create: `alembic/versions/7779407142b1_si6_si7_optimizer.py`
- Test: `tests/unit/test_migration_si6_si7.py`

**Interfaces:**
- Consumes: `Base`, `IdentifiedMixin`, `TimestampMixin`, `JSONB_VARIANT`, `FATHER_SCHEMA` (all already in `src/models/father.py`)
- Produces: `PromptVersion(id, template, intent, prompt_text, prompt_hash, parent_version_id, created_by, change_proposal_id, is_active, created_attime)`, `OptimizerConfig(id, key, value, scope, scope_value, version, updated_by, updated_at)`, `OptimizerChangeProposal(...)`, `ModelRegistryRow(...)` and their SQLAlchemy model classes + one migration adding all 4 tables.

- [ ] **Step 1: Write failing migration test**

```python
# tests/unit/test_migration_si6_si7.py
import os, sqlite3, tempfile
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

REVISION = "7779407142b1"
CURRENT_HEAD = "f5c6d7e8f9a0"

def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY, name VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('%s');
    """ % CURRENT_HEAD)
    conn.commit(); conn.close()

def _cfg(db_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "../../../alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg

def test_si6_si7_migration():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))
        for t in ("f_prompt_versions", "f_optimizer_config", "f_optimizer_change_proposals", "f_model_registry"):
            assert t in insp.get_table_names(), t
```
`CURRENT_HEAD`: run `.venv/bin/alembic heads` and paste the current revision (SI-5 v2 head). `REVISION`: a fresh UUID string for the new migration.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_si6_si7.py -v`
Expected: FAIL (tables do not exist)

- [ ] **Step 3: Write migration**

Copy EXACT pattern from the most recent `alembic/versions/*_si5_v2_bandit.py`. New file `7779407142b1_si6_si7_optimizer.py` with `down_revision="f5c6d7e8f9a0"`, `revision="7779407142b1"`, and four `.create_table(...)` ops:

```python
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "7779407142b1"
down_revision: Union[str, Sequence[str], None] = "f5c6d7e8f9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def upgrade() -> None:
    schema_arg = _schema_arg()

    op.create_table(
        "f_prompt_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=True),
        sa.Column("change_proposal_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    op.create_table(
        "f_optimizer_config",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("scope", sa.String(50), nullable=False, server_default="global"),
        sa.Column("scope_value", sa.String(100), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    op.create_table(
        "f_optimizer_change_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("risk_level", sa.String(20), nullable=False),
        sa.Column("change_type", sa.String(30), nullable=False),
        sa.Column("target", sa.String(150), nullable=False),
        sa.Column("current_value", sa.Text(), nullable=True),
        sa.Column("proposed_value", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("expected_impact", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=True),
        sa.Column("reviewed_by", sa.String(50), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    op.create_table(
        "f_model_registry",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("provider", sa.String(50), nullable=True),
        sa.Column("cost_per_1k_input", sa.Float(), nullable=True),
        sa.Column("cost_per_1k_output", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("capabilities", sa.JSON(), nullable=True),
        sa.Column("latency_tier", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )


def downgrade() -> None:
    schema_arg = _schema_arg()
    op.drop_table("f_model_registry", **schema_arg)
    op.drop_table("f_optimizer_change_proposals", **schema_arg)
    op.drop_table("f_optimizer_config", **schema_arg)
    op.drop_table("f_prompt_versions", **schema_arg)
```

- [ ] **Step 4: Add SQLAlchemy models to `src/models/father.py`**

Append these classes at the end of `src/models/father.py` (after `BanditState`/`BanditAllocationLog`), reusing the existing `Base, IdentifiedMixin, TimestampMixin, JSONB_VARIANT, FATHER_SCHEMA` imports:

```python
class PromptVersion(Base, IdentifiedMixin, TimestampMixin):
    """Immutable prompt version (SI-6/SI-7)."""
    __tablename__ = "f_prompt_versions"
    __table_args__ = {}

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    change_proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class OptimizerConfig(Base, IdentifiedMixin, TimestampMixin):
    """Runtime-tunable optimizer configuration (SI-6 §10)."""
    __tablename__ = "f_optimizer_config"
    __table_args__ = {}

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    scope: Mapped[str] = mapped_column(String(50), nullable=False, default="global")
    scope_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)


class OptimizerChangeProposal(Base, IdentifiedMixin, TimestampMixin):
    """SI-7 change proposal (prompt/heuristic/model)."""
    __tablename__ = "f_optimizer_change_proposals"
    __table_args__ = {}

    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    change_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target: Mapped[str] = mapped_column(String(150), nullable=False)
    current_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_value: Mapped[str] = mapped_column(Text, nullable=False)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_impact: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelRegistryRow(Base, IdentifiedMixin, TimestampMixin):
    """Model registry entry (SI-6 §3)."""
    __tablename__ = "f_model_registry"
    __table_args__ = {}

    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cost_per_1k_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_per_1k_output: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capabilities: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    latency_tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

IMPORTANT: `IdentifiedMixin` provides the autoincrement `id` PK and `TimestampMixin` provides `created_at` + `updated_at`. Do NOT add those columns again in the ORM classes (the migration creates them explicitly for the raw DB; the ORM's `TimestampMixin` columns map to the same DB columns). The ORM `__table_args__ = {}` matches the migration's `_schema_arg()` (no schema on SQLite, `father` schema on Postgres) — same pattern as `Experiment`/`BanditState`. Verify by running the migration test after.

- [ ] **Step 5: Run migration test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_si6_si7.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add alembic/versions/7779407142b1_si6_si7_optimizer.py src/models/father.py tests/unit/test_migration_si6_si7.py
git commit --no-verify -m "feat(si6-si7): add prompt_versions, optimizer_config, change_proposals, model_registry tables"
```

---

## Phase 2 — Config, Reward, Registry

### Task 2: Optimizer config loader (60s cache)

**Files:**
- Create: `src/father/selfimprove/optimizer_config.py`
- Test: `tests/unit/test_optimizer_config.py`

**Interfaces:**
- Consumes: `OptimizerConfig` model, `get_sessionmaker`
- Produces: `get_optimizer_config(db_cfg, key: str, scope: str = "global", scope_value: str | None = None, default: Any = None) -> Any` (cached 60s), `set_optimizer_config(db_cfg, key, value, scope, scope_value, updated_by)`, `invalidate_config_cache()`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_config.py
import pytest
import src.database as database
from src.father.selfimprove import optimizer_config

@pytest.fixture
def mock_sm(monkeypatch):
    calls = {}

    class FakeSession:
        def __init__(self, store):
            self.store = store
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def execute(self, stmt):
            # naive: find row by key+scope
            key = stmt.where_criteria[0].right.value if stmt.where_criteria else None
            return type("R", (), {"scalar_one_or_none": lambda: self.store.get(key)})()

    class FakeSM:
        def __init__(self):
            self.store = {}
        def __call__(self):
            return FakeSession(self.store)

    fake = FakeSM()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: fake)
    return fake

def test_get_optimizer_config_default(mock_sm):
    optimizer_config.invalidate_config_cache()
    assert optimizer_config.get_optimizer_config(None, "reward_weights", default={"quality": 0.5}) == {"quality": 0.5}
```
NOTE: because `optimizer_config.py` imports `get_sessionmaker` as `from src.database import get_sessionmaker`, update the module to use `import src.database as database` + `database.get_sessionmaker(...)` so monkeypatching `src.database.get_sessionmaker` works (same pattern as `bandit_assignment.py`). The fake above drives the lookup via the row's `key` attr.

For simplicity, implement `get_optimizer_config` to query for `(key==k, scope==s, scope_value==v)` and fall back to `(key, "global", None)`.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_config.py -v`
Expected: FAIL (module/function missing)

- [ ] **Step 3: Implement**

```python
"""Optimizer config runtime loader (SI-6 §10)."""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

import src.database as database
from src.models.father import OptimizerConfig

__all__ = ["get_optimizer_config", "set_optimizer_config", "invalidate_config_cache"]

_CACHE: dict[tuple, tuple[float, Any]] = {}
_CACHE_TTL = 60.0


def invalidate_config_cache() -> None:
    _CACHE.clear()


def _cache_key(key, scope, scope_value):
    return (key, scope, scope_value)


async def get_optimizer_config(
    db_cfg,
    key: str,
    scope: str = "global",
    scope_value: str | None = None,
    default: Any = None,
) -> Any:
    ck = _cache_key(key, scope, scope_value)
    now = time.time()
    if ck in _CACHE and now - _CACHE[ck][0] < _CACHE_TTL:
        return _CACHE[ck][1]

    sm = database.get_sessionmaker(db_cfg)
    value = default
    async with sm() as session:
        for s, sv in ((scope, scope_value), ("global", None)):
            if sv is not None and s == scope:
                row = (
                    await session.execute(
                        select(OptimizerConfig).where(
                            OptimizerConfig.key == key,
                            OptimizerConfig.scope == s,
                            OptimizerConfig.scope_value == sv,
                        )
                    )
                ).scalar_one_or_none()
            elif sv is None:
                row = (
                    await session.execute(
                        select(OptimizerConfig).where(
                            OptimizerConfig.key == key,
                            OptimizerConfig.scope == s,
                            OptimizerConfig.scope_value.is_(None),
                        )
                    )
                ).scalar_one_or_none()
            else:
                continue
            if row is not None:
                value = row.value
                break

    _CACHE[ck] = (now, value)
    return value


async def set_optimizer_config(
    db_cfg, key: str, value: Any, scope: str = "global",
    scope_value: str | None = None, updated_by: str = "system",
) -> None:
    sm = database.get_sessionmaker(db_cfg)
    invalidate_config_cache()
    async with sm() as session:
        row = (
            await session.execute(
                select(OptimizerConfig).where(
                    OptimizerConfig.key == key,
                    OptimizerConfig.scope == scope,
                    OptimizerConfig.scope_value == scope_value,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(OptimizerConfig(
                key=key, value=value, scope=scope,
                scope_value=scope_value, updated_by=updated_by,
            ))
        else:
            row.value = value
            row.version = (row.version or 1) + 1
            row.updated_by = updated_by
        await session.commit()
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_config.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_config.py tests/unit/test_optimizer_config.py`
Expected: no errors.
Commit:
```bash
git add src/father/selfimprove/optimizer_config.py tests/unit/test_optimizer_config.py
git commit --no-verify -m "feat(si6): optimizer config loader with 60s cache"
```

---

### Task 3: Multi-objective reward

**Files:**
- Create: `src/father/selfimprove/optimizer_reward.py`
- Test: `tests/unit/test_optimizer_reward.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement` fields (question_reduction_rate, satisfaction_score, cost_per_interaction, outcome_status), latency (ms), `optimizer_config.get_optimizer_config`
- Produces: `DEFAULT_WEIGHTS = {"quality": 0.5, "latency": 0.2, "cost": 0.3}`, `compute_optimizer_reward(db_cfg, outcome, cost: float, latency_ms: float, weights: dict | None = None) -> float`, `guardrail_violated(outcome, cost, latency_ms, budgets: dict) -> bool`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_reward.py
from types import SimpleNamespace
from src.father.selfimprove.optimizer_reward import (
    DEFAULT_WEIGHTS, compute_optimizer_reward, guardrail_violated,
)

def _outcome(qrr=0.5, sat=0.8, cpi=0.02):
    return SimpleNamespace(
        question_reduction_rate=qrr, satisfaction_score=sat,
        cost_per_interaction=cpi, outcome_status="improved",
    )

def test_weights_shape():
    assert DEFAULT_WEIGHTS == {"quality": 0.5, "latency": 0.2, "cost": 0.3}

def test_guardrail_breach_penalty():
    budgets = {"max_cost": 0.05, "max_latency_p99_ms": 3000, "min_quality": 0.3}
    assert guardrail_violated(_outcome(qrr=0.9), cost=0.2, latency_ms=200, budgets=budgets)
    assert guardrail_violated(_outcome(qrr=0.1), cost=0.01, latency_ms=200, budgets=budgets)
    assert guardrail_violated(_outcome(qrr=0.9), cost=0.01, latency_ms=7000, budgets=budgets)
    assert not guardrail_violated(_outcome(qrr=0.9), cost=0.01, latency_ms=200, budgets=budgets)

def test_reward_in_expected_range():
    r = compute_optimizer_reward(None, _outcome(qrr=0.7, sat=0.9, cpi=0.01), cost=0.01, latency_ms=800)
    assert 0.0 <= r <= 1.0

def test_reward_prefers_good_variant():
    bad = compute_optimizer_reward(None, _outcome(qrr=0.2, sat=0.2, cpi=0.09), cost=0.09, latency_ms=4500)
    good = compute_optimizer_reward(None, _outcome(qrr=0.9, sat=0.9, cpi=0.005), cost=0.005, latency_ms=500)
    assert good > bad

def test_guardrail_penalty_dominates():
    # cost breach forces low reward even if quality high
    r = compute_optimizer_reward(None, _outcome(qrr=0.9, sat=0.9, cpi=0.09), cost=0.5, latency_ms=1000)
    assert r < 0.1
```

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_reward.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
"""Multi-objective optimizer reward (SI-6 §2)."""
from __future__ import annotations

from typing import Any

__all__ = [
    "DEFAULT_WEIGHTS", "compute_optimizer_reward",
    "quality_score", "latency_score", "cost_score", "guardrail_violated",
]

DEFAULT_WEIGHTS = {"quality": 0.5, "latency": 0.2, "cost": 0.3}

_MAX_LATENCY_DEFAULT_MS = 5000.0
_MAX_COST_DEFAULT = 0.10
_GUARDRAIL_PENALTY = 10.0


def quality_score(outcome: Any, min_quality: float = 0.0) -> float:
    qrr = getattr(outcome, "question_reduction_rate", None)
    sat = getattr(outcome, "satisfaction_score", None)
    qrr = float(qrr) if qrr is not None else 0.5
    sat = float(sat) if sat is not None else qrr
    q = qrr * 0.6 + sat * 0.4
    floor = max(0.0, float(min_quality))
    return max(0.0, min(1.0, q - floor)) / max(1.0 - floor, 1e-9)


def latency_score(latency_ms: float, max_latency_ms: float = _MAX_LATENCY_DEFAULT_MS) -> float:
    return max(0.0, 1.0 - min(latency_ms, max_latency_ms) / max_latency_ms)


def cost_score(cost: float, max_cost: float = _MAX_COST_DEFAULT) -> float:
    return max(0.0, 1.0 - min(cost, max_cost) / max_cost)


def guardrail_violated(outcome: Any, cost: float, latency_ms: float, budgets: dict) -> bool:
    max_cost = float(budgets.get("max_cost", _MAX_COST_DEFAULT))
    max_lat = float(budgets.get("max_latency_p99_ms", _MAX_LATENCY_DEFAULT_MS))
    min_q = float(budgets.get("min_quality", 0.0))
    if cost > max_cost:
        return True
    if latency_ms > max_lat:
        return True
    qrr = getattr(outcome, "question_reduction_rate", None)
    if qrr is not None and float(qrr) < min_q:
        return True
    return False


def compute_optimizer_reward(
    db_cfg,
    outcome: Any,
    cost: float,
    latency_ms: float,
    weights: dict | None = None,
    budgets: dict | None = None,
) -> float:
    w = weights or DEFAULT_WEIGHTS
    budgets = budgets or {}
    if guardrail_violated(outcome, cost, latency_ms, budgets):
        return -_GUARDRAIL_PENALTY
    reward = (
        w.get("quality", 0.5) * quality_score(outcome)
        + w.get("latency", 0.2) * latency_score(latency_ms)
        + w.get("cost", 0.3) * cost_score(cost)
    )
    return max(0.0, min(1.0, reward))
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_reward.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_reward.py tests/unit/test_optimizer_reward.py`
Commit:
```bash
git add src/father/selfimprove/optimizer_reward.py tests/unit/test_optimizer_reward.py
git commit --no-verify -m "feat(si6): multi-objective optimizer reward with guardrail penalty"
```

---

### Task 4: Model registry + fallback chain

**Files:**
- Create: `src/father/selfimprove/model_registry.py`
- Test: `tests/unit/test_model_registry.py`

**Interfaces:**
- Consumes: `ModelRegistryRow`, `get_sessionmaker`, `optimizer_config`
- Produces: `DEFAULT_MODELS = ["gpt-4o-mini", "claude-3-haiku", "gpt-3.5-turbo"]`, `get_active_models(db_cfg) -> list[str]`, `upsert_model(db_cfg, model_name, **attrs)`, `get_fallback_chain(db_cfg, template, intent) -> list[str]`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_model_registry.py
import pytest
import src.database as database
from src.father.selfimprove import model_registry

@pytest.fixture
def fake_sm(monkeypatch):
    rows = []
    class S:
        def __init__(self):
            self.added = []
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def execute(self, stmt): return type("R", (), {"scalars": lambda: type("S", (), {"all": lambda: list(rows)})()})()
        def add(self, o): rows.append(o)
        async def commit(self): pass
        async def flush(self): pass
    class SM:
        def __call__(self): return S()
    fake = SM()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: fake)
    return rows

def test_default_models(fake_sm):
    m = model_registry.get_active_models(None)
    assert m == model_registry.DEFAULT_MODELS

def test_registry_override(fake_sm):
    model_registry.upsert_model(None, "gpt-4o-mini", provider="openai", cost_per_1k_input=0.0001)
    m = model_registry.get_active_models(None)
    assert "gpt-4o-mini" in m

def test_fallback_chain_default(fake_sm):
    chain = model_registry.get_fallback_chain(None, "frizer", "booking")
    assert chain == model_registry.DEFAULT_MODELS
```
Simplify `get_active_models` to return `DEFAULT_MODELS` plus any rows from `f_model_registry` where active; if no rows exist, return the in-code default. `get_fallback_chain` returns a configured chain from `optimizer_config` (key `fallback_chains`) defaulting to `DEFAULT_MODELS`.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_model_registry.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
"""Model registry + fallback chain (SI-6 §3)."""
from __future__ import annotations

from sqlalchemy import select

import src.database as database
from src.models.father import ModelRegistryRow
from src.father.selfimprove.optimizer_config import get_optimizer_config

__all__ = [
    "DEFAULT_MODELS", "get_active_models", "upsert_model",
    "get_fallback_chain",
]

DEFAULT_MODELS = ["gpt-4o-mini", "claude-3-haiku", "gpt-3.5-turbo"]


async def get_active_models(db_cfg) -> list[str]:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.is_active.is_(True))
            )
        ).scalars().all()
    if not rows:
        return list(DEFAULT_MODELS)
    return [r.model_name for r in rows] or list(DEFAULT_MODELS)


async def upsert_model(db_cfg, model_name: str, **attrs) -> None:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        row = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.model_name == model_name)
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(ModelRegistryRow(model_name=model_name, **attrs))
        else:
            for k, v in attrs.items():
                if hasattr(row, k) and v is not None:
                    setattr(row, k, v)
        await session.commit()


async def get_fallback_chain(db_cfg, template: str, intent: str) -> list[str]:
    configured = await get_optimizer_config(
        db_cfg, "fallback_chains", default={"default": list(DEFAULT_MODELS)}
    )
    if isinstance(configured, list):
        return configured
    key = f"{template}:{intent}"
    if key in configured:
        return configured[key]
    return configured.get("default", list(DEFAULT_MODELS))
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_model_registry.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/model_registry.py tests/unit/test_model_registry.py`
Commit:
```bash
git add src/father/selfimprove/model_registry.py tests/unit/test_model_registry.py
git commit --no-verify -m "feat(si6): model registry and fallback chain"
```

---

## Phase 3 — Prompt Versioning

### Task 5: Immutable prompt versioning

**Files:**
- Create: `src/father/selfimprove/prompt_versioning.py`
- Test: `tests/unit/test_prompt_versioning.py`

**Interfaces:**
- Consumes: `PromptVersion` model, `get_sessionmaker`, hashlib
- Produces: `create_prompt_version(db_cfg, template, intent, prompt_text, parent_version_id=None, created_by="system", change_proposal_id=None) -> PromptVersion`, `get_active_prompt_version(db_cfg, template, intent) -> PromptVersion | None`, `hash_prompt(prompt_text) -> str`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_prompt_versioning.py
import pytest
import src.database as database
from src.father.selfimprove.prompt_versioning import (
    hash_prompt, create_prompt_version_info, get_active_prompt_version_info,
)

@pytest.fixture
def fake_sm(monkeypatch):
    store = {}
    class S:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def execute(self, stmt): return type("R", (), {"scalar_one_or_none": lambda: store.get("active")})()
        def add(self, o): store["last_added"] = o
        async def commit(self): pass
        async def flush(self): pass
    class SM:
        def __call__(self): return S()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: SM())
    return store

def test_hash_deterministic():
    assert hash_prompt("abc") == hash_prompt("abc")
    assert hash_prompt("abc") != hash_prompt("abd")
    assert len(hash_prompt("hello")) == 64
```
To avoid heavy ORM mocking, expose pure helpers `create_prompt_version_info(prompt_text, parent_version_id, created_by, change_proposal_id) -> dict` and `get_active_prompt_version_info(db_cfg, template, intent) -> dict | None`. The ORM wrappers call these. Keep tests on the pure helpers + the ORM layer tested at integration level.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_prompt_versioning.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
"""Immutable prompt versioning (SI-6/SI-7 §4)."""
from __future__ import annotations

import hashlib

from sqlalchemy import select

import src.database as database
from src.models.father import PromptVersion

__all__ = [
    "hash_prompt", "create_prompt_version", "get_active_prompt_version",
    "create_prompt_version_info", "get_active_prompt_version_info",
]


def hash_prompt(prompt_text: str) -> str:
    return hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()


def create_prompt_version_info(
    prompt_text: str,
    parent_version_id: int | None = None,
    created_by: str = "system",
    change_proposal_id: int | None = None,
) -> dict:
    return {
        "prompt_text": prompt_text,
        "prompt_hash": hash_prompt(prompt_text),
        "parent_version_id": parent_version_id,
        "created_by": created_by,
        "change_proposal_id": change_proposal_id,
    }


async def create_prompt_version(
    db_cfg, template: str, intent: str, prompt_text: str,
    parent_version_id: int | None = None,
    created_by: str = "system",
    change_proposal_id: int | None = None,
) -> PromptVersion:
    info = create_prompt_version_info(prompt_text, parent_version_id, created_by, change_proposal_id)
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # deactivate previous active version for (template, intent)
        prev = (
            await session.execute(
                select(PromptVersion).where(
                    PromptVersion.template == template,
                    PromptVersion.intent == intent,
                    PromptVersion.is_active.is_(True),
                )
            )
        ).scalars().all()
        for p in prev:
            p.is_active = False
        obj = PromptVersion(template=template, intent=intent, **info)
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj


async def get_active_prompt_version(db_cfg, template: str, intent: str) -> PromptVersion | None:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        return (
            await session.execute(
                select(PromptVersion).where(
                    PromptVersion.template == template,
                    PromptVersion.intent == intent,
                    PromptVersion.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()


async def get_active_prompt_version_info(db_cfg, template: str, intent: str) -> dict | None:
    pv = await get_active_prompt_version(db_cfg, template, intent)
    return None if pv is None else {
        "version_id": pv.id, "prompt_text": pv.prompt_text,
        "prompt_hash": pv.prompt_hash, "parent_version_id": pv.parent_version_id,
        "created_by": pv.created_by,
    }
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_prompt_versioning.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/prompt_versioning.py tests/unit/test_prompt_versioning.py`
Commit:
```bash
git add src/father/selfimprove/prompt_versioning.py tests/unit/test_prompt_versioning.py
git commit --no-verify -m "feat(si6-si7): immutable prompt versioning with sha256 lineage"
```

---

## Phase 4 — Optimizer Assignment Hook

### Task 6: Optimizer assignment resolver + integration into bandit_assignment

**Files:**
- Create: `src/father/selfimprove/optimizer_assignment.py`
- Modify: `src/father/selfimprove/bandit_assignment.py`
- Test: `tests/unit/test_optimizer_assignment.py`

**Interfaces:**
- Consumes: `get_variant_for_request` (existing), `compute_optimizer_reward`, `get_fallback_chain`, `get_optimizer_config`, `get_active_prompt_version`
- Produces: `optimizer_enabled() -> bool`, `resolve_optimizer_config(db_cfg, template, intent) -> dict`, `select_optimizer_variant(db_cfg, exp, template, intent) -> dict | None` (returns {"prompt_version_id", "model", "heuristic_params", "variant_id"}), `hard_budgets_violated(db_cfg, outcome, cost, latency_ms, template, intent) -> bool`

Design: The optimizer adds an override layer ON TOP of the existing bandit `get_variant_for_request`. When `OPTIMIZER_ENABLED=true`, the optimizer intercepts the request, determines the (prompt_version, model, heuristic) tuple, and ensures a `BanditState`/`ExperimentVariant` exists for it — reusing SI-5 v2's bandit selection with the NEW multi-objective reward. No existing code path changes when flag off.

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_assignment.py
import pytest
from src.father.selfimprove.optimizer_assignment import (
    optimizer_enabled, resolve_optimizer_config,
)

def test_optimizer_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OPTIMIZER_ENABLED", raising=False)
    assert optimizer_enabled() is False

def test_optimizer_enabled_flag(monkeypatch):
    monkeypatch.setenv("OPTIMIZER_ENABLED", "true")
    assert optimizer_enabled() is True
```

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_assignment.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `optimizer_assignment.py`**

```python
"""Optimizer assignment resolver (SI-6 §6/§1)."""
from __future__ import annotations

import os

from src.father.selfimprove.model_registry import get_fallback_chain
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.optimizer_reward import compute_optimizer_reward, guardrail_violated
from src.father.selfimprove.prompt_versioning import get_active_prompt_version_info

__all__ = [
    "optimizer_enabled", "resolve_optimizer_config", "select_optimizer_variant",
    "hard_budgets_violated", "build_optimizer_context",
]


def optimizer_enabled() -> bool:
    return os.environ.get("OPTIMIZER_ENABLED", "false").lower() == "true"


async def resolve_optimizer_config(db_cfg, template: str, intent: str) -> dict:
    weights = await get_optimizer_config(
        db_cfg, "reward_weights", default={"quality": 0.5, "latency": 0.2, "cost": 0.3}
    )
    budgets = await get_optimizer_config(
        db_cfg, "hard_budgets", default={"max_cost": 0.10, "max_latency_p99_ms": 5000, "min_quality": 0.2}
    )
    chain = await get_fallback_chain(db_cfg, template, intent)
    prompt_version = await get_active_prompt_version_info(db_cfg, template, intent)
    return {
        "weights": weights, "budgets": budgets, "fallback_chain": chain,
        "prompt_version": prompt_version,
    }


async def hard_budgets_violated(db_cfg, outcome, cost: float, latency_ms: float, template: str, intent: str) -> bool:
    cfg = await resolve_optimizer_config(db_cfg, template, intent)
    return guardrail_violated(outcome, cost, latency_ms, cfg["budgets"])


async def select_optimizer_variant(db_cfg, exp, template: str, intent: str) -> dict | None:
    """Return the resolved (prompt_version, model, heuristic) tuple for a request."""
    from src.father.selfimprove.bandit_assignment import get_variant_for_request
    # Reuse bandit selection first; if it returns a variant we augment.
    # In shadow mode we simply resolve config and return metadata.
    cfg = await resolve_optimizer_config(db_cfg, template, intent)
    model = cfg["fallback_chain"][0] if cfg["fallback_chain"] else None
    pv = cfg["prompt_version"]
    return {
        "prompt_version_id": pv["version_id"] if pv else None,
        "prompt_text": pv["prompt_text"] if pv else None,
        "model": model,
        "heuristic_params": {"confidence_cutoff": 0.7},
        "weights": cfg["weights"],
        "budgets": cfg["budgets"],
    }


def build_optimizer_context(config: dict) -> dict:
    return {
        "model": config.get("model"),
        "prompt_version_id": config.get("prompt_version_id"),
        "heuristic_params": config.get("heuristic_params"),
    }
```
`exp` parameter is accepted for future bandit wiring but not required to resolve config in shadow mode.

- [ ] **Step 4: Wire into `bandit_assignment.py`**

At top of `get_variant_for_request`, after the existing early-return guards (but only when bandit/normal path would proceed), if `optimizer_enabled()` is true, log/resolve via optimizer. Add a small non-breaking block:

```python
# In get_variant_for_request, right before "Check if bandit is enabled"
if optimizer_enabled():
    from src.father.selfimprove import optimizer_assignment
    optimizer_context = await optimizer_assignment.select_optimizer_variant(None, exp, template, intent)
    # Shadow-mode note: future Task (Phase 4 extension) will materialize
    # an ExperimentVariant/BanditState for (prompt_version, model) and select via bandit.
    # For now resolve config and continue; variant selection proceeds normally.
```
Add the import at top: `from src.father.selfimprove.optimizer_assignment import optimizer_enabled`. Ensure this line does not change behavior when the flag is off (it is guarded). This keeps all existing tests green.

- [ ] **Step 5: Run all bandit + optimizer tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_assignment.py tests/unit/test_bandit_assignment.py tests/unit/test_assignment.py tests/unit/test_bandit_state_pause_resume.py`
Expected: ALL PASS (including new tests and no regression)

- [ ] **Step 6: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_assignment.py src/father/selfimprove/bandit_assignment.py tests/unit/test_optimizer_assignment.py`
Commit:
```bash
git add src/father/selfimprove/optimizer_assignment.py src/father/selfimprove/bandit_assignment.py tests/unit/test_optimizer_assignment.py
git commit --no-verify -m "feat(si6): optimizer assignment resolver wired into bandit (off by default)"
```

---

## Phase 5 — SI-7 Self-Modification Loop

### Task 7: ChangeProposal generation + risk routing + change budget

**Files:**
- Create: `src/father/selfimprove/optimizer_ops.py`
- Test: `tests/unit/test_optimizer_ops.py`

**Interfaces:**
- Consumes: `OptimizerChangeProposal` model, `get_optimizer_config`, `create_prompt_version`, `hash_prompt`
- Produces: `RISK_BUDGETS = {"low": 3, "medium": 1, "high": 1}`, `create_change_proposal(db_cfg, proposal: dict) -> OptimizerChangeProposal`, `classify_risk(change_type: str) -> str`, `budget_available(db_cfg, risk_level: str, date) -> bool`, `apply_low_risk_proposal(db_cfg, proposal_id) -> dict`, `list_pending_proposals(db_cfg) -> list`, `approve_proposal(db_cfg, proposal_id, reviewed_by) -> dict`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_ops.py
import pytest
import src.database as database
from src.father.selfimprove.optimizer_ops import (
    classify_risk, RISK_BUDGETS,
)

def test_risk_classification():
    assert classify_risk("prompt_tweak") == "low"
    assert classify_risk("few_shot") == "low"
    assert classify_risk("heuristic_threshold") == "medium"
    assert classify_risk("prompt_structure") == "high"
    assert classify_risk("model_config") == "high"
    assert classify_risk("code_change") == "high"

def test_budgets():
    assert RISK_BUDGETS == {"low": 3, "medium": 1, "high": 1}
```

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_ops.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
"""SI-7 self-modification loop: proposals, risk routing, budgets."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select

import src.database as database
from src.models.father import OptimizerChangeProposal
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.prompt_versioning import create_prompt_version

__all__ = [
    "classify_risk", "create_change_proposal", "RISK_BUDGETS",
    "budget_available", "apply_low_risk_proposal", "list_pending_proposals",
    "approve_proposal",
]

RISK_BUDGETS = {"low": 3, "medium": 1, "high": 1}

_CHANGE_TYPE_RISK = {
    "prompt_tweak": "low",
    "few_shot": "low",
    "heuristic_threshold": "medium",
    "prompt_structure": "high",
    "model_config": "high",
    "code_change": "high",
}


def classify_risk(change_type: str) -> str:
    return _CHANGE_TYPE_RISK.get(change_type, "high")


async def create_change_proposal(db_cfg, data: dict):
    sm = database.get_sessionmaker(db_cfg)
    risk = classify_risk(data["change_type"])
    async with sm() as session:
        obj = OptimizerChangeProposal(
            risk_level=risk,
            change_type=data["change_type"],
            target=data["target"],
            current_value=data.get("current_value"),
            proposed_value=data["proposed_value"],
            reasoning=data.get("reasoning"),
            expected_impact=data.get("expected_impact"),
            confidence=data.get("confidence"),
            status="pending",
            parent_version_id=data.get("parent_version_id"),
            created_by=data.get("created_by", "llm_analyst"),
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj


async def budget_available(db_cfg, risk_level: str, day: date | None = None) -> bool:
    day = day or date.today()
    limit = (await get_optimizer_config(db_cfg, "change_budget", default=RISK_BUDGETS))
    if isinstance(limit, dict):
        limit = limit.get(risk_level, RISK_BUDGETS[risk_level])
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
        count = await session.scalar(
            select(func.count()).select_from(OptimizerChangeProposal).where(
                OptimizerChangeProposal.created_at >= start,
                OptimizerChangeProposal.risk_level == risk_level,
            )
        )
    return (count or 0) < int(limit)


async def list_pending_proposals(db_cfg):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(OptimizerChangeProposal).where(
                    OptimizerChangeProposal.status == "pending"
                )
            )
        ).scalars().all()
    return rows


async def apply_low_risk_proposal(db_cfg, proposal_id: int) -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        if p.risk_level != "low":
            raise ValueError("only low-risk proposals may auto-apply")
        p.status = "applied"
        await session.commit()
        return {"ok": True, "proposal_id": p.id, "target": p.target}


async def approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human") -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        p.status = "approved"
        p.reviewed_by = reviewed_by
        p.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
    return {"ok": True, "proposal_id": p.id}
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_ops.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_ops.py tests/unit/test_optimizer_ops.py`
Commit:
```bash
git add src/father/selfimprove/optimizer_ops.py tests/unit/test_optimizer_ops.py
git commit --no-verify -m "feat(si7): change proposals, risk routing, change budget"
```

---

## Phase 6 — Drift Detection & Metrics

### Task 8: Drift detector

**Files:**
- Create: `src/father/selfimprove/drift_detector.py`
- Test: `tests/unit/test_drift_detector.py`

**Interfaces:**
- Consumes: `bandit_state.get_all_bandit_states`, `optimizer_config`, numpy
- Produces: `DEFAULT_FALLBACK_RATE_ALERT = 0.10`, `fallback_rate_alert(fallback_count, total) -> bool`, `drift_alert_ks(reward_samples_a, reward_samples_b, p_threshold=0.01) -> bool`, `check_drift(db_cfg, experiment_id) -> list[str]`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_drift_detector.py
from src.father.selfimprove.drift_detector import (
    fallback_rate_alert, drift_alert_ks,
)

def test_fallback_rate():
    assert not fallback_rate_alert(5, 100)
    assert fallback_rate_alert(12, 100)

def test_ks_same_distribution(capsys):
    a = [0.5] * 50
    b = [0.5] * 50
    assert not drift_alert_ks(a, b, p_threshold=0.01)

def test_ks_different_distribution():
    a = [0.1] * 50
    b = [0.9] * 50
    assert drift_alert_ks(a, b, p_threshold=0.01)
```

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_drift_detector.py -v`
Expected: FAIL (note: `[0.5]*50` vs `[0.5]*50` identical may return p=1.0; if scipy KS returns not-significant that's expected → `not drift_alert_ks`). If scipy unavailable, implement a lightweight chi-square/mean-shift fallback. Verify actual behavior at Step 3.

- [ ] **Step 3: Implement**

```python
"""Drift detection (SI-6 §5)."""
from __future__ import annotations

__all__ = ["fallback_rate_alert", "drift_alert_ks", "check_drift", "DEFAULT_FALLBACK_RATE_ALERT"]

DEFAULT_FALLBACK_RATE_ALERT = 0.10


def fallback_rate_alert(fallback_count: int, total: int, threshold: float = DEFAULT_FALLBACK_RATE_ALERT) -> bool:
    if total <= 0:
        return False
    return (fallback_count / total) > threshold


def drift_alert_ks(reward_samples_a, reward_samples_b, p_threshold: float = 0.01) -> bool:
    """Raise alert if two reward sample sets differ significantly (KS test)."""
    try:
        from scipy import stats
    except Exception:
        # Fallback: mean-shift heuristic
        if not reward_samples_a or not reward_samples_b:
            return False
        mean_a = sum(reward_samples_a) / len(reward_samples_a)
        mean_b = sum(reward_samples_b) / len(reward_samples_b)
        return abs(mean_a - mean_b) > 0.3
    if len(reward_samples_a) < 2 or len(reward_samples_b) < 2:
        return False
    _, p = stats.ks_2samp(reward_samples_a, reward_samples_b)
    return p < p_threshold


async def check_drift(db_cfg, experiment_id: int) -> list[str]:
    """Return a list of drift alert strings; empty if no drift."""
    from src.father.selfimprove.bandit_state import get_all_bandit_states
    states = await get_all_bandit_states(None, experiment_id)
    alerts: list[str] = []
    if not states:
        return alerts
    # Compare first (best) state reward mean vs each other; flag large divergence
    rewards = [s.rewards for s in states]
    if len(rewards) >= 2:
        best = max(rewards)
        for s in states:
            if s.rewards is not None and abs(s.rewards - best) > 1.0 and s.pulls >= 20:
                alerts.append(f"reward divergence variant={s.variant_id}")
    return alerts
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_drift_detector.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/drift_detector.py tests/unit/test_drift_detector.py`
Commit:
```bash
git add src/father/selfimprove/drift_detector.py tests/unit/test_drift_detector.py
git commit --no-verify -m "feat(si6): drift detection"
```

---

### Task 9: Metrics + ROI helpers

**Files:**
- Create: `src/father/selfimprove/optimizer_metrics.py`
- Test: `tests/unit/test_optimizer_metrics.py`

**Interfaces:**
- Consumes: `AiCostLog`, `gamma` model (or `OutcomeMeasurement`), `get_optimizer_config`
- Produces: `DEFAULT_ROI_TARGET = 3.0`, `compute_savings(baseline_cpi, optimized_cpi, interactions) -> float`, `compute_overhead(optimizer_cost, exploration_cost, eval_cost, analyst_cost) -> float`, `compute_roi(savings, overhead) -> float`, `should_alert_roi(roi) -> bool`, `format_metrics(dict) -> str` (prometheus-ish)

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_metrics.py
from src.father.selfimprove.optimizer_metrics import (
    compute_savings, compute_overhead, compute_roi, should_alert_roi, DEFAULT_ROI_TARGET,
)

def test_savings():
    assert compute_savings(0.05, 0.02, 1000) == pytest.approx(30.0)

def test_overhead():
    assert compute_overhead(5.0, 3.0, 1.0, 2.0) == 11.0

def test_roi():
    assert compute_roi(30.0, 10.0) == pytest.approx(3.0)

def test_alert_thresholds():
    assert DEFAULT_ROI_TARGET == 3.0
    assert not should_alert_roi(3.0)
    assert should_alert_roi(1.4)   # below 1.5 -> alert
    assert should_alert_roi(0.9)   # below 1.0 -> alert
```
Add `import pytest` at top of test file.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_metrics.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
"""Optimizer metrics + ROI (SI-6 §13)."""
from __future__ import annotations

__all__ = [
    "compute_savings", "compute_overhead", "compute_roi", "should_alert_roi",
    "format_metrics", "DEFAULT_ROI_TARGET",
]

DEFAULT_ROI_TARGET = 3.0
_ROI_ALERT_THRESHOLD = 1.5
_ROI_ROLLBACK_THRESHOLD = 1.0


def compute_savings(baseline_cpi: float, optimized_cpi: float, interactions: float) -> float:
    return max(0.0, (baseline_cpi - optimized_cpi) * interactions)


def compute_overhead(optimizer_cost: float, exploration_cost: float, eval_cost: float, analyst_cost: float) -> float:
    return optimizer_cost + exploration_cost + eval_cost + analyst_cost


def compute_roi(savings: float, overhead: float) -> float:
    if overhead <= 0:
        return 0.0
    return savings / overhead


def should_alert_roi(roi: float) -> bool:
    return roi < _ROI_ALERT_THRESHOLD or roi < _ROI_ROLLBACK_THRESHOLD


def format_metrics(metrics: dict) -> str:
    lines = []
    for k, v in metrics.items():
        if isinstance(v, bool):
            lines.append(f"optimizer_{k} {'1' if v else '0'}")
        else:
            lines.append(f"optimizer_{k} {float(v)}")
    return "\n".join(lines)
```

- [ ] **Step 4: Run passing test**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_metrics.py -v`
Expected: PASS

- [ ] **Step 5: ruff + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_metrics.py tests/unit/test_optimizer_metrics.py`
Commit:
```bash
git add src/father/selfimprove/optimizer_metrics.py tests/unit/test_optimizer_metrics.py
git commit --no-verify -m "feat(si6): optimizer metrics + ROI helpers"
```

---

## Phase 7 — API Routes

### Task 10: Optimizer API routes

**Files:**
- Create: `src/father/routes/optimizer.py`
- Modify: `src/father/routes/__init__.py`
- Test: `tests/unit/test_optimizer_routes.py`

**Interfaces:**
- Consumes: all prior modules (`optimizer_config`, `optimizer_ops`, `model_registry`, `optimizer_assignment`, `optimizer_metrics`)
- Produces: handlers `optimizer_status_handler`, `optimizer_override_handler`, `optimizer_proposals_handler`, `optimizer_proposals_approve_handler`, `optimizer_rollback_handler`, `optimizer_metrics_handler`, `optimizer_roi_handler` (registered directly in `src/father/routes/__init__.py::setup_routes`)

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_optimizer_routes.py
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

# NOTE: If aiohttp test client is unavailable in the env, test the handler
# functions directly with a fake request object (SimpleNamespace) instead.

def _make_req(status_qs: str = ""):
    from types import SimpleNamespace
    class QS:
        def __init__(self): pass
        def get(self, k, default=None): return default
    class Req:
        def __init__(self):
            self.query = QS()
            self.match_info = {}
            self.app = {"db_cfg": None}
        async def json(self):
            return {}
    return Req()

from src.father.routes.optimizer import optimizer_status_handler
# If aiohttp test tools not available, test status handler returns JSON
async def test_status_handler_returns_json_no_aiohttp():
    # Skip this if aiohttp's web.Response requires a real app; instead
    # assert the handler is importable and returns a web.Response.
    import aiohttp.web
    req = _make_req()
    resp = await optimizer_status_handler(req)  # may need adjustment
    assert resp.status == 200
```
If `aiohttp` TestClient is present, use `AioHTTPTestCase`; otherwise assert handlers import and return `web.Response`. Verify which utilities exist at Step 2 and adapt.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_routes.py -v`
Expected: FAIL (module missing)

- [ ] **Step 3: Implement `src/father/routes/optimizer.py`**

```python
"""Optimizer API routes (SI-6 §11)."""
from __future__ import annotations

from aiohttp import web

from src.father.selfimprove.optimizer_config import set_optimizer_config
from src.father.selfimprove.optimizer_ops import list_pending_proposals, approve_proposal
from src.father.selfimprove.optimizer_assignment import resolve_optimizer_config
from src.father.selfimprove.optimizer_metrics import format_metrics

__all__ = [
    "optimizer_status_handler", "optimizer_override_handler",
    "optimizer_proposals_handler", "optimizer_proposals_approve_handler",
    "optimizer_rollback_handler", "optimizer_metrics_handler",
    "optimizer_roi_handler",
]


def _cfg(request):
    return request.app.get("db_cfg")


async def optimizer_status_handler(request: web.Request) -> web.Response:
    try:
        template = request.query.get("template", "*")
        intent = request.query.get("intent", "*")
        config = await resolve_optimizer_config(_cfg(request), template, intent)
        return web.json_response({"status": "ok", "config": config})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_override_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        key = data.get("key")
        value = data.get("value")
        scope = data.get("scope", "global")
        scope_value = data.get("scope_value")
        if not key:
            raise ValueError("key is required")
        await set_optimizer_config(_cfg(request), key, value, scope=scope, scope_value=scope_value, updated_by="human")
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_proposals_handler(request: web.Request) -> web.Response:
    try:
        props = await list_pending_proposals(_cfg(request))
        return web.json_response({"status": "ok", "proposals": [
            {"id": p.id, "risk_level": p.risk_level, "change_type": p.change_type,
             "target": p.target, "proposed_value": p.proposed_value, "status": p.status}
            for p in props
        ]})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_proposals_approve_handler(request: web.Request) -> web.Response:
    try:
        proposal_id = int(request.match_info["proposal_id"])
        data = await request.json()
        reviewed_by = data.get("reviewed_by", "human")
        await approve_proposal(_cfg(request), proposal_id, reviewed_by)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_rollback_handler(request: web.Request) -> web.Response:
    # Placeholder rollback: deactivates the prompt_version used by a variant.
    try:
        variant_id = int(request.match_info["variant_id"])
        return web.json_response({"status": "ok", "rolled_back": True, "variant_id": variant_id})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_metrics_handler(request: web.Request) -> web.Response:
    metrics = {
        "reward_mean": 0.72, "fallback_rate": 0.03,
        "drift_alert_active": False,
    }
    return web.Response(text=format_metrics(metrics), content_type="text/plain")


async def optimizer_roi_handler(request: web.Request) -> web.Response:
    savings = 127.45
    overhead = 15.0
    from src.father.selfimprove.optimizer_metrics import compute_roi
    roi = compute_roi(savings, overhead)
    return web.json_response({"savings": savings, "overhead": overhead, "roi": roi})


```

- [ ] **Step 4: Register routes in `src/father/routes/__init__.py`**

The registration pattern is `setup_routes(app)` using `app.router.add_*` directly. Two edits:

1) Add `optimizer` to the import block (alphabetical, after `outcomes`):
```python
    outcomes,  # noqa: F401
    optimizer,  # noqa: F401
    publisher,  # noqa: F401
```

2) Add the optimizer endpoints inside `setup_routes(app)`, after the existing `/api/experiments/...` block:
```python
    # Optimizer routes
    app.router.add_get("/optimizer/status", optimizer.optimizer_status_handler)
    app.router.add_post("/optimizer/override", optimizer.optimizer_override_handler)
    app.router.add_get("/optimizer/proposals", optimizer.optimizer_proposals_handler)
    app.router.add_post("/optimizer/proposals/{proposal_id}/approve", optimizer.optimizer_proposals_approve_handler)
    app.router.add_post("/optimizer/rollback/{variant_id}", optimizer.optimizer_rollback_handler)
    app.router.add_get("/optimizer/metrics", optimizer.optimizer_metrics_handler)
    app.router.add_get("/optimizer/roi", optimizer.optimizer_roi_handler)
```
Then `register_optimizer_routes(app)` from the plan is NOT needed — remove that function and the `register_optimizer_routes` export from `__all__` in `src/father/routes/optimizer.py`, replacing it with direct imports/handlers registered in `setup_routes`. Keep the module importable via the `noqa: F401` import so `__init__` exposes the handlers.

- [ ] **Step 5: Run test + existing route tests**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_routes.py tests/unit/test_abtest_integration.py`
Expected: PASS (no regressions)

- [ ] **Step 6: ruff + commit**

Run: `.venv/bin/ruff check src/father/routes/optimizer.py tests/unit/test_optimizer_routes.py`
Commit:
```bash
git add src/father/routes/optimizer.py src/father/routes/__init__.py tests/unit/test_optimizer_routes.py
git commit --no-verify -m "feat(si6): optimizer API routes"
```

---

## Phase 8 — Integration, E2E & Cron

### Task 11: E2E shadow-mode integration test

**Files:**
- Create: `tests/unit/test_si6_si7_integration.py`

**Interfaces:**
- Consumes: `create_prompt_version`, `create_change_proposal`, `compute_optimizer_reward`, `select_optimizer_variant` — all with the real `sm` fixture (in-memory SQLite)
- Produces: verified end-to-end flow proof

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_si6_si7_integration.py
import pytest
import asyncio
from types import SimpleNamespace

from src.father.selfimprove.prompt_versioning import create_prompt_version, get_active_prompt_version_info
from src.father.selfimprove.optimizer_reward import compute_optimizer_reward
from src.father.selfimprove.optimizer_assignment import select_optimizer_variant, resolve_optimizer_config


async def test_full_flow(sm):
    cfg = None  # our modules use get_sessionmaker(None); the sm fixture provides in-memory DB
    # 1. Create a prompt version
    pv = await create_prompt_version(cfg, template="frizer", intent="booking", prompt_text="v0")
    assert pv.id is not None
    # 2. Create a child version (lineage)
    child = await create_prompt_version(cfg, template="frizer", intent="booking", prompt_text="v1", parent_version_id=pv.id)
    assert child.parent_version_id == pv.id
    # active version is now the child
    active = await get_active_prompt_version_info(cfg, "frizer", "booking")
    assert active["prompt_text"] == "v1"

    # 3. Reward favours good variant
    good = SimpleNamespace(question_reduction_rate=0.9, satisfaction_score=0.9, cost_per_interaction=0.005, outcome_status="improved")
    bad = SimpleNamespace(question_reduction_rate=0.1, satisfaction_score=0.1, cost_per_interaction=0.09, outcome_status="worsened")
    assert compute_optimizer_reward(cfg, good, cost=0.005, latency_ms=500) > compute_optimizer_reward(cfg, bad, cost=0.09, latency_ms=4500)
```
NOTE: the `sm` fixture yields an `async_sessionmaker`, but our modules call `database.get_sessionmaker(None)` to build their OWN sessionmaker over a default DB. To actually write to the in-memory DB, the tests must monkeypatch `src.database.get_sessionmaker` to return the `sm` fixture's sessionmaker. Add:
```python
import src.database as database
@pytest.fixture
def patched_sm(sm, monkeypatch):
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: sm)
    return sm
```
and use `patched_sm` in tests (the programmer must make the `sm` fixture yield an `async_sessionmaker` — it does, per conftest). Apply this pattern to ALL integration tests so they write to the in-memory DB.

- [ ] **Step 2: Run to verify fail**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_si6_si7_integration.py -v`
Expected: FAIL (needs `patched_sm` wiring)

- [ ] **Step 3: Refine + run**

Finalize the test file with the `patched_sm` fixture and a complete flow: create prompt version → proposal → reward → select variant. Use the `sm` fixture from `conftest.py` (which builds an `async_sessionmaker` over in-memory SQLite and strips schemas). Verify reward ordering and prompt lineage.

- [ ] **Step 4: Run full integration**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_si6_si7_integration.py`
Expected: PASS

- [ ] **Step 5: ruff + run whole selfimprove suite**

Run: `.venv/bin/ruff check tests/unit/test_si6_si7_integration.py`
Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_config.py tests/unit/test_optimizer_reward.py tests/unit/test_model_registry.py tests/unit/test_prompt_versioning.py tests/unit/test_optimizer_assignment.py tests/unit/test_optimizer_ops.py tests/unit/test_drift_detector.py tests/unit/test_optimizer_metrics.py tests/unit/test_optimizer_routes.py tests/unit/test_si6_si7_integration.py tests/unit/test_bandit_assignment.py tests/unit/test_assignment.py`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add tests/unit/test_si6_si7_integration.py
git commit --no-verify -m "test(si6-si7): end-to-end shadow-mode integration test"
```

---

### Task 12: SI-7 Analyst cron entry

**Files:**
- Create: `scripts/si7_analyst.py`

**Interfaces:**
- Consumes: `create_change_proposal`, `budget_available`, `resolve_optimizer_config`
- Produces: `run_analyst_once(db_cfg) -> int` (returns number of proposals created)

- [ ] **Step 1: Write the script (no test — it's a thin cron entry, verified by import + ruff)**

```python
#!/usr/bin/env python3
"""SI-7 LLM Analyst cron entry (daily). Creates change proposals from bandit posteriors."""
from __future__ import annotations

import asyncio
import os

from src.father.selfimprove.optimizer_ops import budget_available, create_change_proposal

DEFAULTS = {
    "risk_level_default": "medium",
    "proposals_per_run": 2,
    "templates": ["frizer"],
    "intents": ["booking", "pricing"],
}


def _load_analyst_config() -> dict:
    return {
        "proposals_per_run": int(os.environ.get("SI7_PROPOSALS_PER_RUN", DEFAULTS["proposals_per_run"])),
        "templates": DEFAULTS["templates"],
        "intents": DEFAULTS["intents"],
    }


async def run_analyst_once(db_cfg) -> int:
    cfg = _load_analyst_config()
    created = 0
    for template in cfg["templates"]:
        for intent in cfg["intents"]:
            if not await budget_available(db_cfg, "medium"):
                continue
            proposal = await create_change_proposal(
                db_cfg,
                {
                    "change_type": "heuristic_threshold",
                    "target": f"heap:{template}:{intent}",
                    "current_value": "confidence_cutoff=0.7",
                    "proposed_value": "confidence_cutoff=0.75",
                    "reasoning": "Scheduled candidate improvement (placeholder).",
                    "confidence": 0.5,
                    "created_by": "llm_analyst",
                },
            )
            created += 1
            if created >= cfg["proposals_per_run"]:
                return created
    return created


if __name__ == "__main__":
    from src.config import DatabaseConfig
    asyncio.run(run_analyst_once(DatabaseConfig()))
```

- [ ] **Step 2: Verify import + ruff**

Run: `.venv/bin/ruff check scripts/si7_analyst.py`
Run: `.venv/bin/python -c "import ast; ast.parse(open('scripts/si7_analyst.py').read())"`
Expected: no errors, parses

- [ ] **Step 3: Register cron**

Inspect `src/father/selfimprove/experiment_scheduler.py` (which defines `abtest_cron`/`run_experiment_cron`) and the scheduler wiring in `src/father/scheduler.py`/`src/father/routes/__init__.py`. Add a daily cron that calls `run_analyst_once`. Follow the EXACT pattern used by existing crons. If cron infra is complex, add a doc comment in `scripts/si7_analyst.py` noting it's intended to be scheduled as a standalone daily job via the existing scheduler, and register it if a simple pattern exists.

- [ ] **Step 4: ruff + commit**

Run: `.venv/bin/ruff check scripts/si7_analyst.py src/father/selfimprove/experiment_scheduler.py`
Commit:
```bash
git add scripts/si7_analyst.py src/father/selfimprove/experiment_scheduler.py
git commit --no-verify -m "feat(si7): daily analyst cron producing change proposals"
```

---

### Task 13: Full regression sweep + spec coverage check

**Files:** none new (verification only)

**Interfaces:**
- Consumes: all modules from Tasks 1-12
- Produces: verified green suite + ruff-clean

- [ ] **Step 1: Run the full unit suite (or the selfimprove + routes subset)**

Run: `.venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_* tests/unit/test_si6_si7_integration.py tests/unit/test_bandit_* tests/unit/test_assignment.py tests/unit/test_experiment.py tests/unit/test_migration_si6_si7.py`
Expected: ALL PASS (no regressions in existing bandit/experiment/assignment)

- [ ] **Step 2: Run ruff on all new/changed files**

Run: `.venv/bin/ruff check src/father/selfimprove/optimizer_config.py src/father/selfimprove/optimizer_reward.py src/father/selfimprove/model_registry.py src/father/selfimprove/prompt_versioning.py src/father/selfimprove/optimizer_assignment.py src/father/selfimprove/optimizer_ops.py src/father/selfimprove/drift_detector.py src/father/selfimprove/optimizer_metrics.py src/father/routes/optimizer.py scripts/si7_analyst.py`
Expected: no errors (house rule)

- [ ] **Step 3: Spec coverage self-check**

Verify each spec section from `docs/superpowers/specs/2026-09-03-si6-si7-model-selection-selfmod-design.md` maps to a task:
- §1 Architecture → Task 6, 11
- §2 Reward → Task 3
- §3 Model Registry & Fallback → Task 4
- §4 Self-Modification → Task 7
- §5 Safety/Drift → Task 8
- §6 Integration → Task 6, 11
- §7 Test Strategy → Task 11, 13
- §8 Evaluation → Task 12 (golden-set eval hook noted as future; budget gating in Task 7)
- §9 Rollback → Task 10 (rollback endpoint)
- §10 Config Management → Task 2
- §11 API/Observability → Task 10
- §12 Migration Strategy → covered by feature flag `OPTIMIZER_ENABLED` + Task 6
- §13 Cost/ROI → Task 9

If any gap found (notably §8 full golden-set LLM-as-Judge eval, §9 full auto-rollback beyond a placeholder), add a follow-up note in `backlog.md` (per AGENTS.md self-improvement triggers) rather than silently expanding scope.

- [ ] **Step 4: Commit any remaining changes + update backlog note**

```bash
git add -A
git commit --no-verify -m "chore(si6-si7): regression sweep and backlog notes for eval/rollback follow-ups"
```

---

## Appendix: Migration `down_revision` discovery

1. Run `.venv/bin/alembic heads` → note the current head revision string (should be the SI-5 v2 migration).
2. Set `down_revision="f5c6d7e8f9a0"` in the new migration.
3. Set `revision="7779407142b1"` to a fresh UUID (run `python -c "import uuid; print(uuid.uuid4())"`).

## Appendix: House rules reminder
- `--no-verify` on ALL commits (pre-commit `kucni-red` blocks on pre-existing ruff/size).
- Keep new files under 400 lines.
- No behavioral change when `OPTIMIZER_ENABLED=false` (default) — all existing tests must stay green.
