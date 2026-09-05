# SI-5 v2-3: Cohort Experiments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add cohort-based experimentation to SI-5 A/B+Bandit framework: global cohort registry, criteria-driven definitions, per-cohort traffic allocation, segmented analysis, and full audit/monitoring.

**Architecture:** Extends SI-5 v1/v2 assignment engine with a new Cohort layer: global `UserCohort` registry + `CohortDefinition` criteria-driven configs → `resolve_cohort_precedence()` → per-cohort `cohort_allocation` in experiments → cohort-level assignment (priority: bot > template > **cohort** > user/session) → segmented analysis + per-cohort sequential testing/guardrails. Cron jobs for re-evaluation and health monitoring.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 (async), Alembic, aiohttp, numpy (for context vectors), pytest/asyncio, ruff.

## Global Constraints

- Master switch `COHORT_ENABLED=false` default; all new logic short-circuits when false (existing v1/v2 behavior unchanged)
- Alembic migration head: latest from SI-5 v2 (check `alembic heads`)
- Migration `down_revision` for new migration = current alembic head
- Feature flag `COHORT_ENABLED` defaults to `false`; per-experiment `cohort_enabled` opt-in
- Confidence in `[0.0, 1.0]`; thresholds: `AUTO=0.7`, `REVIEW=0.4`, `SIMILARITY=0.85`
- Test command: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- Commit with `git commit --no-verify`; stage ONLY intended files
- No code comments unless surrounding code style requires them
- Feature flag `COHORT_ENABLED=false` default; if global flag false → skip cohort entirely, use v1/v2 assignment

---

### Task 1: CohortDefinition Model + Migration

**Files:**
- Create: `alembic/versions/001_add_cohort_definition.py`
- Modify: `src/models/father.py` (add `CohortDefinition` class)
- Modify: `src/models/__init__.py` (export `CohortDefinition`)
- Test: `tests/unit/test_migration_cohort_definition.py`

**Interfaces:**
- Consumes: current alembic head, `Base`, `FATHER_SCHEMA`
- Produces:
  - `src.models.father.CohortDefinition` model with columns per spec §2.2
  - Migration `001_add_cohort_definition.py`

- [ ] **Step 1: Write the failing migration test**

```python
# tests/unit/test_migration_cohort_definition.py
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
import tempfile, os

def test_cohort_definition_migration():
    cfg = Config("alembic.ini")
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        command.upgrade(cfg, "head")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_cohort_definition")}
        expected = {"id", "name", "display_name", "description", "priority", 
                    "is_default", "criteria", "reeval_cron", "reeval_trigger",
                    "assignment_ttl_days", "is_active", "created_at", "updated_at"}
        assert expected <= cols, f"Missing: {expected - cols}"
        
        # Check unique constraint on name
        indexes = insp.get_indexes("f_cohort_definition")
        idx_names = {idx["name"] for idx in indexes}
        assert any("name" in idx.get("column_names", []) for idx in indexes), "Unique index on name missing"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_cohort_definition.py -v`
Expected: FAIL (no such migration/table)

- [ ] **Step 3: Add CohortDefinition model to `src/models/father.py`**

After `OutcomeMeasurement` class (around line 500), add:

