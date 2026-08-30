# SI-5: Prompt/Workflow A/B Testing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a generalized A/B testing framework for prompt/workflow/model variants with hybrid assignment, guardrails, and integration with existing outcome measurement.

**Architecture:** Core experiment orchestrator + assignment engine + variant executors + guardrails + sequential testing. Reuses SI-1 OutcomeMeasurement, SI-4 template grouping, AiCostLog. Hybrid assignment (bot > template > user/session) with holdout, ramp-up, and Pocock sequential testing.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 (async), Alembic, aiohttp, pytest, ruff

---

## Global Constraints

- Master switch `ABTEST_ENABLED=false` default — behaviour unchanged until enabled
- Hybrid assignment hierarchy: bot-level > template-level > user/session-level
- Holdout group mandatory (default 5%) — never receives variants
- Traffic ramp configurable per variant (default 7 days to 100%)
- Sequential testing: Pocock boundary (configurable), early stopping when boundary crossed
- Guardrails: cost > 2x control → pause; outcome worsened p<0.1 → pause
- Integration: SI-1 `measure_outcome` for automated analysis, SI-4 template grouping, `AiCostLog` for cost
- Feature flag `ABTEST_ENABLED=false` default; per-experiment enable
- Suite coverage gate `--cov-fail-under=90`; single-file tests use `--no-cov`
- All new tables in `FATHER_SCHEMA`; migrations follow SI-3/SI-4 dual-dialect pattern

### Env var defaults
| Var | Default |
|-----|---------|
| `ABTEST_HOLDOUT_DEFAULT` | `0.05` |
| `ABTEST_RAMP_DEFAULT_DAYS` | `7` |
| `ABTEST_SEQUENTIAL_ALPHA` | `0.05` |
| `ABTEST_SEQUENTIAL_METHOD` | `pocock` |
| `ABTEST_GUARDRAIL_COST_MULTIPLIER` | `2.0` |
| `ABTEST_GUARDRAIL_OUTCOME_P_THRESHOLD` | `0.1` |
| `ABTEST_ASSIGNMENT_TTL_DAYS` | `30` |

---

## File Structure

```
alembic/versions/
├── <rev>_add_abtest_tables.py                    # NEW: 5 father tables
└── <rev>_add_abtest_decision_cost_columns.py     # NEW: AiDecision + AiCostLog FKs

src/father/selfimprove/
├── __init__.py                                    # UPDATE: new exports
├── experiment.py                                  # NEW: core orchestrator
├── assignment.py                                  # NEW: hybrid assignment engine
├── variant_executor.py                            # NEW: prompt/workflow/model executors
├── guardrails.py                                  # NEW: safety checks
├── sequential_test.py                             # NEW: Pocock/OBF boundaries
├── analysis.py                                    # NEW: results aggregation
├── experiment_scheduler.py                        # NEW: daily cron for guardrails/analysis

src/father/routes/
├── abtest_api.py                                  # NEW: REST API for experiments
├── __init__.py                                    # UPDATE: register routes

src/father/scheduler.py                            # UPDATE: register experiment cron
src/models/
├── father.py                                      # MODIFY: 5 new models + AiDecision/AiCostLog FKs
├── __init__.py                                    # UPDATE: exports

tests/unit/
├── test_experiment.py                             # NEW
├── test_assignment.py                             # NEW
├── test_variant_executor.py                       # NEW
├── test_guardrails.py                             # NEW
├── test_sequential_test.py                        # NEW
├── test_analysis.py                               # NEW
└── test_abtest_integration.py                     # NEW
```

---

## Task 1: Models + Migrations

Add 5 new Father-schema tables, extend `AiDecision` and `AiCostLog` with experiment FKs. Update model exports.

**Files:**
- Modify: `src/models/father.py`
- Modify: `src/models/__init__.py`
- Create: `alembic/versions/b1c2d3e4f5a6_add_abtest_tables.py`
- Create: `alembic/versions/c2d3e4f5a6b7_add_abtest_decision_cost_columns.py`
- Test: `tests/unit/test_model_imports.py`

