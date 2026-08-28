# SI-1: OutcomeTracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement outcome measurement for applied AI proposals — measure whether applied changes (services, locations, schedules, KB entries) actually reduce repeat client questions.

**Architecture:** Add 4 Alembic migrations (new tables + extend `f_ai_decisions`), 2 SQLAlchemy models in `src/models/father.py`, and 4 new modules under `src/father/selfimprove/` for measurement logic, metrics aggregation, negative outcome alerts, and client feedback. A daily cron job measures outcomes at 1/7/30/90 day windows. Dashboard API endpoints serve aggregated data.

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0 (async), Alembic, aiohttp routes, pytest, numpy (for statistical test)

---

## File Structure

```
alembic/versions/
├── e1a2b3c4d5e6_add_question_log.py                    # Migration 1
├── f2b3c4d5e6f7_add_outcome_measurements.py             # Migration 2
├── a3c4d5e6f7a8_extend_ai_decisions_outcome.py          # Migration 3
└── b4d5e6f7a8b9_add_rollback_info.py                    # Migration 4

src/models/father.py                                      # Add QuestionLog + OutcomeMeasurement models
src/models/__init__.py                                    # Re-export new models

src/father/selfimprove/
├── __init__.py                                           # Update exports
├── detect.py                                             # (existing, no changes)
├── proposals.py                                          # (existing, no changes)
├── apply.py                                              # (existing, no changes)
├── intent.py                                             # NEW: Intent detection (regex + LLM)
├── outcome_tracker.py                                    # NEW: Core measurement logic + backfill
├── metrics.py                                            # NEW: Aggregation functions
├── alerts.py                                             # NEW: Negative outcome alerts
└── feedback.py                                           # NEW: Client feedback collection

src/father/routes/outcomes.py                             # NEW: Dashboard API endpoints

tests/unit/test_outcome_tracker.py                        # NEW
tests/unit/test_intent.py                                 # NEW
tests/unit/test_metrics.py                                # NEW
tests/unit/test_alerts.py                                 # NEW
tests/unit/test_feedback.py                               # NEW
tests/unit/test_outcomes_route.py                         # NEW
```

---

## Task 1: Extend `f_ai_decisions` with outcome columns

**Files:**
- Create: `alembic/versions/a3c4d5e6f7a8_extend_ai_decisions_outcome.py`
- Create: `alembic/versions/b4d5e6f7a8b9_add_rollback_info.py`
- Modify: `src/models/father.py:156-180` (AiDecision model)
- Test: `tests/unit/test_ai_db_models.py`

**Interfaces:**
- Consumes: existing `AiDecision` model, existing migration chain (head = `c8d9e0f1a3b4`)
- Produces: `AiDecision.outcome_status`, `AiDecision.first_measured_at`, `AiDecision.last_measured_at`, `AiDecision.outcome_summary`, `AiDecision.rollback_info` columns

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_ai_db_models.py — append to existing file or create new section
import pytest
from src.models.father import AiDecision


def test_ai_decision_has_outcome_columns():
    cols = {c.name for c in AiDecision.__table__.columns}
    expected = {"outcome_status", "first_measured_at", "last_measured_at", "outcome_summary", "rollback_info"}
    assert expected.issubset(cols), f"Missing columns: {expected - cols}"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_ai_db_models.py::test_ai_decision_has_outcome_columns -v`
Expected: FAIL with `AssertionError: Missing columns: ...`

- [ ] **Step 3: Write Migration 3 — extend `f_ai_decisions`**

```python
# alembic/versions/a3c4d5e6f7a8_extend_ai_decisions_outcome.py
"""extend f_ai_decisions with outcome tracking columns

Revision ID: a3c4d5e6f7a8
Revises: c8d9e0f1a3b4
Create Date: 2026-08-28 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "c8d9e0f1a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.add_column(sa.Column("outcome_status", sa.String(20), server_default="pending"))
        batch_op.add_column(sa.Column("first_measured_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("last_measured_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("outcome_summary", sa.Text(), server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.drop_column("outcome_summary")
        batch_op.drop_column("last_measured_at")
        batch_op.drop_column("first_measured_at")
        batch_op.drop_column("outcome_status")
```

- [ ] **Step 4: Write Migration 4 — add `rollback_info`**

```python
# alembic/versions/b4d5e6f7a8b9_add_rollback_info.py
"""add rollback_info to f_ai_decisions

Revision ID: b4d5e6f7a8b9
Revises: a3c4d5e6f7a8
Create Date: 2026-08-28 10:01:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b4d5e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "a3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.add_column(sa.Column("rollback_info", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.drop_column("rollback_info")
```

- [ ] **Step 5: Add columns to `AiDecision` model**

```python
# src/models/father.py — add these columns to AiDecision class after executed_at (line 179)
    outcome_status: Mapped[str] = mapped_column(String(20), server_default="pending")
    first_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome_summary: Mapped[str] = mapped_column(Text, server_default="{}")
    rollback_info: Mapped[str | None] = mapped_column(Text, nullable=True)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/unit/test_ai_db_models.py::test_ai_decision_has_outcome_columns -v`
Expected: PASS

- [ ] **Step 7: Run alembic upgrade to verify migration**

Run: `alembic upgrade head`
Expected: Migrations apply without error on test.db

- [ ] **Step 8: Commit**

```bash
git add alembic/versions/a3c4d5e6f7a8_extend_ai_decisions_outcome.py alembic/versions/b4d5e6f7a8b9_add_rollback_info.py src/models/father.py tests/unit/test_ai_db_models.py
git commit -m "feat(outcome): extend f_ai_decisions with outcome_status, measurement columns, rollback_info"
```

---

## Task 2: Add `QuestionLog` and `OutcomeMeasurement` tables

**Files:**
- Create: `alembic/versions/e1a2b3c4d5e6_add_question_log.py`
- Create: `alembic/versions/f2b3c4d5e6f7_add_outcome_measurements.py`
- Modify: `src/models/father.py` (add 2 new model classes)
- Modify: `src/models/__init__.py` (re-export new models)
- Test: `tests/unit/test_ai_db_models.py`

**Interfaces:**
- Consumes: existing `BotRegistry` model (FK target), existing `AiDecision` model (FK target)
- Produces: `QuestionLog` model, `OutcomeMeasurement` model — used by Task 3+

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_ai_db_models.py — append
from src.models.father import QuestionLog, OutcomeMeasurement


def test_question_log_model_exists():
    assert QuestionLog.__tablename__ == "f_question_log"
    cols = {c.name for c in QuestionLog.__table__.columns}
    assert {"bot_id", "question_text", "detected_intent", "language"}.issubset(cols)


def test_outcome_measurement_model_exists():
    assert OutcomeMeasurement.__tablename__ == "f_outcome_measurements"
    cols = {c.name for c in OutcomeMeasurement.__table__.columns}
    assert {"decision_id", "metric_type", "metric_value", "outcome_status", "p_value"}.issubset(cols)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_ai_db_models.py::test_question_log_model_exists tests/unit/test_ai_db_models.py::test_outcome_measurement_model_exists -v`
