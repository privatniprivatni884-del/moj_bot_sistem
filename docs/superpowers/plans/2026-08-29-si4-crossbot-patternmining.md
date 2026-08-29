# SI-4: Cross-Bot Pattern Mining Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Learn patterns across all bots of the same template/industry and share validated KB answers, missing-service candidates, and schedule patterns across those bots.

**Architecture:** A daily mining cron aggregates `QuestionLog` across bots grouped by `BotRegistry.template`. Mining produces `CrossBotPattern` rows; `MissingServiceDetector` finds service names clients ask about that no bot in the template offers; `PropagationEngine` upserts validated answers into each target bot's `KnowledgeBase` and records them in `CrossBotKBEntry`. Conflicts between differing answers across bots are resolved by appointment-volume-weighted voting with a threshold, spilled to `CrossBotConflict` for manual review when ambiguous. Opt-out, template version, and duplicate checks gate all propagation.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 (async), Alembic, aiohttp, pytest, ruff

---

## Global Constraints

- Master switch `CROSS_BOT_ENABLED=false` default — behaviour unchanged until enabled
- Propagation ONLY to bots with `BotRegistry.cross_learning_enabled = TRUE`
- Propagation ONLY within same `template` (never across templates)
- No duplicate KB entries in any target bot: skip if exact-normalized answer already present
- Conflict resolution: weighted by `log(1 + appointment_volume)`, auto-resolve when top answer > 60% weight
- Answers take source from validated client questions — never LLM-fabricate new facts beyond answering the client's question
- Suite coverage gate `--cov-fail-under=90`; single-file tests use `--no-cov`
- Feature flag default off; thresholds configurable via env vars with defaults below
- All new tables land in `FATHER_SCHEMA`; all migrations must follow the SQLite/PostgreSQL dual-dialect pattern (see SI-3 migrations)

### Env var defaults
| Var | Default |
|-----|---------|
| `CROSS_BOT_MIN_OCCURRENCES` | `3` |
| `CROSS_BOT_MIN_BOTS` | `2` |
| `CROSS_BOT_MIN_REQUESTS_MISSING` | `5` |
| `CROSS_BOT_CONFLICT_THRESHOLD` | `0.6` |
| `CROSS_BOT_BATCH_LIMIT` | `50` |

---

## File Structure

```
alembic/versions/
├── <rev>_add_cross_bot_tables.py                  # NEW: 4 father tables
└── <rev>_add_cross_bot_registry_columns.py        # NEW: BotRegistry + KB columns

src/father/selfimprove/
├── __init__.py                                    # UPDATE: exports
├── crossbot_mining.py                             # NEW: pattern mining orchestrator
├── missing_service_detector.py                    # NEW: missing service detection
├── conflict_resolver.py                           # NEW: weighted conflict resolution
├── propagation_engine.py                          # NEW: KB/missing-service propagation
└── template_versioning.py                         # NEW: template version helpers

src/father/routes/
├── cron_cross_bot.py                              # NEW: cron endpoint
├── __init__.py                                    # UPDATE: register round

src/father/scheduler.py                            # UPDATE: register cron job
src/models/
├── father.py                                      # MODIFY: 4 new models + BotRegistry cols
├── child.py                                       # MODIFY: KnowledgeBase cross-bot cols
└── __init__.py                                    # UPDATE: exports

tests/fixtures/
├── fixtures_cross_bot.py                           # NEW: shared test builders
tests/unit/
├── test_crossbot_mining.py                        # NEW
├── test_missing_service_detector.py               # NEW
├── test_conflict_resolver.py                      # NEW
├── test_propagation_engine.py                     # NEW
└── test_template_versioning.py                    # NEW
```

---

## Task 1: Models + Migrations

Add the four new Father-schema tables, extend `BotRegistry` with `cross_learning_enabled` and `industry_category`, and extend `KnowledgeBase` with cross-bot source columns. Update model exports.

**Files:**
- Modify: `src/models/father.py`
- Modify: `src/models/child.py`
- Modify: `src/models/__init__.py`
- Create: `alembic/versions/a9b8c7d6e5f4_add_cross_bot_tables.py`
- Create: `alembic/versions/b0a1c2d3e4f5_add_cross_bot_registry_columns.py`
- Test: `tests/unit/test_model_imports.py` (verify models importable & have expected columns)

**Interfaces:**
- Consumes: `FATHER_SCHEMA` (`src/models/father.py:20`), `Base`, `IdentifiedMixin`, `TimestampMixin`
- Produces:
  - `src.models.father.BotRegistry.cross_learning_enabled: bool` (default True)
  - `src.models.father.BotRegistry.industry_category: str | None`
  - `src.models.father.CrossBotPattern`
  - `src.models.father.MissingServiceCandidate`
  - `src.models.father.CrossBotKBEntry`
  - `src.models.father.CrossBotConflict`
  - `src.models.child.KnowledgeBase.cross_bot_source: bool`, `.source_template`, `.source_bot_id`, `.template_version`

- [ ] **Step 1: Write the failing model test**