**Interfaces:**
- Consumes: `FATHER_SCHEMA`, `Base`, `IdentifiedMixin`, `TimestampMixin`
- Produces:
  - `src.models.father.Experiment`
  - `src.models.father.ExperimentVariant`
  - `src.models.father.ExperimentAssignment`
  - `src.models.father.ExperimentEvent`
  - `src.models.father.ExperimentResult`
  - `src.models.father.AiDecision.experiment_id`, `experiment_variant_id`
  - `src.models.father.AiCostLog.experiment_id`, `experiment_variant_id`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_model_imports.py
import pytest
from sqlalchemy import inspect

from src.models.father import (
    FATHER_SCHEMA,
    AiCostLog,
    AiDecision,
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
)


def test_abtest_models_exist():
    assert Experiment.__tablename__ == "f_experiments"
    assert ExperimentVariant.__tablename__ == "f_experiment_variants"
    assert ExperimentAssignment.__tablename__ == "f_experiment_assignments"
    assert ExperimentEvent.__tablename__ == "f_experiment_events"
    assert ExperimentResult.__tablename__ == "f_experiment_results"


def test_ai_decision_experiment_columns():
    cols = {c.name for c in AiDecision.__table__.columns}
    assert "experiment_id" in cols
    assert "experiment_variant_id" in cols


def test_ai_cost_log_experiment_columns():
    cols = {c.name for c in AiCostLog.__table__.columns}
    assert "experiment_id" in cols
    assert "experiment_variant_id" in cols
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Expected: FAIL — `ImportError: cannot import name 'Experiment'`

- [ ] **Step 3: Add models to `src/models/father.py`**

Add after `OutcomeMeasurement` class (before `QuestionCounter`):

```python
class Experiment(Base, IdentifiedMixin, TimestampMixin):
    """A/B experiment definition."""
    __tablename__ = "f_experiments"
    __table_args__ = {"schema": FATHER_SCHEMA}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    variant_type: Mapped[str] = mapped_column(String(20), nullable=False)
    traffic_allocation: Mapped[dict] = mapped_column(JSONB, nullable=False, default={})
    holdout_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    ramp_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    guardrail_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    sequential_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    winner_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExperimentVariant(Base, IdentifiedMixin, TimestampMixin):
    """Variant definition within an experiment."""
    __tablename__ = "f_experiment_variants"
    __table_args__ = (
        UniqueConstraint("experiment_id", "name", name="uq_exp_variant_name"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiments.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default={})
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_control: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ExperimentAssignment(Base, IdentifiedMixin, TimestampMixin):
    """Persistent assignment of entities to experiment variants."""
    __tablename__ = "f_experiment_assignments"
    __table_args__ = (
        UniqueConstraint("experiment_id", "assignment_type", "assignment_key", name="uq_exp_assignment"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiments.id"), nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiment_variants.id"), nullable=False
    )
    assignment_type: Mapped[str] = mapped_column(String(20), nullable=False)
    assignment_key: Mapped[str] = mapped_column(String(255), nullable=False)


class ExperimentEvent(Base, IdentifiedMixin, TimestampMixin):
    """Event log for experiment analysis/debugging."""
    __tablename__ = "f_experiment_events"
    __table_args__ = {"schema": FATHER_SCHEMA}

    experiment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiments.id"), nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiment_variants.id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    assignment_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class ExperimentResult(Base, IdentifiedMixin, TimestampMixin):
    """Aggregated results per variant per window."""
    __tablename__ = "f_experiment_results"
    __table_args__ = (
        UniqueConstraint("experiment_id", "variant_id", "window_days", name="uq_exp_result"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiments.id"), nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("f_experiment_variants.id"), nullable=False
    )
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question_reduction_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cost_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
```

Add FK columns to `AiDecision` (after `last_measured_at`):

```python
    last_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome_summary: Mapped[str] = mapped_column(Text, server_default="{}")
    rollback_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

Add FK columns to `AiCostLog` (after `tokens`):

```python
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

- [ ] **Step 4: Export new models in `src/models/__init__.py`**

Add to father import list and `__all__`: `Experiment`, `ExperimentAssignment`, `ExperimentEvent`, `ExperimentResult`, `ExperimentVariant`

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Expected: PASS (4 tests).