Expected: FAIL with `ImportError: cannot import name 'QuestionLog'`

- [ ] **Step 3: Write Migration 1 — `f_question_log`**

```python
# alembic/versions/e1a2b3c4d5e6_add_question_log.py
"""add f_question_log table for question text tracking

Revision ID: e1a2b3c4d5e6
Revises: b4d5e6f7a8b9
Create Date: 2026-08-28 10:02:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "b4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    op.create_table(
        "f_question_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False),
        sa.Column("event_key", sa.String(64), nullable=True),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("detected_intent", sa.String(50), nullable=True),
        sa.Column("language", sa.String(10), server_default="sr", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    if is_sqlite:
        op.create_index("ix_f_question_log_bot_intent", "f_question_log", ["bot_id", "detected_intent"])
        op.create_index("ix_f_question_log_created", "f_question_log", ["created_at"])
    else:
        op.create_index(
            "ix_f_question_log_bot_intent",
            "f_question_log",
            ["bot_id", "detected_intent"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_question_log_created",
            "f_question_log",
            ["created_at"],
            schema=FATHER_SCHEMA,
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.drop_index("ix_f_question_log_created", table_name="f_question_log")
        op.drop_index("ix_f_question_log_bot_intent", table_name="f_question_log")
    else:
        op.drop_index("ix_f_question_log_created", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_question_log_bot_intent", schema=FATHER_SCHEMA)
    op.drop_table("f_question_log", schema=FATHER_SCHEMA if not is_sqlite else None)
```

- [ ] **Step 4: Write Migration 2 — `f_outcome_measurements`**

```python
# alembic/versions/f2b3c4d5e6f7_add_outcome_measurements.py
"""add f_outcome_measurements table

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-08-28 10:03:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "e1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    op.create_table(
        "f_outcome_measurements",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=True),
        sa.Column("metric_type", sa.String(50), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("measurement_window_days", sa.Integer(), nullable=False),
        sa.Column("sample_before", sa.Integer(), nullable=False),
        sa.Column("sample_after", sa.Integer(), nullable=False),
        sa.Column("p_value", sa.Float(), nullable=True),
        sa.Column("outcome_status", sa.String(20), nullable=True),
        sa.Column(
            "measured_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("details", sa.Text(), server_default="{}", nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    if is_sqlite:
        op.create_index("ix_f_outcome_meas_decision", "f_outcome_measurements", ["decision_id"])
        op.create_index("ix_f_outcome_meas_bot", "f_outcome_measurements", ["bot_id"])
        op.create_index("ix_f_outcome_meas_status", "f_outcome_measurements", ["outcome_status"])
    else:
        op.create_index(
            "ix_f_outcome_meas_decision",
            "f_outcome_measurements",
            ["decision_id"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_outcome_meas_bot",
            "f_outcome_measurements",
            ["bot_id"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_outcome_meas_status",
            "f_outcome_measurements",
            ["outcome_status"],
            schema=FATHER_SCHEMA,
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.drop_index("ix_f_outcome_meas_status", table_name="f_outcome_measurements")
        op.drop_index("ix_f_outcome_meas_bot", table_name="f_outcome_measurements")
        op.drop_index("ix_f_outcome_meas_decision", table_name="f_outcome_measurements")
    else:
        op.drop_index("ix_f_outcome_meas_status", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_outcome_meas_bot", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_outcome_meas_decision", schema=FATHER_SCHEMA)
    op.drop_table("f_outcome_measurements", schema=FATHER_SCHEMA if not is_sqlite else None)
```

- [ ] **Step 5: Add `QuestionLog` and `OutcomeMeasurement` models**

```python
# src/models/father.py — append after BotEvent class (after line 235)
import json as _json  # add at top of file if not already imported


class QuestionLog(Base, IdentifiedMixin):
    __tablename__ = "f_question_log"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    detected_intent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    language: Mapped[str] = mapped_column(String(10), server_default="sr")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OutcomeMeasurement(Base, IdentifiedMixin):
    __tablename__ = "f_outcome_measurements"
    __table_args__ = {"schema": FATHER_SCHEMA}

    decision_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    metric_type: Mapped[str] = mapped_column(String(50), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    measurement_window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_before: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_after: Mapped[int] = mapped_column(Integer, nullable=False)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    details: Mapped[str] = mapped_column(Text, server_default="{}")
```

- [ ] **Step 6: Update `src/models/__init__.py` to re-export**

```python
# src/models/__init__.py — add to the father imports block
from src.models.father import (
    # ... existing imports ...
    OutcomeMeasurement,
    QuestionLog,
)
# add to __all__ list
    "OutcomeMeasurement",
    "QuestionLog",
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/unit/test_ai_db_models.py -v`
Expected: PASS

- [ ] **Step 8: Run alembic upgrade to verify migrations**

Run: `alembic upgrade head`
Expected: Migrations apply without error

- [ ] **Step 9: Commit**