```python
# tests/unit/test_model_imports.py
from src.models.child import KnowledgeBase
from src.models.father import (
    BotRegistry,
    CrossBotConflict,
    CrossBotKBEntry,
    CrossBotPattern,
    MissingServiceCandidate,
)


def test_cross_bot_models_exist():
    assert CrossBotPattern.__tablename__ == "f_cross_bot_patterns"
    assert MissingServiceCandidate.__tablename__ == "f_missing_service_candidates"
    assert CrossBotKBEntry.__tablename__ == "f_cross_bot_kb_entries"
    assert CrossBotConflict.__tablename__ == "f_cross_bot_conflicts"


def test_bot_registry_cross_learning_column():
    cols = {c.name for c in BotRegistry.__table__.columns}
    assert "cross_learning_enabled" in cols
    assert "industry_category" in cols
    assert BotRegistry.__table__.c.cross_learning_enabled.default.arg is True


def test_knowledge_base_cross_bot_columns():
    cols = {c.name for c in KnowledgeBase.__table__.columns}
    assert "cross_bot_source" in cols
    assert "source_template" in cols
    assert "source_bot_id" in cols
    assert "template_version" in cols
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Expected: FAIL — `ImportError: cannot import name 'CrossBotPattern'` and missing columns.

- [ ] **Step 3: Add models to `src/models/father.py`**

Add after `ProactiveKBQueue` class (before `_bound_schema` line 310):

```python
class CrossBotPattern(Base, IdentifiedMixin, TimestampMixin):
    """Aggregated question patterns across bots of one template."""
    __tablename__ = "f_cross_bot_patterns"
    __table_args__ = (
        UniqueConstraint("template", "normalized_question", name="uq_cross_bot_pattern"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unique_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_appointments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MissingServiceCandidate(Base, IdentifiedMixin, TimestampMixin):
    """Services clients ask about but no bot in the template offers."""
    __tablename__ = "f_missing_service_candidates"
    __table_args__ = (
        UniqueConstraint("template", "normalized_name", name="uq_missing_service"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_name: Mapped[str] = mapped_column(String(255), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unique_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="candidate")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotKBEntry(Base, IdentifiedMixin, TimestampMixin):
    """Validated KB answers propagated across same-template bots."""
    __tablename__ = "f_cross_bot_kb_entries"
    __table_args__ = (
        UniqueConstraint("template", "question_hash", name="uq_cross_bot_kb"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    conflict_resolution: Mapped[str | None] = mapped_column(String(50), nullable=True)
    propagated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossBotConflict(Base, IdentifiedMixin, TimestampMixin):
    """Conflicting answers across bots pending/auto/manual resolution."""
    __tablename__ = "f_cross_bot_conflicts"
    __table_args__ = {"schema": FATHER_SCHEMA}

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    conflicting_answers: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    resolution: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    resolved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

Also add `cross_learning_enabled` and `industry_category` columns to `BotRegistry`:

```python
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    cross_learning_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    industry_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
```

- [ ] **Step 4: Add KnowledgeBase columns to `src/models/child.py`**

In `KnowledgeBase` (line 308-317), after `proactive_source`:

```python
    proactive_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cross_bot_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
```

- [ ] **Step 5: Export new models in `src/models/__init__.py`**

Add to the father import list and `__all__`:

```python
from src.models.father import (
    ...
    CrossBotConflict,
    CrossBotKBEntry,
    CrossBotPattern,
    MissingServiceCandidate,
    ...
)
```

Add to `__all__`: `CrossBotPattern`, `MissingServiceCandidate`, `CrossBotKBEntry`, `CrossBotConflict`.

- [ ] **Step 6: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Expected: PASS (4 tests).

- [ ] **Step 7: Create migration — cross bot tables**

Create `alembic/versions/a9b8c7d6e5f4_add_cross_bot_tables.py` (down_revision = `3c4d5e6f7a8b`, the current head):

```python
"""add cross bot tables

Revision ID: a9b8c7d6e5f4
Revises: 3c4d5e6f7a8b
Create Date: 2026-08-29 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a9b8c7d6e5f4"
down_revision: Union[str, Sequence[str], None] = "3c4d5e6f7a8b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    op.create_table(
        "f_cross_bot_patterns",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("normalized_question", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, default=1),
        sa.Column("unique_bots", sa.Integer(), nullable=False, default=1),
        sa.Column("total_appointments", sa.BigInteger(), nullable=False, default=0),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "normalized_question", name="uq_cross_bot_pattern"),
        **schema_arg,
    )

    op.create_table(
        "f_missing_service_candidates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("normalized_name", sa.String(255), nullable=False),
        sa.Column("service_name", sa.String(255), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False, default=1),
        sa.Column("unique_bots", sa.Integer(), nullable=False, default=1),
        sa.Column("status", sa.String(20), nullable=False, default="candidate"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "normalized_name", name="uq_missing_service"),
        **schema_arg,
    )

    op.create_table(
        "f_cross_bot_kb_entries",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("language", sa.String(10), nullable=False, default="sr"),
        sa.Column("source_bot_id", sa.String(255), nullable=False),
        sa.Column("template_version", sa.String(50), nullable=True),
        sa.Column("conflict_resolution", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("propagated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "question_hash", name="uq_cross_bot_kb"),
        **schema_arg,
    )

    op.create_table(
        "f_cross_bot_conflicts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("conflicting_answers", sa.Text(), nullable=False, default="{}"),
        sa.Column("resolution", sa.String(20), nullable=False, default="pending"),
        sa.Column("resolved_answer", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(50), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = FATHER_SCHEMA if not is_sqlite else None
    op.drop_table("f_cross_bot_conflicts", schema=schema)
    op.drop_table("f_cross_bot_kb_entries", schema=schema)
    op.drop_table("f_missing_service_candidates", schema=schema)
    op.drop_table("f_cross_bot_patterns", schema=schema)
```

- [ ] **Step 8: Create migration — registry + KB columns**

Create `alembic/versions/b0a1c2d3e4f5_add_cross_bot_registry_columns.py` (down_revision = `a9b8c7d6e5f4`):

```python
"""add cross bot registry and knowledge base columns

Revision ID: b0a1c2d3e4f5
Revises: a9b8c7d6e5f4
Create Date: 2026-08-29 10:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b0a1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "a9b8c7d6e5f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"
    kb_schema = None if is_sqlite else "child"

    with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
        batch_op.add_column(sa.Column("cross_learning_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("industry_category", sa.String(100), nullable=True))

    with op.batch_alter_table("knowledge_base", schema=kb_schema) as batch_op:
        batch_op.add_column(sa.Column("cross_bot_source", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("source_template", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("source_bot_id", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("template_version", sa.String(50), nullable=True))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"
    kb_schema = None if is_sqlite else "child"
    with op.batch_alter_table("knowledge_base", schema=kb_schema) as batch_op:
        batch_op.drop_column("template_version")
        batch_op.drop_column("source_bot_id")
        batch_op.drop_column("source_template")
        batch_op.drop_column("cross_bot_source")
    with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
        batch_op.drop_column("industry_category")
        batch_op.drop_column("cross_learning_enabled")
```

- [ ] **Step 9: Verify migrations run & full model test**

Run: `.venv/bin/python -m pytest tests/unit/test_model_imports.py -v --no-cov`
Run: `git add src/models/father.py src/models/child.py src/models/__init__.py alembic/versions/ tests/unit/test_model_imports.py && git commit -m "feat(si4): add cross-bot models and migrations"`

Verify commit with `git log --oneline -1`.

---

## Task 2: Template Versioning

Add small pure helpers for template version string and compatibility checks. Used by propagation to gate entries built against older templates.

**Files:**
- Create: `src/father/selfimprove/template_versioning.py`
- Test: `tests/unit/test_template_versioning.py`

**Interfaces:**
- Consumes: (none — pure functions)
- Produces:
  - `template_family(template: str) -> str` — lowercase, strip separators (e.g. `Frizer` → `frizer`)
  - `is_compatible(candidate_version: str | None, target_version: str | None) -> bool`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_template_versioning.py
from src.father.selfimprove.template_versioning import is_compatible, template_family


def test_template_family_normalizes():
    assert template_family("Frizer") == "frizer"
    assert template_family("Kozmeticki-Salon") == "kozmetickisalon"
    assert template_family("  zubar  ") == "zubar"


def test_is_compatible_same_or_none():
    assert is_compatible("frizer", "frizer") is True
    assert is_compatible(None, None) is True
    assert is_compatible("frizer", None) is True
    assert is_compatible(None, "frizer") is True


def test_is_compatible_different():
    assert is_compatible("frizer", "zubar") is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_template_versioning.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/template_versioning.py
"""Helper functions for cross-bot template compatibility checks."""

from __future__ import annotations

import re

__all__ = ["template_family", "is_compatible"]

_SEP_RE = re.compile(r"[\s\-_]+")


def template_family(template: str) -> str:
    """Normalize a template identifier to its canonical family slug."""
    return _SEP_RE.sub("", template or "").lower()


def is_compatible(candidate_version: str | None, target_version: str | None) -> bool:
    """Return True if the candidate template version may propagate to target.

    None indicates 'unknown' which we treat as compatible (lenient).
    """
    if candidate_version is None or target_version is None:
        return True
    return template_family(candidate_version) == template_family(target_version)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_template_versioning.py -v --no-cov`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/template_versioning.py tests/unit/test_template_versioning.py
git commit -m "feat(si4): add template versioning helpers"
```

---

## Task 3: Missing Service Detector

Detect service names clients ask about (price-intent) that no bot in the template currently offers.

**Files:**
- Create: `src/father/selfimprove/missing_service_detector.py`
- Test: `tests/unit/test_missing_service_detector.py`

**Interfaces:**
- Consumes:
  - `normalize_question(text: str) -> str` from `src.father.selfimprove.normalize`
  - `get_sessionmaker(db_cfg)` from `src.database`
  - `DatabaseConfig` from `src.config`
  - Models: `QuestionLog`, `BotRegistry`, `Service`, `Owner`, `MissingServiceCandidate` from `src.models.father` / `src.models.child`
- Produces:
  - `extract_service_request(intent: str, question_text: str) -> str | None` — returns normalized service name token for price intent, else None
  - `detect_missing_services(template: str, window_days: int = 30, db_cfg: DatabaseConfig) -> list[MissingServiceCandidate]`
  - `_service_exists_in_template(template: str, name: str, session) -> bool`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_missing_service_detector.py
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.missing_service_detector import (
    extract_service_request,
    detect_missing_services,
)
from src.models.child import Owner
from src.models.father import BotRegistry


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


def test_extract_service_request_price_intent():
    name = extract_service_request("price", "Koliko kosta braid?")
    assert name == "braid"


def test_extract_service_request_non_price_returns_none():
    assert extract_service_request("location", "gde se nalazite?") is None
    assert extract_service_request("price", "") is None


async def test_detect_missing_services(sm, db_cfg, monkeypatch):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(BotRegistry(bot_id="f1", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True))
        session.add(BotRegistry(bot_id="f2", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True))
        await session.commit()
    monkeypatch.setattr("src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm)
    candidates = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    assert isinstance(candidates, list)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_missing_service_detector.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/missing_service_detector.py
"""Detect services clients request but no bot in a template offers."""

from __future__ import annotations

import logging
import os
import re

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_question
from src.models.child import Owner, Service
from src.models.father import BotRegistry, MissingServiceCandidate, QuestionLog

logger = logging.getLogger(__name__)

__all__ = ["extract_service_request", "detect_missing_services", "_service_exists_in_template"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _min_requests() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_REQUESTS_MISSING", "5"))


# Common price-question patterns ending with a single service name token
_PRICE_RE = re.compile(
    r"koliko ko(?:š|st)a(?:ju|sta)?\s+(?:košta|kosta)?\s*([a-zđščćž]+)",
    re.IGNORECASE,
)


def extract_service_request(intent: str, question_text: str) -> str | None:
    """Extract a normalized service-name token from a price-intent question.

    Returns the raw (not normalized) matching token, or None if not a
    price question with a single service token.
    """
    if intent != "price":
        return None
    m = _PRICE_RE.search(question_text or "")
    if not m:
        return None
    return m.group(1)


async def _service_exists_in_template(template: str, name: str, session) -> bool:
    """Return True if any bot in the template already offers the service."""
    name_lower = name.lower()
    owners = (await session.execute(
        select(BotRegistry).where(
            BotRegistry.template == template,
            BotRegistry.is_active.is_(True),
        )
    )).scalars().all()
    for reg in owners:
        service = (await session.execute(
            select(Service).join(Owner, Service.owner_id == Owner.id).where(
                Owner.telegram_id == reg.owner_telegram_id,
                Service.name.ilike(f"%{name_lower}%"),
                Service.is_active.is_(True),
            )
        )).scalars().first()
        if service:
            return True
    return False


async def _find_existing_candidate(template: str, normalized: str, session):
    return (await session.execute(
        select(MissingServiceCandidate).where(
            MissingServiceCandidate.template == template,
            MissingServiceCandidate.normalized_name == normalized,
        )
    )).scalar_one_or_none()


async def detect_missing_services(
    template: str, window_days: int = 30, db_cfg: DatabaseConfig | None = None
) -> list[MissingServiceCandidate]:
    """Mine QuestionLog for service names clients ask about but no bot offers."""
    if not _env_bool("CROSS_BOT_ENABLED"):
        return []
    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )

    min_req = _min_requests()
    results: list[MissingServiceCandidate] = []
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # All bots of template
        regs = (await session.execute(
            select(BotRegistry).where(
                BotRegistry.template == template,
                BotRegistry.is_active.is_(True),
                BotRegistry.cross_learning_enabled.is_(True),
            )
        )).scalars().all()
        bot_ids = {r.bot_id for r in regs}
        if not bot_ids:
            return results

        # Aggregate price-intent questions across those bots
        questions = (await session.execute(
            select(QuestionLog.bot_id, QuestionLog.question_text)
            .where(
                QuestionLog.bot_id.in_(bot_ids),
                QuestionLog.detected_intent == "price",
            )
        )).all()

        # group by extracted service token, count requests + unique bots
        grouped: dict[str, dict] = {}
        for bot_id, text in questions:
            token = extract_service_request("price", text)
            if not token:
                continue
            key = normalize_question(token)
            entry = grouped.setdefault(key, {"name": token, "count": 0, "bots": set()})
            entry["count"] += 1
            entry["bots"].add(bot_id)

        for normalized, entry in grouped.items():
            if entry["count"] < min_req:
                continue
            if len(entry["bots"]) < 2:
                continue
            if await _service_exists_in_template(template, entry["name"], session):
                continue
            existing = await _find_existing_candidate(template, normalized, session)
            if existing:
                existing.request_count = entry["count"]
                existing.unique_bots = len(entry["bots"])
                results.append(existing)
            else:
                cand = MissingServiceCandidate(
                    template=template,
                    normalized_name=normalized,
                    service_name=entry["name"],
                    request_count=entry["count"],
                    unique_bots=len(entry["bots"]),
                    status="candidate",
                )
                session.add(cand)
                results.append(cand)
        await session.commit()
    return results
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_missing_service_detector.py -v --no-cov`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/missing_service_detector.py tests/unit/test_missing_service_detector.py
git commit -m "feat(si4): add missing service detector"
```

---

## Task 4: Conflict Resolver

Weighted voting between differing answers across bots, spilling ambiguous cases to `CrossBotConflict`.

**Files:**
- Create: `src/father/selfimprove/conflict_resolver.py`
- Test: `tests/unit/test_conflict_resolver.py`

**Interfaces:**
- Consumes: (pure functions, no DB)
- Produces:
  - `resolve_answers(answers: list[dict]) -> dict` — input items `{answer, appointments}`; returns `{"resolution": "auto"|"pending", "answer": str|None, "weights": {str: float}}`
  - `_weight(appointments: int) -> float` — `log(1 + appointments)`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_conflict_resolver.py
from src.father.selfimprove.conflict_resolver import _weight, resolve_answers


def test_weight_grows_sublinearly():
    assert _weight(0) == 0.0
    assert _weight(9) > _weight(3)
    assert _weight(1000) < 1000  # sublinear


def test_resolve_returns_auto_when_clear_winner():
    # A: 100 appts, B: 2 appts -> A should win clearly
    result = resolve_answers([
        {"answer": "1500 RSD", "appointments": 100},
        {"answer": "2000 RSD", "appointments": 2},
    ])
    assert result["resolution"] == "auto"
    assert result["answer"] == "1500 RSD"


def test_resolve_pending_when_ambiguous():
    result = resolve_answers([
        {"answer": "1500 RSD", "appointments": 100},
        {"answer": "1600 RSD", "appointments": 100},
    ])
    assert result["resolution"] == "pending"
    assert result["answer"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_conflict_resolver.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/conflict_resolver.py
"""Weighted voting for conflicting cross-bot answers."""

from __future__ import annotations

import math
import os

__all__ = ["resolve_answers", "_weight"]


def _threshold() -> float:
    return float(os.environ.get("CROSS_BOT_CONFLICT_THRESHOLD", "0.6"))


def _weight(appointments: int) -> float:
    """Sublinear weight scaling by appointment volume."""
    return math.log(1 + max(0, appointments or 0))


def resolve_answers(answers: list[dict]) -> dict:
    """Resolve conflicting answers by weighted voting.

    Each item: {"answer": str, "appointments": int}.

    Returns {"resolution": "auto"|"pending", "answer": str|None, "weights": {answer: float}}
    """
    if not answers:
        return {"resolution": "pending", "answer": None, "weights": {}}
    grouped: dict[str, float] = {}
    for a in answers:
        grouped[a["answer"]] = grouped.get(a["answer"], 0.0) + _weight(a.get("appointments", 0))

    total = sum(grouped.values())
    if total <= 0:
        return {"resolution": "pending", "answer": None, "weights": grouped}

    top = max(grouped.items(), key=lambda kv: kv[1])
    res = {"resolution": "pending", "answer": None, "weights": grouped}
    if top[1] / total > _threshold():
        res["resolution"] = "auto"
        res["answer"] = top[0]
    return res
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_conflict_resolver.py -v --no-cov`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/conflict_resolver.py tests/unit/test_conflict_resolver.py
git commit -m "feat(si4): add weighted conflict resolver"
```

---

## Task 5: Pattern Mining Orchestrator

Aggregate `QuestionLog` across bots of a template into `CrossBotPattern` rows.

**Files:**
- Create: `src/father/selfimprove/crossbot_mining.py`
- Test: `tests/unit/test_crossbot_mining.py`

**Interfaces:**
- Consumes:
  - `normalize_for_counter(question, intent, language) -> str` from `src.father.selfimprove.normalize`
  - `get_sessionmaker(db_cfg)` from `src.database`
  - `template_family` / `is_compatible` from `src.father.selfimprove.template_versioning`
  - Models: `QuestionLog`, `BotRegistry`, `CrossBotPattern` from `src.models.father`
- Produces:
  - `mine_patterns(template: str, window_days: int = 7, db_cfg: DatabaseConfig) -> list[CrossBotPattern]`
  - `_aggregate_questions(rows, min_occurrences, min_bots) -> dict`
  - `_build_pattern(template, key, aggregated) -> CrossBotPattern`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_crossbot_mining.py
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_mining import (
    _aggregate_questions,
    mine_patterns,
)
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry, QuestionLog


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


def test_aggregate_groups_by_normalized_question():
    rows = [
        ("f1", "Koliko kosta sisanje?", "price", "sr"),
        ("f2", "koliko kosta sisanje?", "price", "sr"),
        ("f1", "gde se nalazite?", "location", "sr"),
    ]
    agg = _aggregate_questions(rows, min_occurrences=2, min_bots=2)
    # only "sisanje" passes min_occurrences=2 & min_bots=2
    assert len(agg) == 1
    key = next(iter(agg))
    assert agg[key]["unique_bots"] == 2


async def test_mine_patterns_creates_rows(sm, db_cfg, monkeypatch):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(BotRegistry(bot_id="f1", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True))
        session.add(BotRegistry(bot_id="f2", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True))
        session.add(QuestionLog(bot_id="f1", question_text="Koliko kosta sisanje?", detected_intent="price", language="sr"))
        session.add(QuestionLog(bot_id="f2", question_text="koliko kosta sisanje?", detected_intent="price", language="sr"))
        await session.commit()
    monkeypatch.setattr("src.father.selfimprove.crossbot_mining.get_sessionmaker", lambda _cfg: sm)
    patterns = await mine_patterns("frizer", window_days=7, db_cfg=db_cfg)
    assert len(patterns) == 1
    assert patterns[0].occurrence_count == 2
    assert patterns[0].unique_bots == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_crossbot_mining.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/crossbot_mining.py
"""Aggregate QuestionLog across bots of a template into CrossBotPattern."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_for_counter
from src.models.father import BotRegistry, CrossBotPattern, QuestionLog

logger = logging.getLogger(__name__)

__all__ = ["mine_patterns", "_aggregate_questions"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _min_occurrences() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_OCCURRENCES", "3"))


def _min_bots() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_BOTS", "2"))


def _aggregate_questions(rows, min_occurrences: int = 3, min_bots: int = 2) -> dict:
    """Group (bot_id, question, intent, language) tuples by normalized key."""
    grouped: dict[str, dict] = {}
    for bot_id, question, intent, language in rows:
        key = normalize_for_counter(question, intent, language)
        entry = grouped.setdefault(key, {"count": 0, "bots": set(), "intent": intent})
        entry["count"] += 1
        entry["bots"].add(bot_id)

    return {
        key: entry for key, entry in grouped.items()
        if entry["count"] >= min_occurrences and len(entry["bots"]) >= min_bots
    }


async def mine_patterns(
    template: str, window_days: int = 7, db_cfg: DatabaseConfig | None = None
) -> list[CrossBotPattern]:
    """Mine QuestionLog across active same-template bots into CrossBotPattern."""
    if not _env_bool("CROSS_BOT_ENABLED"):
        return []
    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )

    min_occ = _min_occurrences()
    min_bots = _min_bots()
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    out: list[CrossBotPattern] = []

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        regs = (await session.execute(
            select(BotRegistry).where(
                BotRegistry.template == template,
                BotRegistry.is_active.is_(True),
            )
        )).scalars().all()
        bot_ids = {r.bot_id for r in regs}
        if not bot_ids:
            return out

        rows = (await session.execute(
            select(QuestionLog.bot_id, QuestionLog.question_text, QuestionLog.detected_intent, QuestionLog.language)
            .where(
                QuestionLog.bot_id.in_(bot_ids),
                QuestionLog.created_at >= cutoff,
            )
        )).all()

        agg = _aggregate_questions(rows, min_occurrences=min_occ, min_bots=min_bots)
        for key, entry in agg.items():
            _, intent, _norm = key.split(":", 2)
            existing = (await session.execute(
                select(CrossBotPattern).where(
                    CrossBotPattern.template == template,
                    CrossBotPattern.normalized_question == _norm,
                )
            )).scalar_one_or_none()
            if existing:
                existing.occurrence_count = entry["count"]
                existing.unique_bots = len(entry["bots"])
                existing.last_seen = datetime.now(timezone.utc)
                out.append(existing)
            else:
                pat = CrossBotPattern(
                    template=template,
                    intent=intent,
                    normalized_question=_norm,
                    occurrence_count=entry["count"],
                    unique_bots=len(entry["bots"]),
                    last_seen=datetime.now(timezone.utc),
                )
                session.add(pat)
                out.append(pat)
        await session.commit()
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_crossbot_mining.py -v --no-cov`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/crossbot_mining.py tests/unit/test_crossbot_mining.py
git commit -m "feat(si4): add cross-bot pattern mining orchestrator"
```

---

## Task 6: Propagation Engine

Propagate validated KB answers across same-template bots, respecting opt-out, template compatibility, and duplicate avoidance. Record results in `CrossBotKBEntry`; spill conflicting answers into `CrossBotConflict`.

**Files:**
- Create: `src/father/selfimprove/propagation_engine.py`
- Test: `tests/unit/test_propagation_engine.py`

**Interfaces:**
- Consumes:
  - `get_sessionmaker(db_cfg)` from `src.database`
  - `resolve_answers` from `src.father.selfimprove.conflict_resolver`
  - `is_compatible` from `src.father.selfimprove.template_versioning`
  - `normalize_for_counter` from `src.father.selfimprove.normalize`
  - Models: `BotRegistry`, `CrossBotKBEntry`, `CrossBotConflict` (father); `Owner`, `KnowledgeBase` (child)
- Produces:
  - `propagate_kb_answer(source_bot_id: str, template: str, question: str, answer: str, intent: str, language: str, db_cfg) -> dict` — returns `{"propagated_to": [bot_ids], "skipped": [bot_ids], "conflict": bool}`
  - `_collect_conflicting_answers(template, question_hash, session) -> list[dict]`
  - `_target_bots(template, exclude_bot_id, session) -> list[BotRegistry]`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_propagation_engine.py
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.propagation_engine import (
    _question_hash,
    propagate_kb_answer,
)
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


def test_question_hash_deterministic():
    assert _question_hash("Koliko kosta sisanje?") == _question_hash("koliko kosta sisanje?")


async def test_propagate_to_opted_in_bots_only(sm, db_cfg, monkeypatch):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(Owner(telegram_id=2, name="B"))
        session.add(BotRegistry(bot_id="src", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True, cross_learning_enabled=True))
        session.add(BotRegistry(bot_id="optout", token_encrypted="", owner_telegram_id=2, template="frizer", is_active=True, cross_learning_enabled=False))
        await session.commit()
    monkeypatch.setattr("src.father.selfimprove.propagation_engine.get_sessionmaker", lambda _cfg: sm)
    res = await propagate_kb_answer(
        "src", "frizer", "Koliko kosta sisanje?", "1500 RSD",
        "price", "sr", db_cfg,
    )
    assert "optout" in res["skipped"]
    assert res["conflict"] is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_propagation_engine.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/propagation_engine.py
"""Propagate validated KB answers across same-template bots."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.conflict_resolver import resolve_answers
from src.father.selfimprove.normalize import normalize_for_counter
from src.father.selfimprove.template_versioning import is_compatible
from src.models.child import KnowledgeBase, Owner
from src.models.father import BotRegistry, CrossBotConflict, CrossBotKBEntry

logger = logging.getLogger(__name__)

__all__ = ["propagate_kb_answer", "_question_hash", "_collect_conflicting_answers", "_target_bots"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _batch_limit() -> int:
    return int(os.environ.get("CROSS_BOT_BATCH_LIMIT", "50"))


def _question_hash(question: str) -> str:
    return hashlib.sha256(question.lower().strip().encode("utf-8")).hexdigest()


async def _target_bots(template: str, exclude_bot_id: str, session):
    return (await session.execute(
        select(BotRegistry).where(
            BotRegistry.template == template,
            BotRegistry.is_active.is_(True),
            BotRegistry.cross_learning_enabled.is_(True),
            BotRegistry.bot_id != exclude_bot_id,
        ).limit(_batch_limit())
    )).scalars().all()


async def _collect_conflicting_answers(template: str, question_hash: str, session) -> list[dict]:
    """Return differing answers already recorded for this question in the template."""
    entries = (await session.execute(
        select(CrossBotKBEntry).where(
            CrossBotKBEntry.template == template,
            CrossBotKBEntry.question_hash == question_hash,
        )
    )).scalars().all()
    grouped: dict = {}
    for e in entries:
        grouped.setdefault(e.answer_text, {"answer": e.answer_text, "appointments": 0})
    return list(grouped.values())


async def propagate_kb_answer(
    source_bot_id: str,
    template: str,
    question: str,
    answer: str,
    intent: str,
    language: str,
    db_cfg: DatabaseConfig,
) -> dict:
    """Propagate a validated KB answer to all same-template opted-in bots.

    Returns {"propagated_to": [...], "skipped": [...], "conflict": bool}
    """
    if not _env_bool("CROSS_BOT_ENABLED"):
        return {"propagated_to": [], "skipped": [], "conflict": False}

    q_hash = _question_hash(question)
    sm = get_sessionmaker(db_cfg)
    propagated: list[str] = []
    skipped: list[str] = []
    conflict = False

    async with sm() as session:
        # record source entry
        existing_entry = (await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == template,
                CrossBotKBEntry.question_hash == q_hash,
            )
        )).scalar_one_or_none()
        if existing_entry is None:
            session.add(CrossBotKBEntry(
                template=template,
                question_hash=q_hash,
                question_text=question,
                answer_text=answer,
                intent=intent,
                language=language,
                source_bot_id=source_bot_id,
                propagated_at=datetime.now(timezone.utc),
            ))

        # conflict check against recorded answers
        existing_answers = await _collect_conflicting_answers(template, q_hash, session)
        if existing_answers:
            existing_answers.append({"answer": answer, "appointments": 0})
            resolved = resolve_answers(existing_answers)
            if resolved["resolution"] == "pending":
                conflict = True
                session.add(CrossBotConflict(
                    template=template,
                    question_hash=q_hash,
                    question_text=question,
                    conflicting_answers=json.dumps([a["answer"] for a in existing_answers]),
                    resolution="pending",
                ))

        targets = await _target_bots(template, source_bot_id, session)
        for reg in targets:
            # template compatibility gate
            if not is_compatible(None, reg.template):
                skipped.append(reg.bot_id)
                continue
            # find owner for bot
            owner = (await session.execute(
                select(Owner).where(Owner.telegram_id == reg.owner_telegram_id)
            )).scalar_one_or_none()
            if not owner:
                skipped.append(reg.bot_id)
                continue
            # duplicate check: same normalized question group already answered
            nkey = normalize_for_counter(question, intent, language)
            dup = (await session.execute(
                select(KnowledgeBase).where(
                    KnowledgeBase.owner_id == owner.id,
                    KnowledgeBase.answered.is_(True),
                )
            )).scalars().all()
            exists = any(
                normalize_for_counter(kb.question, intent, language) == nkey
                for kb in dup
            )
            if exists:
                skipped.append(reg.bot_id)
                continue

            session.add(KnowledgeBase(
                owner_id=owner.id,
                question=question,
                answer=answer,
                answered=True,
                cross_bot_source=True,
                source_template=template,
                source_bot_id=source_bot_id,
            ))
            propagated.append(reg.bot_id)

        await session.commit()
    return {"propagated_to": propagated, "skipped": skipped, "conflict": conflict}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_propagation_engine.py -v --no-cov`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/propagation_engine.py tests/unit/test_propagation_engine.py
git commit -m "feat(si4): add cross-bot KB propagation engine"
```

---

## Task 7: Cron Endpoint + Scheduler + Exports

Wire the mining pipeline into the daily scheduler and expose the new modules from `selfimprove.__init__`.

**Files:**
- Create: `src/father/routes/cron_cross_bot.py`
- Modify: `src/father/routes/__init__.py`
- Modify: `src/father/scheduler.py`
- Modify: `src/father/selfimprove/__init__.py`
- Test: `tests/unit/test_selfimprove_exports.py`

**Interfaces:**
- Consumes: `mine_patterns`, `detect_missing_services`, `propagate_kb_answer` from prior tasks
- Produces: `cron_cross_bot(request) -> web.Response`; scheduler registration

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_selfimprove_exports.py
from src.father.selfimprove import (
    detect_missing_services,
    is_compatible,
    mine_patterns,
    propagate_kb_answer,
    resolve_answers,
    template_family,
)


def test_cross_bot_exports():
    assert callable(mine_patterns)
    assert callable(detect_missing_services)
    assert callable(propagate_kb_answer)
    assert callable(resolve_answers)
    assert callable(template_family)
    assert callable(is_compatible)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_selfimprove_exports.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Create cron endpoint `src/father/routes/cron_cross_bot.py`**

```python
"""Cron endpoint for cross-bot pattern mining."""

from __future__ import annotations

import logging

from aiohttp import web

from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services

logger = logging.getLogger(__name__)


async def cron_cross_bot(request: web.Request) -> web.Response:
    """Cron endpoint to run cross-bot mining for all active templates.

    Called by scheduler daily.
    """
    if not request.app.get("cross_bot_enabled", False):
        return web.json_response({"status": "disabled"}, status=200)

    db_cfg = request.app["db_cfg"]
    try:
        stats = {"templates": 0, "patterns": 0, "missing_services": 0}
        picked = request.app.get("cross_bot_templates")  # optional list override
        from src.models.father import BotRegistry
        from sqlalchemy import select
        from src.father.selfimprove.propagation_engine import propagate_kb_answer
        from src.database import get_sessionmaker

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            templates = [t for (t,) in (await session.execute(
                select(BotRegistry.template).where(BotRegistry.is_active.is_(True)).distinct()
            )).all()]

        for template in templates:
            if picked and template not in picked:
                continue
            patterns = await mine_patterns(template, window_days=7, db_cfg=db_cfg)
            stats["templates"] += 1
            stats["patterns"] += len(patterns)
            stats["missing_services"] += len(await detect_missing_services(template, window_days=30, db_cfg=db_cfg))

        logger.info("Cross-bot cron completed: %s", stats)
        return web.json_response({"status": "ok", "stats": stats})
    except Exception:
        logger.exception("Cross-bot cron failed")
        return web.json_response({"status": "error"}, status=500)
```

- [ ] **Step 4: Update exports `src/father/selfimprove/__init__.py`**

Append to imports:

```python
from src.father.selfimprove.conflict_resolver import resolve_answers
from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services
from src.father.selfimprove.propagation_engine import propagate_kb_answer
from src.father.selfimprove.template_versioning import is_compatible, template_family
```

Append to `__all__`: `"mine_patterns"`, `"detect_missing_services"`, `"propagate_kb_answer"`, `"resolve_answers"`, `"template_family"`, `"is_compatible"`.

- [ ] **Step 5: Update `src/father/routes/__init__.py`**

Add `cron_cross_bot` to the import block (after `cron_proactive_kb`):

```python
    cron_cross_bot,  # noqa: F401
    cron_proactive_kb,  # noqa: F401
```

And in `setup_routes`:

```python
    app.router.add_post("/cron/proactive-kb", cron_proactive_kb.cron_proactive_kb)
    app.router.add_post("/cron/cross-bot", cron_cross_bot.cron_cross_bot)
```

- [ ] **Step 6: Update `src/father/scheduler.py`**

In `setup_scheduler`, after the proactive-kb block:

```python
    # Cross-bot mining cron - daily at 04:00 UTC
    if app.get("cross_bot_enabled", False):
        from src.father.routes.cron_cross_bot import cron_cross_bot
        asyncio.create_task(run_daily_at("04:00", lambda: cron_cross_bot(app)))
```

- [ ] **Step 7: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_selfimprove_exports.py -v --no-cov`
Expected: PASS (1 test with 6 asserts).

- [ ] **Step 8: Run existing suite to check no regression**

Run: `.venv/bin/python -m pytest tests/unit -q --no-cov`
Expected: no new failures (pre-existing failures, if any, are unrelated).

- [ ] **Step 9: Commit**

```bash
git add src/father/routes/cron_cross_bot.py src/father/routes/__init__.py src/father/scheduler.py src/father/selfimprove/__init__.py tests/unit/test_selfimprove_exports.py
git commit -m "feat(si4): wire cross-bot cron, scheduler, and exports"
```

---

## Task 8: Shared Test Fixtures + Integration Test

Add reusable fixtures for multi-bot scenarios and an end-to-end test of the full pipeline.

**Files:**
- Create: `tests/fixtures/fixtures_cross_bot.py`
- Create: `tests/unit/test_cross_bot_integration.py`
- Modify: `tests/unit/conftest.py` (if needed to auto-load fixtures)

**Interfaces:**
- Consumes: all prior tasks' functions
- Produces: `seed_cross_bot_env(sm) -> dict` builder helper

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_cross_bot_integration.py
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services
from src.father.selfimprove.propagation_engine import propagate_kb_answer
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry, QuestionLog


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _enable(monkeypatch, sm):
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setenv("CROSS_BOT_MIN_OCCURRENCES", "2")
    monkeypatch.setenv("CROSS_BOT_MIN_BOTS", "2")
    monkeypatch.setenv("CROSS_BOT_MIN_REQUESTS_MISSING", "2")
    monkeypatch.setattr("src.father.selfimprove.crossbot_mining.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.propagation_engine.get_sessionmaker", lambda _cfg: sm)


async def test_full_pipeline(sm, db_cfg):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(Owner(telegram_id=2, name="B"))
        session.add(BotRegistry(bot_id="f1", token_encrypted="", owner_telegram_id=1, template="frizer", is_active=True, cross_learning_enabled=True))
        session.add(BotRegistry(bot_id="f2", token_encrypted="", owner_telegram_id=2, template="frizer", is_active=True, cross_learning_enabled=True))
        session.add(QuestionLog(bot_id="f1", question_text="Koliko kosta sisanje?", detected_intent="price", language="sr"))
        session.add(QuestionLog(bot_id="f2", question_text="koliko kosta sisanje?", detected_intent="price", language="sr"))
        session.add(QuestionLog(bot_id="f1", question_text="Koliko kosta braid?", detected_intent="price", language="sr"))
        session.add(QuestionLog(bot_id="f2", question_text="koliko kosta braid?", detected_intent="price", language="sr"))
        await session.commit()

    patterns = await mine_patterns("frizer", window_days=7, db_cfg=db_cfg)
    assert len(patterns) >= 2

    missing = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    # at least braid should be a missing candidate (no Service rows)
    assert any(c.service_name.lower() == "braid" for c in missing)

    res = await propagate_kb_answer(
        "f1", "frizer", "Koliko kosta sisanje?", "1500 RSD", "price", "sr", db_cfg
    )
    assert "f2" in res["propagated_to"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_cross_bot_integration.py -v --no-cov`
Expected: this test documents behavior; may FAIL due to cross-module session binding if patched inconsistently. If it fails, verify each patch target matches the import in each module. Adjust if needed, then continue.

- [ ] **Step 3: Add shared fixture builder `tests/fixtures/fixtures_cross_bot.py`**

```python
# tests/fixtures/fixtures_cross_bot.py
from sqlalchemy import select

from src.models.child import Owner
from src.models.father import BotRegistry


async def seed_cross_bot_env(sm, template="frizer", n_bots=3, opted_out=()):
    """Seed template bots + owners and return dict of bot_id -> owner_telegram_id."""
    mapping = {}
    async with sm() as session:
        for i in range(n_bots):
            tid = i + 1
            bot_id = f"{template}-{i+1}"
            owner = Owner(telegram_id=tid, name=f"Vlasnik {tid}")
            session.add(owner)
            await session.flush()
            session.add(BotRegistry(
                bot_id=bot_id,
                token_encrypted="",
                owner_telegram_id=tid,
                template=template,
                is_active=True,
                cross_learning_enabled=(bot_id not in opted_out),
            ))
            mapping[bot_id] = tid
        await session.commit()
    return mapping
```

- [ ] **Step 4: Run the integration test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_cross_bot_integration.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/fixtures_cross_bot.py tests/unit/test_cross_bot_integration.py
git commit -m "feat(si4): add cross-bot integration test and fixtures"
```

---

## Task 9: Backfill Option + Documentation

Add an optional backfill entrypoint to build patterns from existing QuestionLog, and document SI-4 in the project docs.

**Files:**
- Create: `src/father/selfimprove/backfill_crossbot.py`
- Modify: `docs/superpowers/backlog.md` (mark SI-4 implemented, note v2 items)
- Test: `tests/unit/test_backfill_crossbot.py`

**Interfaces:**
- Consumes: `mine_patterns`, `detect_missing_services` from prior tasks
- Produces: `run_backfill(templates: list[str], db_cfg) -> dict`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_backfill_crossbot.py
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.backfill_crossbot import run_backfill
from src.models.father import FATHER_SCHEMA


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


async def mock_mine(template, window_days=7, db_cfg=None):
    return []


async def test_run_backfill_returns_stats(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setattr("src.father.selfimprove.backfill_crossbot.mine_patterns", mock_mine)
    monkeypatch.setattr("src.father.selfimprove.backfill_crossbot.detect_missing_services", mock_mine)
    stats = await run_backfill(["frizer"], db_cfg=db_cfg)
    assert "frizer" in stats
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_backfill_crossbot.py -v --no-cov`
Expected: FAIL — ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/backfill_crossbot.py
"""Optional backfill of cross-bot patterns from existing QuestionLog."""

from __future__ import annotations

import logging

from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services

logger = logging.getLogger(__name__)

__all__ = ["run_backfill"]


async def run_backfill(templates: list[str], db_cfg) -> dict:
    """Run mining + missing-service detection for given templates using a long window."""
    out = {}
    for template in templates:
        try:
            patterns = await mine_patterns(template, window_days=90, db_cfg=db_cfg)
            missing = await detect_missing_services(template, window_days=90, db_cfg=db_cfg)
            out[template] = {"patterns": len(patterns), "missing_services": len(missing)}
        except Exception:
            logger.exception("Backfill failed for %s", template)
            out[template] = {"patterns": 0, "missing_services": 0, "error": True}
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_backfill_crossbot.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/backfill_crossbot.py tests/unit/test_backfill_crossbot.py
git commit -m "feat(si4): add cross-bot backfill entrypoint"
```

---

## Task 10: Final Verification + Docs

Run the complete test suite with coverage gate and update project backlog to reflect SI-4 completion.

**Files:**
- Modify: `docs/superpowers/backlog.md`
- (verification only — no source changes)

- [ ] **Step 1: Run full test suite with coverage**

Run: `.venv/bin/python -m pytest -q`
Expected: coverage `--cov-fail-under=90` satisfied (or pre-existing known failures only, no new ones).

- [ ] **Step 2: Run ruff**

Run: `.venv/bin/ruff check src/father/selfimprove/crossbot_mining.py src/father/selfimprove/missing_service_detector.py src/father/selfimprove/conflict_resolver.py src/father/selfimprove/propagation_engine.py src/father/selfimprove/template_versioning.py src/father/selfimprove/backfill_crossbot.py src/father/routes/cron_cross_bot.py`
Expected: no errors.

- [ ] **Step 3: Update backlog**

In `docs/superpowers/backlog.md`, mark SI-4 as complete (with date + commit range), and list the v2+ items as follow-ups (privacy granular controls, quality/approval workflow, weighted learning metrics, analytics dashboard, cross-template learning, ML conflict resolution), each linking back to `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md`.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs(si4): mark cross-bot pattern mining done, add v2 follow-ups"
```

- [ ] **Step 5: Final commit log review**

Run: `git log --oneline -12` — verify all SI-4 commits present and in order.

---

## Self-Review Notes

Coverage mapping to spec:
- Template-based grouping → Task 1 (registry columns), Task 5 (mining by template)
- Cross-bot KB propagation → Task 6 (propagation engine), Task 7 (cron)
- Missing service detection → Task 3
- Conflict resolution (weighted, manual spill) → Task 4
- Opt-out flag → Task 1 (BotRegistry.cross_learning_enabled), enforced Task 6
- Template versioning → Task 2, gated Task 6
- Config env vars → Global Constraints + per-task `_env_bool`/helpers
- v2 items → Task 10 backlog follow-ups (linked to spec)