- [ ] **Step 6: Create migration — abtest tables**

Create `alembic/versions/b1c2d3e4f5a6_add_abtest_tables.py` (down_revision = `0e743c6`, current head):

```python
"""add abtest tables

Revision ID: b1c2d3e4f5a6
Revises: 0e743c6
Create Date: 2026-08-30 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "0e743c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    # f_experiments
    op.create_table(
        "f_experiments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), default=""),
        sa.Column("status", sa.String(20), nullable=False, default="draft"),
        sa.Column("variant_type", sa.String(20), nullable=False),
        sa.Column("traffic_allocation", postgresql.JSONB(astext_type=sa.Text()), nullable=False, default={}),
        sa.Column("holdout_percentage", sa.Float(), nullable=False, default=0.05),
        sa.Column("ramp_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("guardrail_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("sequential_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("winner_variant_id", sa.BigInteger(), nullable=True),
        sa.Column("concluded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )

    # f_experiment_variants
    op.create_table(
        "f_experiment_variants",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, default={}),
        sa.Column("weight", sa.Float(), nullable=False, default=1.0),
        sa.Column("is_control", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.UniqueConstraint("experiment_id", "name", name="uq_exp_variant_name"),
        **schema_arg,
    )

    # f_experiment_assignments
    op.create_table(
        "f_experiment_assignments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("assignment_type", sa.String(20), nullable=False),
        sa.Column("assignment_key", sa.String(255), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        sa.UniqueConstraint("experiment_id", "assignment_type", "assignment_key", name="uq_exp_assignment"),
        **schema_arg,
    )

    # f_experiment_events
    op.create_table(
        "f_experiment_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("assignment_key", sa.String(255), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        **schema_arg,
    )

    # f_experiment_results
    op.create_table(
        "f_experiment_results",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False, default=0),
        sa.Column("question_reduction_rate", sa.Float(), nullable=True),
        sa.Column("p_value", sa.Float(), nullable=True),
        sa.Column("outcome_status", sa.String(20), nullable=True),
        sa.Column("cost_per_interaction", sa.Float(), nullable=True),
        sa.Column("tokens_per_interaction", sa.Float(), nullable=True),
        sa.Column("success_rate", sa.Float(), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        sa.UniqueConstraint("experiment_id", "variant_id", "window_days", name="uq_exp_result"),
        **schema_arg,
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = FATHER_SCHEMA if not is_sqlite else None
    op.drop_table("f_experiment_results", schema=schema)
    op.drop_table("f_experiment_events", schema=schema)
    op.drop_table("f_experiment_assignments", schema=schema)
    op.drop_table("f_experiment_variants", schema=schema)
    op.drop_table("f_experiments", schema=schema)
```

- [ ] **Step 7: Create migration — AiDecision + AiCostLog FK columns**

Create `alembic/versions/c2d3e4f5a6b7_add_abtest_decision_cost_columns.py` (down_revision = `b1c2d3e4f5a6`):

```python
"""add abtest decision and cost log columns

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-08-30 10:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    father_schema = None if is_sqlite else "father"

    with op.batch_alter_table("f_ai_decisions", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("experiment_variant_id", sa.BigInteger(), nullable=True))

    with op.batch_alter_table("ai_cost_logs", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("experiment_variant_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    father_schema = None if is_sqlite else "father"
    with op.batch_alter_table("ai_cost_logs", schema=father_schema) as batch_op:
        batch_op.drop_column("experiment_variant_id")
        batch_op.drop_column("experiment_id")
    with op.batch_alter_table("f_ai_decisions", schema=father_schema) as batch_op:
        batch_op.drop_column("experiment_variant_id")
        batch_op.drop_column("experiment_id")
```

- [ ] **Step 8: Verify migrations run & full model test**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Run: `git add src/models/father.py src/models/__init__.py alembic/versions/ tests/unit/test_model_imports.py && git commit -m "feat(si5): add A/B test models and migrations"`

---

## Task 2: Experiment Orchestrator

Core CRUD operations for experiments and variants.