```bash
git add alembic/versions/e1a2b3c4d5e6_add_question_log.py alembic/versions/f2b3c4d5e6f7_add_outcome_measurements.py src/models/father.py src/models/__init__.py tests/unit/test_ai_db_models.py
git commit -m "feat(outcome): add QuestionLog and OutcomeMeasurement tables + models"
```

---

## Task 3: Intent detection (`intent.py`)

**Files:**
- Create: `src/father/selfimprove/intent.py`
- Test: `tests/unit/test_intent.py`

**Interfaces:**
- Consumes: (none — pure logic, no DB dependency)
- Produces: `detect_intent(text: str) -> str` — returns one of `"price"`, `"location"`, `"schedule"`, `"kb"`, `"other"`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_intent.py
import pytest
from src.father.selfimprove.intent import detect_intent


def test_detect_price_intent():
    assert detect_intent("koliko kosta friziranje") == "price"
    assert detect_intent("cena usluge") == "price"
    assert detect_intent("how much does it cost") == "price"


def test_detect_location_intent():
    assert detect_intent("gde se nalazite") == "location"
    assert detect_intent("koja je adresa") == "location"
    assert detect_intent("where are you located") == "location"


def test_detect_schedule_intent():
    assert detect_intent("kada radite") == "schedule"
    assert detect_intent("radno vreme") == "schedule"
    assert detect_intent("what are your opening hours") == "schedule"


def test_detect_other_intent():
    assert detect_intent("zdravo") == "other"
    assert detect_intent("hello") == "other"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_intent.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.father.selfimprove.intent'`

- [ ] **Step 3: Implement `intent.py`**

```python
# src/father/selfimprove/intent.py
"""Intent detection for client questions — regex-first, deterministic."""

from __future__ import annotations

import re

__all__ = ["detect_intent"]

# Regex patterns — order matters (first match wins)
_PRICE_PATTERNS = [
    re.compile(r"koliko\s+(ko[šs]ta|iznosi|je|stoji)", re.IGNORECASE),
    re.compile(r"cena\b", re.IGNORECASE),
    re.compile(r"price\b", re.IGNORECASE),
    re.compile(r"how much", re.IGNORECASE),
    re.compile(r"koliko\s+je", re.IGNORECASE),
]

_LOCATION_PATTERNS = [
    re.compile(r"gde\s+(se\s+)?nalazi(te)?", re.IGNORECASE),
    re.compile(r"koja\s+je\s+adresa", re.IGNORECASE),
    re.compile(r"adresa\b", re.IGNORECASE),
    re.compile(r"where\s+(are\s+you|is|located)", re.IGNORECASE),
    re.compile(r"lokacija\b", re.IGNORECASE),
]

_SCHEDULE_PATTERNS = [
    re.compile(r"kada\s+radi(te)?", re.IGNORECASE),
    re.compile(r"radno\s+vreme", re.IGNORECASE),
    re.compile(r"od\s+kad\s+do\s+kad", re.IGNORECASE),
    re.compile(r"(opening|business)\s+hours", re.IGNORECASE),
    re.compile(r"kad\s+otvarate", re.IGNORECASE),
    re.compile(r"kad\s+zatvarate", re.IGNORECASE),
]


def detect_intent(text: str) -> str:
    """Detect client question intent from text.

    Returns one of: 'price', 'location', 'schedule', 'other'
    """
    for pattern in _PRICE_PATTERNS:
        if pattern.search(text):
            return "price"
    for pattern in _LOCATION_PATTERNS:
        if pattern.search(text):
            return "location"
    for pattern in _SCHEDULE_PATTERNS:
        if pattern.search(text):
            return "schedule"
    return "other"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_intent.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/intent.py tests/unit/test_intent.py
git commit -m "feat(outcome): add intent detection for question_log (regex-first)"
```

---

## Task 4: Core outcome tracker (`outcome_tracker.py`)

**Files:**
- Create: `src/father/selfimprove/outcome_tracker.py`
- Test: `tests/unit/test_outcome_tracker.py`

**Interfaces:**
- Consumes: `AiDecision` model, `BotEvent` model (existing), `QuestionLog` model (from Task 2), `detect_intent` from Task 3
- Produces: `measure_outcome(decision_id, window_days) -> OutcomeMeasurement | None`, `get_decisions_ready_for_measurement(window_days) -> list[AiDecision]`, `backfill_all(windows, min_sample) -> list[OutcomeMeasurement]`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_outcome_tracker.py
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch, MagicMock

from src.father.selfimprove.outcome_tracker import (
    measure_outcome,
    get_decisions_ready_for_measurement,
    _count_questions_before,
    _count_questions_after,
    _classify_outcome,
)


def test_classify_outcome_improved():
    assert _classify_outcome(reduction=0.35, p_value=0.01) == "improved"


def test_classify_outcome_worsened():
    assert _classify_outcome(reduction=-0.25, p_value=0.01) == "worsened"


def test_classify_outcome_no_change():
    assert _classify_outcome(reduction=0.05, p_value=0.30) == "no_change"


def test_classify_outcome_insufficient_data():
    assert _classify_outcome(reduction=0.5, p_value=0.01, before_count=3) == "insufficient_data"


def test_get_windows_from_env():
    with patch.dict("os.environ", {"OUTCOME_WINDOWS_DAYS": "1,7,30"}):
        from src.father.selfimprove.outcome_tracker import get_windows
        assert get_windows() == [1, 7, 30]


def test_get_windows_default():
    import os
    os.environ.pop("OUTCOME_WINDOWS_DAYS", None)
    from src.father.selfimprove.outcome_tracker import get_windows
    assert get_windows() == [1, 7, 30, 90]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_outcome_tracker.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.father.selfimprove.outcome_tracker'`

- [ ] **Step 3: Implement `outcome_tracker.py`**