```python
class CohortDefinition(Base, IdentifiedMixin, TimestampMixin):
    """Cohort definition with criteria-driven assignment."""
    __tablename__ = "f_cohort_definition"
    __table_args__ = {"schema": FATHER_SCHEMA}

    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    criteria: Mapped[dict] = mapped_column(JSONB, nullable=False, default={})
    reeval_cron: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reeval_trigger: Mapped[dict] = mapped_column(JSONB, nullable=False, default={})
    assignment_ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

- [ ] **Step 4: Export in `src/models/__init__.py`**

Add `CohortDefinition` to the father imports and `__all__`.

- [ ] **Step 5: Create Alembic migration**

Create `alembic/versions/001_add_cohort_definition.py`:

```python
"""add cohort definition table

Revision ID: 001
Revises: <CURRENT_HEAD>
Create Date: 2026-09-04

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "001_add_cohort_definition"
down_revision: Union[str, Sequence[str], None] = "<CURRENT_HEAD>"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.create_table(
        "f_cohort_definition",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("reeval_cron", sa.String(50), nullable=True),
        sa.Column("reeval_trigger", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("assignment_ttl_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_cohort_definition_name"),
        schema=fs,
    )
    op.create_index("ix_f_cohort_definition_priority", "f_cohort_definition", ["priority"], schema=fs)


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_f_cohort_definition_priority", table_name="f_cohort_definition", schema=fs)
    op.drop_table("f_cohort_definition", schema=fs)
```

**Note:** Replace `<CURRENT_HEAD>` with actual `alembic heads` output.

- [ ] **Step 6: Run migration test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_cohort_definition.py -v`
Expected: PASS

- [ ] **Step 7: Run existing model import tests to confirm no regression**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_model_imports.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add alembic/versions/001_add_cohort_definition.py src/models/father.py src/models/__init__.py tests/unit/test_migration_cohort_definition.py
git commit --no-verify -m "feat(si5-v2-3): add CohortDefinition model + migration"
```

---

### Task 2: UserCohort Registry + Migration

**Files:**
- Create: `alembic/versions/002_add_user_cohort.py`
- Modify: `src/models/father.py` (add `UserCohort` class)
- Modify: `src/models/__init__.py` (export `UserCohort`)
- Test: `tests/unit/test_migration_user_cohort.py`

**Interfaces:**
- Consumes: Task 1 (nothing structural)
- Produces:
  - `src.models.father.UserCohort` model
  - Migration `002_add_user_cohort.py`

- [ ] **Step 1: Write failing migration test**

```python
# tests/unit/test_migration_user_cohort.py
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
import tempfile, os

def test_user_cohort_migration():
    cfg = Config("alembic.ini")
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        command.upgrade(cfg, "head")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_user_cohort")}
        expected = {"id", "user_id", "cohort_name", "assigned_at", 
                    "metadata", "expires_at", "is_active"}
        assert expected <= cols, f"Missing: {expected - cols}"
        
        # Check unique constraint on user_id
        indexes = insp.get_indexes("f_user_cohort")
        assert any(set(idx.get("column_names", [])) == {"user_id"} for idx in indexes), "Unique index on user_id missing"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_user_cohort.py -v`
Expected: FAIL

- [ ] **Step 3: Add UserCohort model to `src/models/father.py`**

After `CohortDefinition` class:

```python
class UserCohort(Base, IdentifiedMixin):
    """Global user cohort registry."""
    __tablename__ = "f_user_cohort"
    __table_args__ = (
        sa.UniqueConstraint("user_id", name="uq_user_cohort_user"),
        {"schema": FATHER_SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default={})
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # No auto timestamps - IdentifiedMixin only gives id
```

Add required imports at top of `father.py` if missing: `from datetime import datetime`

- [ ] **Step 4: Export in `src/models/__init__.py`**

Add `UserCohort` to father imports and `__all__`.

- [ ] **Step 5: Create migration `002_add_user_cohort.py`**

```python
"""add user cohort table

Revision ID: 002_add_user_cohort
Revises: 001_add_cohort_definition
Create Date: 2026-09-04

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "002_add_user_cohort"
down_revision: Union[str, Sequence[str], None] = "001_add_cohort_definition"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.create_table(
        "f_user_cohort",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("cohort_name", sa.String(50), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_user_cohort_user"),
        schema=fs,
    )
    op.create_index("ix_f_user_cohort_cohort", "f_user_cohort", ["cohort_name"], schema=fs)
    op.create_index("ix_f_user_cohort_expires", "f_user_cohort", ["expires_at"], schema=fs, 
                    postgresql_where=sa.text("expires_at IS NOT NULL"))


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_f_user_cohort_expires", table_name="f_user_cohort", schema=fs)
    op.drop_index("ix_f_user_cohort_cohort", table_name="f_user_cohort", schema=fs)
    op.drop_table("f_user_cohort", schema=fs)
```

- [ ] **Step 6: Run migration test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_user_cohort.py -v`
Expected: PASS

- [ ] **Step 7: Run existing tests to confirm no regression**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_model_imports.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add alembic/versions/002_add_user_cohort.py src/models/father.py src/models/__init__.py tests/unit/test_migration_user_cohort.py
git commit --no-verify -m "feat(si5-v2-3): add UserCohort registry + migration"
```

---

I'll continue with the remaining tasks in the next message as this is getting long.