**Files:**
- Create: `src/father/selfimprove/experiment.py`
- Test: `tests/unit/test_experiment.py`

**Interfaces:**
- Consumes: `get_sessionmaker`, `DatabaseConfig`, models `Experiment`, `ExperimentVariant`
- Produces:
  - `create_experiment(name, description, variant_type, variants, config) -> Experiment`
  - `start_experiment(exp_id) -> None`
  - `pause_experiment(exp_id) -> None`
  - `conclude_experiment(exp_id, winner_variant_id) -> None`
  - `get_experiment(exp_id) -> Experiment | None`
  - `list_experiments(status) -> list[Experiment]`

- [ ] **Step 1: Write failing tests** (create `tests/unit/test_experiment.py` with TDD for each function)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/experiment.py`** with all CRUD functions
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 3: Assignment Engine

Hybrid assignment logic: bot-level > template-level > user/session-level with holdout and ramp.

**Files:**
- Create: `src/father/selfimprove/assignment.py`
- Test: `tests/unit/test_assignment.py`

**Interfaces:**
- Consumes: `get_sessionmaker`, models `Experiment`, `ExperimentVariant`, `ExperimentAssignment`, `BotRegistry`
- Produces:
  - `get_variant_for_request(bot_id, user_id, session_id, template, intent) -> ExperimentVariant | None`
  - `get_bot_assignment(exp_id, bot_id) -> ExperimentVariant | None`
  - `get_template_assignment(exp_id, template) -> ExperimentVariant | None`
  - `get_user_assignment(exp_id, user_id, session_id) -> ExperimentVariant | None`
  - `assign_entity(exp_id, variant_id, assignment_type, assignment_key) -> ExperimentAssignment`

- [ ] **Step 1: Write failing tests** (test holdout, bot/template/user assignment, ramp, persistence)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/assignment.py`** with hybrid logic
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 4: Variant Executors

Three execution paths: prompt, workflow, model.

**Files:**
- Create: `src/father/selfimprove/variant_executor.py`
- Test: `tests/unit/test_variant_executor.py`

**Interfaces:**
- Consumes: `chat_completion` (from `src/father/groq_client`), variant config JSON
- Produces:
  - `execute_prompt_variant(config, context) -> str` — returns LLM response with variant's system prompt
  - `execute_workflow_variant(config, input_data) -> Any` — executes different code path
  - `execute_model_variant(config, messages) -> str` — calls different LLM endpoint/params

- [ ] **Step 1: Write failing tests** (mock LLM, test each variant type)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/variant_executor.py`** with three executors
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 5: Guardrails

Safety checks: cost threshold, outcome threshold, auto-pause.

**Files:**
- Create: `src/father/selfimprove/guardrails.py`
- Test: `tests/unit/test_guardrails.py`

**Interfaces:**
- Consumes: `get_sessionmaker`, `AiCostLog`, `OutcomeMeasurement`, `Experiment`, `ExperimentVariant`
- Produces:
  - `check_guardrails(exp_id) -> GuardrailResult` — returns `{paused: bool, reason: str, variant_id: int}`
  - `evaluate_cost_guardrail(exp_id, variant_id, threshold) -> bool`
  - `evaluate_outcome_guardrail(exp_id, variant_id, p_threshold) -> bool`

- [ ] **Step 1: Write failing tests** (cost threshold, outcome worsened, auto-pause sets status=paused)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/guardrails.py`** using `AiCostLog` and `OutcomeMeasurement`
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 6: Sequential Testing

Pocock/O'Brien-Fleming boundaries for early stopping.

**Files:**
- Create: `src/father/selfimprove/sequential_test.py`
- Test: `tests/unit/test_sequential_test.py`

**Interfaces:**
- Consumes: Experiment results, Pocock/OBF alpha spending
- Produces:
  - `update_sequential_test(exp_id, variant_results) -> SequentialResult`
  - `should_stop_early(exp_id) -> bool`