```python
# src/father/selfimprove/outcome_tracker.py
"""Core outcome measurement logic for applied AI proposals."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import (
    AiDecision,
    BotEvent,
    FATHER_SCHEMA,
    OutcomeMeasurement,
    QuestionLog,
)

logger = logging.getLogger(__name__)

__all__ = [
    "measure_outcome",
    "get_decisions_ready_for_measurement",
    "backfill_all",
    "get_windows",
    "MIN_SAMPLE_SIZE",
]

MIN_SAMPLE_SIZE = int(os.environ.get("OUTCOME_MIN_SAMPLE_SIZE", "5"))
SIGNIFICANCE_THRESHOLD = float(os.environ.get("OUTCOME_SIGNIFICANCE_THRESHOLD", "0.05"))
IMPROVEMENT_THRESHOLD = float(os.environ.get("OUTCOME_IMPROVEMENT_THRESHOLD", "0.10"))


def get_windows() -> list[int]:
    raw = os.environ.get("OUTCOME_WINDOWS_DAYS", "1,7,30,90")
    return [int(w.strip()) for w in raw.split(",") if w.strip()]


def _now_aware() -> datetime:
    return datetime.now(timezone.utc)


def _classify_outcome(
    reduction: float,
    p_value: float,
    before_count: int = 999,
) -> str:
    if before_count < MIN_SAMPLE_SIZE:
        return "insufficient_data"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction > IMPROVEMENT_THRESHOLD:
        return "improved"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction < -IMPROVEMENT_THRESHOLD:
        return "worsened"
    return "no_change"


def _proportion_z_test(count_before: int, count_after: int) -> float:
    """Two-proportion z-test. Returns p-value (two-tailed).

    H0: p_before == p_after (no change in question rate)
    """
    import math

    n1 = max(count_before + count_after, 1)
    n2 = max(count_before + count_after, 1)
    p1 = count_before / n1 if n1 else 0
    p2 = count_after / n2 if n2 else 0
    p_pool = (count_before + count_after) / (n1 + n2) if (n1 + n2) else 0

    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2)) if (n1 + n2) else 1
    if se == 0:
        return 1.0
    z = (p1 - p2) / se
    # Approximate two-tailed p-value from z
    return 2 * (1 - _norm_cdf(abs(z)))


def _norm_cdf(x: float) -> float:
    """Approximate standard normal CDF."""
    import math
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _get_intent_for_decision(decision: AiDecision) -> str | None:
    details = _parse_json(decision.details)
    gap_type = details.get("gap_type")
    mapping = {
        "service": "price",
        "location": "location",
        "schedule_override": "schedule",
        "kb_answer": None,  # kb uses exact match, not intent
    }
    return mapping.get(gap_type)


def _get_bot_id_for_decision(decision: AiDecision) -> str:
    """Extract source bot id from decision details (source_bot_id) or gap_key."""
    details = _parse_json(decision.details)
    source_bot_id = details.get("source_bot_id")
    if source_bot_id:
        return str(source_bot_id)
    # Fallback: gap_key format is "bot_id:gap_type:name"
    gap_key = decision.gap_key or ""
    if ":" in gap_key:
        return gap_key.split(":", 1)[0]
    return ""


def _parse_json(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


async def _count_questions_before(
    session, bot_id: str, executed_at: datetime, window_days: int, intent: str | None
) -> int:
    start = executed_at - timedelta(days=window_days)
    end = executed_at
    query = select(func.count(QuestionLog.id)).where(
        QuestionLog.bot_id == bot_id,
        QuestionLog.created_at >= start,
        QuestionLog.created_at < end,
    )
    if intent:
        query = query.where(QuestionLog.detected_intent == intent)
    result = await session.execute(query)
    return result.scalar() or 0


async def _count_questions_after(
    session, bot_id: str, executed_at: datetime, window_days: int, intent: str | None
) -> int:
    start = executed_at
    end = executed_at + timedelta(days=window_days)
    query = select(func.count(QuestionLog.id)).where(
        QuestionLog.bot_id == bot_id,
        QuestionLog.created_at >= start,
        QuestionLog.created_at < end,
    )
    if intent:
        query = query.where(QuestionLog.detected_intent == intent)
    result = await session.execute(query)
    return result.scalar() or 0


async def measure_outcome(
    decision_id: int,
    window_days: int,
    db_cfg: DatabaseConfig | None = None,
) -> OutcomeMeasurement | None:
    """Measure outcome for a single decision at a given window."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        decision = await session.get(AiDecision, decision_id)
        if not decision or not decision.executed_at:
            return None

        after_end = decision.executed_at + timedelta(days=window_days)
        if after_end > _now_aware():
            return None

        intent = _get_intent_for_decision(decision)
        bot_id = _get_bot_id_for_decision(decision)
        before_count = await _count_questions_before(
            session, bot_id, decision.executed_at, window_days, intent
        )
        after_count = await _count_questions_after(
            session, bot_id, decision.executed_at, window_days, intent
        )

        if before_count < MIN_SAMPLE_SIZE:
            status = "insufficient_data"
            reduction = 0.0
            p_val = 1.0
        else:
            reduction = (before_count - after_count) / before_count
            p_val = _proportion_z_test(before_count, after_count)
            status = _classify_outcome(reduction, p_val, before_count)

        details = {
            "before_count": before_count,
            "after_count": after_count,
            "intent": intent,
        }

        measurement = OutcomeMeasurement(
            decision_id=decision_id,
            bot_id=bot_id,
            metric_type="question_reduction",
            metric_value=reduction,
            measurement_window_days=window_days,
            sample_before=before_count,
            sample_after=after_count,
            p_value=p_val,
            outcome_status=status,
            details=json.dumps(details),
        )
        session.add(measurement)

        # Update decision's outcome_status to latest window
        decision.outcome_status = status
        decision.last_measured_at = _now_aware()
        if not decision.first_measured_at:
            decision.first_measured_at = _now_aware()

        await session.commit()
        return measurement


async def get_decisions_ready_for_measurement(
    window_days: int,
    db_cfg: DatabaseConfig | None = None,
) -> list[AiDecision]:
    """Get applied decisions where executed_at + window <= now."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    cutoff = _now_aware() - timedelta(days=window_days)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision).where(
                AiDecision.status == "applied",
                AiDecision.executed_at.isnot(None),
                AiDecision.executed_at <= cutoff,
            )
        )
        return list(result.scalars().all())


async def backfill_all(
    windows: list[int] | None = None,
    min_sample: int = MIN_SAMPLE_SIZE,
    db_cfg: DatabaseConfig | None = None,
) -> list[OutcomeMeasurement]:
    """Backfill measurements for all applied decisions."""
    if windows is None:
        windows = get_windows()
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    results = []
    for window in windows:
        decisions = await get_decisions_ready_for_measurement(window, db_cfg)
        for d in decisions:
            m = await measure_outcome(d.id, window, db_cfg)
            if m:
                results.append(m)
    return results


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_outcome_tracker.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/outcome_tracker.py tests/unit/test_outcome_tracker.py
git commit -m "feat(outcome): core outcome_tracker with measure_outcome, backfill, z-test"
```

---

## Task 5: Metrics aggregation (`metrics.py`)

**Files:**
- Create: `src/father/selfimprove/metrics.py`
- Test: `tests/unit/test_metrics.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement` model (from Task 2), `AiDecision` model
- Produces: `get_outcomes_summary(bot_id) -> dict`, `get_outcomes_by_gap_type(bot_id) -> dict`, `get_recent_outcomes(bot_id, days) -> list`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_metrics.py
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch, MagicMock

from src.father.selfimprove.metrics import (
    format_outcome_summary,
    get_recent_outcomes,
)


def test_format_outcome_summary():
    data = {
        "total_decisions": 10,
        "measured": 8,
        "improved": 5,
        "no_change": 2,
        "worsened": 1,
        "insufficient_data": 2,
    }
    result = format_outcome_summary(data)
    assert "10" in result
    assert "5" in result
    assert "improved" in result.lower() or "poboljšano" in result.lower()


def test_format_outcome_summary_empty():
    result = format_outcome_summary({})
    assert result  # should return some default text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_metrics.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `metrics.py`**

```python
# src/father/selfimprove/metrics.py
"""Aggregation functions for outcome measurements."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import AiDecision, FATHER_SCHEMA, OutcomeMeasurement

__all__ = [
    "get_outcomes_summary",
    "get_outcomes_by_gap_type",
    "get_recent_outcomes",
    "format_outcome_summary",
]


async def get_outcomes_summary(bot_id: str, db_cfg: DatabaseConfig | None = None) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_q = select(func.count(AiDecision.id)).where(
            AiDecision.details.contains(f'"source_bot_id": "{bot_id}"'),
            AiDecision.status == "applied",
        )
        total = (await session.execute(total_q)).scalar() or 0

        measured_q = (
            select(OutcomeMeasurement.outcome_status, func.count(OutcomeMeasurement.id))
            .where(OutcomeMeasurement.bot_id == bot_id)
            .group_by(OutcomeMeasurement.outcome_status)
        )
        rows = (await session.execute(measured_q)).all()
        by_status = {r[0]: r[1] for r in rows}

        return {
            "total_decisions": total,
            "measured": sum(by_status.values()),
            "improved": by_status.get("improved", 0),
            "no_change": by_status.get("no_change", 0),
            "worsened": by_status.get("worsened", 0),
            "insufficient_data": by_status.get("insufficient_data", 0),
        }


async def get_outcomes_by_gap_type(bot_id: str, db_cfg: DatabaseConfig | None = None) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(
                AiDecision.details,
                OutcomeMeasurement.outcome_status,
                func.count(OutcomeMeasurement.id),
            )
            .join(OutcomeMeasurement, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(AiDecision.details.contains(f'"source_bot_id": "{bot_id}"'))
            .group_by(AiDecision.details, OutcomeMeasurement.outcome_status)
        )
        rows = (await session.execute(q)).all()
        result: dict[str, dict[str, int]] = {}
        for details_raw, status, count in rows:
            try:
                details = json.loads(details_raw) if isinstance(details_raw, str) else {}
            except Exception:
                details = {}
            gap_type = details.get("gap_type", "unknown")
            if gap_type not in result:
                result[gap_type] = {}
            result[gap_type][status] = count
        return result


async def get_recent_outcomes(
    bot_id: str, days: int = 7, db_cfg: DatabaseConfig | None = None
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(OutcomeMeasurement, AiDecision.summary)
            .join(AiDecision, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(
                OutcomeMeasurement.bot_id == bot_id,
                OutcomeMeasurement.measured_at >= cutoff,
            )
            .order_by(OutcomeMeasurement.measured_at.desc())
        )
        rows = (await session.execute(q)).all()
        return [
            {
                "decision_id": m.decision_id,
                "summary": summary or "",
                "metric_type": m.metric_type,
                "metric_value": m.metric_value,
                "window_days": m.measurement_window_days,
                "outcome_status": m.outcome_status,
                "p_value": m.p_value,
                "measured_at": m.measured_at.isoformat() if m.measured_at else None,
            }
            for m, summary in rows
        ]


def format_outcome_summary(data: dict) -> str:
    total = data.get("total_decisions", 0)
    improved = data.get("improved", 0)
    no_change = data.get("no_change", 0)
    worsened = data.get("worsened", 0)
    insufficient = data.get("insufficient_data", 0)
    measured = data.get("measured", 0)

    if total == 0:
        return "Nema merenih predloga."

    lines = [
        f"📊 Ukupno primenjenih: {total}",
        f"   ✅ Poboljšano: {improved}",
        f"   ➖ Bez promene: {no_change}",
        f"   ⚠️ Pogoršano: {worsened}",
        f"   📭 Nedovoljno podataka: {insufficient}",
    ]
    return "\n".join(lines)


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_metrics.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/metrics.py tests/unit/test_metrics.py
git commit -m "feat(outcome): metrics aggregation — summary, by_gap_type, recent, format"
```

---

## Task 6: Negative outcome alerts (`alerts.py`)

**Files:**
- Create: `src/father/selfimprove/alerts.py`
- Test: `tests/unit/test_alerts.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement` model (from Task 2), `measure_outcome` from Task 4
- Produces: `check_negative_outcomes(bot_id) -> list[dict]`, `try_auto_rollback(decision_id, db_cfg) -> bool`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_alerts.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from src.father.selfimprove.alerts import (
    should_alert,
    should_rollback,
    format_alert_message,
)