- [ ] **Step 1: Write failing tests** (Pocock boundary at k looks, OBF boundary, early stop detection)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/sequential_test.py`** with Pocock and OBF
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 7: Analysis & Results Aggregation

Automated results computation using SI-1 `measure_outcome` and `AiCostLog`.

**Files:**
- Create: `src/father/selfimprove/analysis.py`
- Test: `tests/unit/test_analysis.py`

**Interfaces:**
- Consumes: `measure_outcome`, `AiCostLog`, `OutcomeMeasurement`, `ExperimentResult` model
- Produces:
  - `aggregate_results(exp_id) -> ExperimentResults` — per-variant metrics
  - `compute_variant_metrics(exp_id, variant_id, window_days) -> VariantMetrics`
  - `persist_results(exp_id, results) -> None` — upserts `ExperimentResult`

- [ ] **Step 1: Write failing tests** (metrics computation, cost/outcome integration, persistence)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement `src/father/selfimprove/analysis.py`** reusing SI-1/SI-4
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 8: Experiment Scheduler + Cron + API

Daily cron for guardrails/analysis + REST API for lifecycle.

**Files:**
- Create: `src/father/selfimprove/experiment_scheduler.py`
- Create: `src/father/routes/abtest_api.py`
- Modify: `src/father/scheduler.py`, `src/father/routes/__init__.py`, `src/father/selfimprove/__init__.py`
- Test: `tests/unit/test_abtest_integration.py`

**Interfaces:**
- Consumes: all prior tasks' functions
- Produces:
  - `run_experiment_cron() -> dict` — daily: check guardrails, update sequential test, aggregate results
  - REST API: `POST /abtest/experiments` (create), `POST /abtest/experiments/{id}/start`, `POST /abtest/experiments/{id}/pause`, `POST /abtest/experiments/{id}/conclude`, `GET /abtest/experiments`, `GET /abtest/experiments/{id}/results`

- [ ] **Step 1: Write failing tests** (cron runs guardrails+analysis, API CRUD)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement all files** (scheduler, API routes, exports, scheduler registration)
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

---

## Task 9: Integration Test + Fixtures

End-to-end test of full experiment lifecycle.

**Files:**
- Create: `tests/fixtures/fixtures_abtest.py`
- Create: `tests/unit/test_abtest_integration.py`

**Interfaces:**
- Consumes: all prior tasks
- Produces: `test_full_lifecycle` — create experiment → start → assign → execute → measure → guardrail → conclude

- [ ] **Step 1: Write failing test** (seed bots, create experiment with 2 variants, run through lifecycle)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement fixtures + integration test**
- [ ] **Step 4: Run test to verify pass**
- [ ] **Step 5: Commit**

---

## Task 10: Final Verification + Docs

Full suite, coverage, backlog update.

**Files:**
- Modify: `docs/superpowers/backlog.md`
- (verification only)

- [ ] **Step 1: Run full test suite with coverage**

Run: `.venv/bin/python -m pytest -q`
Expected: coverage `--cov-fail-under=90` satisfied (pre-existing failures only)

- [ ] **Step 2: Run ruff**

Run: `.venv/bin/ruff check src/father/selfimprove/experiment.py src/father/selfimprove/assignment.py src/father/selfimprove/variant_executor.py src/father/selfimprove/guardrails.py src/father/selfimprove/sequential_test.py src/father/selfimprove/analysis.py src/father/selfimprove/experiment_scheduler.py src/father/routes/abtest_api.py`

- [ ] **Step 3: Update backlog**

In `docs/superpowers/backlog.md`, mark SI-5 complete, add v2 follow-ups (bandits, power analysis, segmentation, cross-template, dashboard UI) linking to spec.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs(si5): mark A/B testing done, add v2 follow-ups"
```

- [ ] **Step 5: Final commit log review**

Run: `git log --oneline -15` — verify all SI-5 commits present.

---

## Self-Review Notes

Coverage mapping to spec:
- Hybrid assignment → Task 3
- 3 variant types → Task 4
- Holdout + ramp → Task 3
- Guardrails (cost/outcome) → Task 5
- Sequential testing (Pocock/OBF) → Task 6
- Outcome integration (SI-1) → Task 7
- Cost tracking (AiCostLog) → Task 7
- Lifecycle API → Task 8
- v2 deferred → Task 10 backlog