def test_should_alert_worsened():
    assert should_alert("worsened", p_value=0.01) is True


def test_should_alert_improved():
    assert should_alert("improved", p_value=0.01) is False


def test_should_alert_no_change():
    assert should_alert("no_change", p_value=0.3) is False


def test_should_rollback_enabled_and_strong():
    assert should_rollback("worsened", p_value=0.005, auto_rollback=True) is True


def test_should_rollback_disabled():
    assert should_rollback("worsened", p_value=0.005, auto_rollback=False) is False


def test_should_rollback_weak_evidence():
    assert should_rollback("worsened", p_value=0.03, auto_rollback=True) is False


def test_format_alert_message():
    msg = format_alert_message(
        decision_id=42,
        metric_type="question_reduction",
        metric_value=-0.35,
        p_value=0.003,
        bot_id="bot_123",
    )
    assert "42" in msg
    assert "bot_123" in msg
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_alerts.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `alerts.py`**

```python
# src/father/selfimprove/alerts.py
"""Negative outcome alerts and optional auto-rollback."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import AiDecision, AiDecisionLog, FATHER_SCHEMA, OutcomeMeasurement

logger = logging.getLogger(__name__)

__all__ = [
    "check_negative_outcomes",
    "try_auto_rollback",
    "should_alert",
    "should_rollback",
    "format_alert_message",
]

_ROLLBACK_P_THRESHOLD = 0.01


def should_alert(outcome_status: str, p_value: float) -> bool:
    return outcome_status == "worsened"


def should_rollback(outcome_status: str, p_value: float, auto_rollback: bool) -> bool:
    return (
        auto_rollback
        and outcome_status == "worsened"
        and p_value is not None
        and p_value < _ROLLBACK_P_THRESHOLD
    )


def format_alert_message(
    decision_id: int,
    metric_type: str,
    metric_value: float,
    p_value: float | None,
    bot_id: str,
) -> str:
    pct = f"{metric_value:.1%}" if metric_value is not None else "N/A"
    p_str = f"{p_value:.3f}" if p_value is not None else "N/A"
    return (
        f"⚠️ Negativan ishod predloga\n"
        f"Decision #{decision_id} | Bot: {bot_id}\n"
        f"Metrika: {metric_type} | Vrednost: {pct}\n"
        f"p-value: {p_str}"
    )


async def check_negative_outcomes(
    bot_id: str | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    """Find recent worsened measurements and return alert info."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = select(OutcomeMeasurement).where(
            OutcomeMeasurement.outcome_status == "worsened"
        )
        if bot_id:
            q = q.where(OutcomeMeasurement.bot_id == bot_id)
        result = await session.execute(q)
        measurements = result.scalars().all()

        alerts = []
        for m in measurements:
            if should_alert(m.outcome_status, m.p_value):
                msg = format_alert_message(
                    decision_id=m.decision_id,
                    metric_type=m.metric_type,
                    metric_value=m.metric_value,
                    p_value=m.p_value,
                    bot_id=m.bot_id,
                )
                alerts.append(
                    {
                        "measurement_id": m.id,
                        "decision_id": m.decision_id,
                        "bot_id": m.bot_id,
                        "message": msg,
                    }
                )
                logger.warning(msg)
        return alerts


async def try_auto_rollback(
    decision_id: int,
    db_cfg: DatabaseConfig | None = None,
) -> bool:
    """Attempt auto-rollback if enabled and evidence is strong."""
    auto_rollback = os.environ.get("AUTO_ROLLBACK_ENABLED", "false").lower() == "true"
    if not auto_rollback:
        return False

    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get latest worsened measurement for this decision
        q = (
            select(OutcomeMeasurement)
            .where(
                OutcomeMeasurement.decision_id == decision_id,
                OutcomeMeasurement.outcome_status == "worsened",
            )
            .order_by(OutcomeMeasurement.measured_at.desc())
            .limit(1)
        )
        result = await session.execute(q)
        measurement = result.scalar_one_or_none()
        if not measurement:
            return False

        if not should_rollback("worsened", measurement.p_value, auto_rollback):
            return False

        decision = await session.get(AiDecision, decision_id)
        if not decision:
            return False

        rollback_info = {
            "action": "disable_proposal",
            "target_id": decision_id,
            "reason": "outcome_worsened",
            "triggered_by": "outcome_tracker",
            "triggered_at": datetime.now(timezone.utc).isoformat(),
        }
        decision.rollback_info = json.dumps(rollback_info)
        decision.status = "rolled_back"

        session.add(
            AiDecisionLog(
                decision_id=decision_id,
                event_type="auto_rollback",
                previous_status="applied",
                new_status="rolled_back",
                actor="outcome_tracker",
                notes=f"p={measurement.p_value:.3f}, reduction={measurement.metric_value:.1%}",
            )
        )
        await session.commit()
        logger.warning("Auto-rollback executed for decision %d", decision_id)
        return True


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_alerts.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/alerts.py tests/unit/test_alerts.py
git commit -m "feat(outcome): negative outcome alerts + auto-rollback on worsened"
```

---

## Task 7: Client feedback collection (`feedback.py`)

**Files:**
- Create: `src/father/selfimprove/feedback.py`
- Test: `tests/unit/test_feedback.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement` model (from Task 2)
- Produces: `store_feedback(bot_id, feedback_type, score, decision_id) -> OutcomeMeasurement`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_feedback.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from src.father.selfimprove.feedback import (
    validate_feedback_type,
    validate_score,
    format_feedback_stored,
)


def test_validate_feedback_type_booking():
    assert validate_feedback_type("booking") is True


def test_validate_feedback_type_visit():
    assert validate_feedback_type("visit") is True


def test_validate_feedback_type_invalid():
    assert validate_feedback_type("invalid") is False


def test_validate_score_valid():
    assert validate_score(3) is True
    assert validate_score(1) is True
    assert validate_score(5) is True


def test_validate_score_invalid():
    assert validate_score(0) is False
    assert validate_score(6) is False
    assert validate_score(-1) is False


def test_format_feedback_stored():
    result = format_feedback_stored("booking", 4)
    assert "booking" in result.lower() or "booking" in result
    assert "4" in result
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_feedback.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `feedback.py`**

```python
# src/father/selfimprove/feedback.py
"""Client feedback collection for outcome measurement."""

from __future__ import annotations

import json
import logging

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, OutcomeMeasurement

logger = logging.getLogger(__name__)

__all__ = [
    "store_feedback",
    "validate_feedback_type",
    "validate_score",
    "format_feedback_stored",
]

VALID_FEEDBACK_TYPES = {"booking", "visit"}
MIN_SCORE = 1
MAX_SCORE = 5


def validate_feedback_type(feedback_type: str) -> bool:
    return feedback_type in VALID_FEEDBACK_TYPES


def validate_score(score: int) -> bool:
    return MIN_SCORE <= score <= MAX_SCORE


def format_feedback_stored(feedback_type: str, score: int) -> str:
    return f"Feedback ({feedback_type}): {score}/5"


async def store_feedback(
    bot_id: str,
    feedback_type: str,
    score: int,
    decision_id: int | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> OutcomeMeasurement | None:
    """Store client feedback as an outcome measurement."""
    if not validate_feedback_type(feedback_type):
        logger.warning("Invalid feedback_type: %s", feedback_type)
        return None
    if not validate_score(score):
        logger.warning("Invalid score: %s", score)
        return None

    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    details = json.dumps({"feedback_type": feedback_type})

    measurement = OutcomeMeasurement(
        decision_id=decision_id or 0,
        bot_id=bot_id,
        metric_type="feedback_score",
        metric_value=float(score),
        measurement_window_days=0,  # immediate
        sample_before=0,
        sample_after=0,
        p_value=None,
        outcome_status="feedback",
        details=details,
    )

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(measurement)
        await session.commit()
        logger.info("Feedback stored: bot=%s type=%s score=%d", bot_id, feedback_type, score)
        return measurement


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_feedback.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/feedback.py tests/unit/test_feedback.py
git commit -m "feat(outcome): client feedback collection (booking + visit flows)"
```

---

## Task 8: Dashboard API routes (`outcomes.py`)

**Files:**
- Create: `src/father/routes/outcomes.py`
- Modify: `src/father/routes/__init__.py` (register new routes)
- Test: `tests/unit/test_outcomes_route.py`

**Interfaces:**
- Consumes: `get_outcomes_summary`, `get_outcomes_by_gap_type`, `get_recent_outcomes` from `metrics.py` (Task 5)
- Produces: `GET /outcomes/{bot_id}`, `GET /outcomes/{bot_id}/decisions/{decision_id}`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_outcomes_route.py
import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, unittest_run_loop
from unittest.mock import AsyncMock, patch, MagicMock

from src.father.routes.outcomes import build_outcomes_app


@pytest.fixture
def mock_summary():
    return {
        "total_decisions": 10,
        "measured": 8,
        "improved": 5,
        "no_change": 2,
        "worsened": 1,
        "insufficient_data": 2,
    }


def test_build_outcomes_app():
    app = build_outcomes_app()
    assert isinstance(app, web.Application)
    routes = [r.resource.canonical for r in app.router.resources()]
    assert any("outcomes" in r for r in routes)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_outcomes_route.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `outcomes.py`**

```python
# src/father/routes/outcomes.py
"""Dashboard API routes for outcome measurements."""

from __future__ import annotations

import logging
from aiohttp import web

from src.father.selfimprove.metrics import (
    get_outcomes_by_gap_type,
    get_outcomes_summary,
    get_recent_outcomes,
    format_outcome_summary,
)

logger = logging.getLogger(__name__)

__all__ = ["build_outcomes_app"]


async def handle_outcomes_summary(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    try:
        summary = await get_outcomes_summary(bot_id)
        by_gap = await get_outcomes_by_gap_type(bot_id)
        recent = await get_recent_outcomes(bot_id, days=30)
        return web.json_response(
            {
                "bot_id": bot_id,
                "summary": summary,
                "by_gap_type": by_gap,
                "recent_measurements": recent[:20],
            }
        )
    except Exception:
        logger.exception("Failed to get outcomes for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


async def handle_decision_measurements(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    decision_id = int(request.match_info["decision_id"])
    try:
        from sqlalchemy import select
        from src.database import get_sessionmaker
        from src.models.father import AiDecision, OutcomeMeasurement, FATHER_SCHEMA
        from src.config import DatabaseConfig, load_config

        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host,
            port=default_cfg.database.port,
            user=default_cfg.database.user,
            password=default_cfg.database.password,
            database=default_cfg.database.database,
            db_schema=FATHER_SCHEMA,
        )
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            q = (
                select(OutcomeMeasurement)
                .where(OutcomeMeasurement.decision_id == decision_id)
                .order_by(OutcomeMeasurement.measurement_window_days)
            )
            result = await session.execute(q)
            measurements = result.scalars().all()

            return web.json_response(
                {
                    "decision_id": decision_id,
                    "measurements": [
                        {
                            "window_days": m.measurement_window_days,
                            "metric_value": m.metric_value,
                            "status": m.outcome_status,
                            "p_value": m.p_value,
                        }
                        for m in measurements
                    ],
                }
            )
    except Exception:
        logger.exception("Failed to get measurements for decision %d", decision_id)
        return web.json_response({"error": "internal error"}, status=500)


def build_outcomes_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/outcomes/{bot_id}", handle_outcomes_summary)
    app.router.add_get(
        "/outcomes/{bot_id}/decisions/{decision_id}",
        handle_decision_measurements,
    )
    return app
```

- [ ] **Step 4: Register routes in `__init__.py`**

```python
# src/father/routes/__init__.py — add import and route registration
from src.father.routes.outcomes import build_outcomes_app

# In the route registration function (find where other routes are added):
#   app.merge(build_outcomes_app())
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/unit/test_outcomes_route.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/father/routes/outcomes.py src/father/routes/__init__.py tests/unit/test_outcomes_route.py
git commit -m "feat(outcome): dashboard API routes — /outcomes/{bot_id} and decision detail"
```

---

## Task 9: Update `selfimprove/__init__.py` exports

**Files:**
- Modify: `src/father/selfimprove/__init__.py`

**Interfaces:**
- Consumes: all modules from Tasks 3-7
- Produces: public API of the selfimprove package

- [ ] **Step 1: Update `__init__.py`**

```python
# src/father/selfimprove/__init__.py
from src.father.selfimprove.detect import GapProposal, detect_gap
from src.father.selfimprove.intent import detect_intent
from src.father.selfimprove.outcome_tracker import (
    measure_outcome,
    get_decisions_ready_for_measurement,
    backfill_all,
    get_windows,
)
from src.father.selfimprove.metrics import (
    get_outcomes_summary,
    get_outcomes_by_gap_type,
    get_recent_outcomes,
    format_outcome_summary,
)
from src.father.selfimprove.alerts import (
    check_negative_outcomes,
    try_auto_rollback,
)
from src.father.selfimprove.feedback import store_feedback

__all__ = [
    "GapProposal",
    "detect_gap",
    "detect_intent",
    "measure_outcome",
    "get_decisions_ready_for_measurement",
    "backfill_all",
    "get_windows",
    "get_outcomes_summary",
    "get_outcomes_by_gap_type",
    "get_recent_outcomes",
    "format_outcome_summary",
    "check_negative_outcomes",
    "try_auto_rollback",
    "store_feedback",
]
```

- [ ] **Step 2: Verify imports work**

Run: `python -c "from src.father.selfimprove import detect_intent, measure_outcome, store_feedback; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add src/father/selfimprove/__init__.py
git commit -m "feat(outcome): update selfimprove package exports with new modules"
```

---

## Task 10: Daily cron job (measurement scheduler)

**Files:**
- Modify: `src/crews/father/monitor.py` or create `src/father/selfimprove/scheduler.py`
- Test: (integration test or manual verification)

**Interfaces:**
- Consumes: `get_decisions_ready_for_measurement`, `measure_outcome`, `check_negative_outcomes`, `try_auto_rollback` from Tasks 4, 6
- Produces: daily measurement job that runs at 02:00 UTC

- [ ] **Step 1: Create scheduler module**

```python
# src/father/selfimprove/scheduler.py
"""Daily cron job for outcome measurement."""

from __future__ import annotations

import logging

from src.father.selfimprove.alerts import check_negative_outcomes, try_auto_rollback
from src.father.selfimprove.outcome_tracker import (
    get_decisions_ready_for_measurement,
    get_windows,
    measure_outcome,
)

logger = logging.getLogger(__name__)

__all__ = ["daily_outcome_job"]


async def daily_outcome_job() -> dict:
    """Run daily outcome measurements for all applied decisions.

    Returns summary dict with counts per window.
    """
    windows = get_windows()
    summary: dict[str, int] = {"measured": 0, "skipped": 0, "errors": 0}

    for window in windows:
        try:
            decisions = await get_decisions_ready_for_measurement(window)
            for d in decisions:
                try:
                    m = await measure_outcome(d.id, window)
                    if m:
                        summary["measured"] += 1
                    else:
                        summary["skipped"] += 1
                except Exception:
                    logger.exception("Error measuring decision %d window %d", d.id, window)
                    summary["errors"] += 1
        except Exception:
            logger.exception("Error getting decisions for window %d", window)
            summary["errors"] += 1

    # Check for negative outcomes and alert
    try:
        alerts = await check_negative_outcomes()
        if alerts:
            logger.warning("Found %d negative outcome alerts", len(alerts))
            for alert in alerts:
                await try_auto_rollback(alert["decision_id"])
    except Exception:
        logger.exception("Error checking negative outcomes")

    logger.info("Daily outcome job complete: %s", summary)
    return summary
```

- [ ] **Step 2: Verify module loads**

Run: `python -c "from src.father.selfimprove.scheduler import daily_outcome_job; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add src/father/selfimprove/scheduler.py
git commit -m "feat(outcome): daily measurement scheduler job"
```

---

## Task 11: Run full test suite and verify

- [ ] **Step 1: Run all outcome-related tests**

Run: `pytest tests/unit/test_intent.py tests/unit/test_outcome_tracker.py tests/unit/test_metrics.py tests/unit/test_alerts.py tests/unit/test_feedback.py tests/unit/test_outcomes_route.py tests/unit/test_ai_db_models.py -v`
Expected: All PASS

- [ ] **Step 2: Run linter**

Run: `ruff check src/father/selfimprove/ src/father/routes/outcomes.py`
Expected: No errors

- [ ] **Step 3: Run full test suite**

Run: `pytest tests/unit/ -x --timeout=30`
Expected: All PASS

- [ ] **Step 4: Verify alembic migrations are clean**

Run: `alembic heads` and `alembic history`
Expected: Linear chain ending at `f2b3c4d5e6f7`

- [ ] **Step 5: Final commit**

```bash
git add -A
git commit -m "feat(outcome): SI-1 OutcomeTracker complete — migrations, models, tracker, metrics, alerts, feedback, API"
```

---

## Verification Checklist

After all tasks are complete:

- [ ] `alembic upgrade head` applies all 4 new migrations cleanly
- [ ] `alembic downgrade -1` (x4) rolls back cleanly
- [ ] All new tests pass: `pytest tests/unit/test_intent.py tests/unit/test_outcome_tracker.py tests/unit/test_metrics.py tests/unit/test_alerts.py tests/unit/test_feedback.py tests/unit/test_outcomes_route.py tests/unit/test_ai_db_models.py -v`
- [ ] `ruff check src/father/selfimprove/ src/father/routes/outcomes.py` — no lint errors
- [ ] `python -c "from src.father.selfimprove import detect_intent, measure_outcome, store_feedback"` — imports work
- [ ] `GET /outcomes/{bot_id}` returns JSON with summary, by_gap_type, recent_measurements
- [ ] `daily_outcome_job()` runs without error on test data
- [ ] Backfill: `python -m father.selfimprove.outcome_tracker backfill --dry-run` works
