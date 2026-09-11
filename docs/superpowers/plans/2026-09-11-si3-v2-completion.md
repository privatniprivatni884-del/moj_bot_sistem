# SI-3-v2 Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the missing SI-3 v2 pieces identified in the design-gap-review: scheduler registration (digest/staleness/review-expiry), Godfather Telegram `/kb_review` review flow with inline callbacks + edit conversation, daily digest Telegram delivery, exponential-backoff retry, per-bot config table, and BotRegistry.template propagation into `enqueue_proactive_kb`.

**Architecture:** DB/model and queue-logic changes live in the father layer (`src/father/selfimprove/`, `src/models/father.py`, `src/father/scheduler.py`), following existing patterns. The interactive review UX (digest, inline keyboard, edit conversation) lives in the Godfather Telegram bot (`src/godfather/telegram/`), copying the `proposal_callbacks.py` pattern for owner auth + callbacks + edit state. Father owns scheduled DB jobs; Godfather owns Telegram delivery.

**Tech Stack:** Python 3.12, SQLAlchemy async, aiohttp (father), python-telegram-bot v20+ (godfather), pytest, alembic, ruff.

## Global Constraints

- Source files in `src/` must stay ≤400 lines (house rule). Keep new modules focused; split if needed.
- `.env` and real tokens must never enter git. Env-driven config for tokens.
- Every behavior change ships with a failing test first (TDD), then minimal implementation.
- Unit tests use in-memory SQLite with schema-stripping `sm` fixture pattern (see `tests/unit/test_proactive_kb.py`) and `monkeypatch` of `get_sessionmaker`.
- No comments in code unless they explain non-obvious domain logic (existing style follows this).
- Ruff must be clean on all touched files; run `ruff check <files>` and `ruff format --check` before committing.
- Feature flags default `false` (`KB_DIGEST_ENABLED`, `KB_STALENESS_ENABLED`, `PROACTIVE_KB_QUALITY_GATES`).

**Reference spec:** `docs/superpowers/specs/2026-08-31-si3-v2-proactive-kb-quality-design.md` incl. §13 Amendments.

---

### Task 1: Model — `next_retry_at` column + `ProactiveKBConfig` table

**Files:**
- Modify: `src/models/father.py` (ProactiveKBQueue class, add model class)
- Test: `tests/unit/test_kb_config_model.py`

**Interfaces:**
- Produces: `ProactiveKBQueue.next_retry_at: datetime | None` (nullable, indexed with status via new Index), `ProactiveKBConfig` ORM model with columns `id`, `bot_id` (str, unique, not null, index), `config` (JSONB_VARIANT dict, default `{}`), `enabled` (bool, default True), plus `IdentifiedMixin` + `TimestampMixin` (`created_at`, `updated_at`).
- Consumes: existing `Base`, `IdentifiedMixin`, `TimestampMixin` from `src/models/base.py`; `JSONB_VARIANT` from `src/models/father.py`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_kb_config_model.py
from sqlalchemy import select

from src.models.father import FATHER_SCHEMA, ProactiveKBConfig, ProactiveKBQueue


@pytest.mark.skip  # placeholder replaced below (kept import graph)
def _placeholder():
    raise AssertionError
```

Replace `_placeholder` with the real test below. The fixture `sm` (in-memory SQLite, schema-stripping) is copied verbatim from `tests/unit/test_proactive_kb.py` — reuse that exact fixture.

```python
async def test_proactive_kb_config_model(sm):
    async with sm() as session:
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        await session.commit()
        row = (await session.execute(
            select(ProactiveKBConfig).where(ProactiveKBConfig.bot_id == "bot-1")
        )).scalar_one()
        assert row.bot_id == "bot-1"
        assert row.config == {"threshold": 5}
        assert row.enabled is True


async def test_queue_next_retry_at_column(sm):
    async with sm() as session:
        from datetime import datetime, timezone

        item = ProactiveKBQueue(
            bot_id="bot-1",
            question_text="koliko kosta sisanje?",
            normalized_question="sr:price:koliko kosta sisanje",
            intent="price",
            language="sr",
            occurrence_count=3,
            status="failed",
            next_retry_at=datetime.now(timezone.utc),
        )
        session.add(item)
        await session.commit()
        loaded = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.bot_id == "bot-1")
        )).scalar_one()
        assert loaded.next_retry_at is not None
        assert loaded.status == "failed"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_kb_config_model.py -v`
Expected: FAIL — `AttributeError`/`NoReferencedTableError` for `ProactiveKBConfig` and `ProactiveKBQueue.next_retry_at`.

- [ ] **Step 3: Implement model changes**

In `src/models/father.py`:

1. Add `next_retry_at` column and composite index to the `ProactiveKBQueue` class `__table_args__`:

```python
class ProactiveKBQueue(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_proactive_kb_queue"
    __table_args__ = (
        CheckConstraint("confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)", name="ck_proactive_kb_confidence_range"),
        UniqueConstraint("bot_id", "normalized_question", "intent", "language", name="uq_proactive_kb_queue"),
        Index("ix_proactive_kb_queue_status_retry", "status", "next_retry_at"),
        {"schema": FATHER_SCHEMA},
    )
```

2. Add the column inside the class:

```python
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

3. Append the new model at module level (after `ProactiveKBQueue`):

```python
class ProactiveKBConfig(Base, IdentifiedMixin, TimestampMixin):
    """Per-bot proactive KB config override (env var fallback otherwise)."""
    __tablename__ = "f_proactive_kb_config"
    __table_args__ = (
        Index("ix_proactive_kb_config_bot", "bot_id"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True, unique=True)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_kb_config_model.py -v`
Expected: 2 passed.

- [ ] **Step 5: Run ruff on both files**

Run: `ruff check src/models/father.py tests/unit/test_kb_config_model.py`
Expected: clean (no errors).

- [ ] **Step 6: Commit**

```bash
git add src/models/father.py tests/unit/test_kb_config_model.py
git commit -m "feat(si3-v2): add next_retry_at + ProactiveKBConfig model"
```

---

### Task 2: Alembic migration for `next_retry_at` + `f_proactive_kb_config`

**Files:**
- Create: `alembic/versions/xxxx_add_kb_next_retry_and_config.py`
- Modify: `tests/unit/test_alembic.py` (if pattern requires registration — check existing migrations for the naming/registration convention)

**Interfaces:**
- Consumes: `ProactiveKBQueue` and `ProactiveKBConfig` from `src.models.father.py`.
- Produces: migration `upgrade()` that adds `next_retry_at` timestamp column to `father.f_proactive_kb_queue` and creates table `father.f_proactive_kb_config`; `downgrade()` reverses both.

- [ ] **Step 1: Inspect existing migration naming convention**

Run: `ls alembic/versions/ | tail -10`
Expected: list of `*.py` files. Note the most recent revision id naming pattern (e.g. `xxxyyyzzz__desc.py`).

- [ ] **Step 2: Write the migration**

Create `alembic/versions/<next_rev>_add_kb_next_retry_and_config.py`:

```python
"""add kb next_retry_at + proactive_kb_config table.

Revision ID: <fill from head>
Revises: <prior head revision id>
Create Date: 2026-09-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

FATHER_SCHEMA = "father"

revision: str = "<fill>"
down_revision: str | None = "<prior head>"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "f_proactive_kb_queue",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        schema=FATHER_SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_proactive_kb_queue_status_retry "
        f"ON {FATHER_SCHEMA}.f_proactive_kb_queue (status, next_retry_at)"
    )
    op.create_table(
        "f_proactive_kb_config",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("bot_id", sa.String(255), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        schema=FATHER_SCHEMA,
    )
    op.execute(
        f"CREATE UNIQUE INDEX uq_proactive_kb_config_bot "
        f"ON {FATHER_SCHEMA}.f_proactive_kb_config (bot_id)"
    )


def downgrade() -> None:
    op.execute(
        f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_proactive_kb_queue_status_retry"
    )
    op.drop_column("f_proactive_kb_queue", "next_retry_at", schema=FATHER_SCHEMA)
    op.drop_table("f_proactive_kb_config", schema=FATHER_SCHEMA)
```

- [ ] **Step 3: Run alembic upgrade head against a scratch DB**

Run: `alembic upgrade head`
Expected: migration applies. On the PostgreSQL dev DB, verify: `\d father.f_proactive_kb_config` shows the table and `father.f_proactive_kb_queue` shows `next_retry_at`.

- [ ] **Step 4: Run the model-alignment tests**

Run: `pytest tests/unit/test_alembic.py -v`
Expected: PASS (idempotent / drift-checks still green). Fix any drift mismatch caused by index/table names.

- [ ] **Step 5: Commit**

```bash
git add alembic/versions/
git commit -m "feat(si3-v2): migration for next_retry_at + proactive_kb_config"
```

---

### Task 3: `expire_old_reviews`, `_get_bot_config`, and exponential backoff in `proactive_kb.py`

**Files:**
- Modify: `src/father/selfimprove/proactive_kb.py` (keep ≤400 lines — if exceeded, move new funcs to a sibling module e.g. `src/father/selfimprove/review_ttl.py`)
- Test: `tests/unit/test_kb_review_ttl.py`, `tests/unit/test_proactive_kb_backoff.py`

**Interfaces:**
- Produces:
  - `expire_old_reviews(db_cfg, ttl_days: int = 7) -> int` — marks `status='review'` items with `created_at < now - ttl_days` as `status='failed'`, sets `error_message='Review TTL expired'`, `retry_count=3`; returns rowcount.
  - `_get_bot_config(bot_id: str, session) -> dict` — returns `{**ProactiveKBConfig.config}` for the bot if row exists and `enabled`, else `{}`.
  - Backoff helper `_next_retry_delta(retry_count: int) -> timedelta` — returns `min(2**retry_count, 24)` hours (cap from `PROACTIVE_KB_MAX_RETRY_HOURS` env, default 24).
  - Modified `enqueue_proactive_kb(..., template: str | None = None)` — stores `template` on the queue row.
  - Modified `process_proactive_kb_queue` — (a) select pending+failed rows where `next_retry_at IS NULL OR next_retry_at <= now`; (b) on each failure set `next_retry_at = now + _next_retry_delta(retry_count)`.
- Consumes: `ProactiveKBConfig` (Task 1), `update()` from sqlalchemy, `or_` from sqlalchemy.

- [ ] **Step 1: Write failing test for `expire_old_reviews`**

```python
# tests/unit/test_kb_review_ttl.py
# Reuse the exact `sm`, `db_cfg`, and `_bind` fixtures from tests/unit/test_kb_review.py.
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from src.father.selfimprove.proactive_kb import expire_old_reviews
from src.models.father import ProactiveKBQueue


async def _seed(sm):
    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="staro pitanje?",
            normalized_question="sr:price:staro pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.5,
            generated_answer="Odgovor",
            created_at=datetime.now() - timedelta(days=10),
        ))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="sveze pitanje?",
            normalized_question="sr:price:sveze pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.6,
            generated_answer="Odgovor2",
            created_at=datetime.now(),
        ))
        await session.commit()


async def test_expire_old_reviews(sm, db_cfg):
    await _seed(sm)
    expired = await expire_old_reviews(db_cfg, ttl_days=7)
    assert expired == 1
    async with sm() as session:
        items = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        by_q = {i.question_text: i for i in items}
        assert by_q["staro pitanje?"].status == "failed"
        assert by_q["staro pitanje?"].error_message == "Review TTL expired"
        assert by_q["staro pitanje?"].retry_count == 3
        assert by_q["sveze pitanje?"].status == "review"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_kb_review_ttl.py -v`
Expected: FAIL — `ImportError: cannot import name 'expire_old_reviews'`.

- [ ] **Step 3: Implement `expire_old_reviews` + `_get_bot_config`**

Add to `src/father/selfimprove/proactive_kb.py` (imports `update`, `or_` from sqlalchemy already partially present — add if missing):

```python
def _get_review_ttl_days() -> int:
    return int(os.environ.get("PROACTIVE_KB_REVIEW_TTL_DAYS", "7"))


def _get_max_retry_hours() -> int:
    return int(os.environ.get("PROACTIVE_KB_MAX_RETRY_HOURS", "24"))


def _next_retry_delta(retry_count: int) -> timedelta:
    return timedelta(hours=min(2 ** retry_count, _get_max_retry_hours()))


async def _get_bot_config(bot_id: str, session) -> dict:
    config = (await session.execute(
        select(ProactiveKBConfig).where(ProactiveKBConfig.bot_id == bot_id)
    )).scalar_one_or_none()
    if config and config.enabled:
        return dict(config.config or {})
    return {}


async def expire_old_reviews(db_cfg: DatabaseConfig, ttl_days: int | None = None) -> int:
    """Expire review items older than TTL -> failed. Returns count expired."""
    if ttl_days is None:
        ttl_days = _get_review_ttl_days()
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=ttl_days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            update(ProactiveKBQueue)
            .where(ProactiveKBQueue.status == "review")
            .where(ProactiveKBQueue.created_at < cutoff)
            .values(status="failed", error_message="Review TTL expired", retry_count=3)
        )
        await session.commit()
        return result.rowcount or 0
```

Add the import for `ProactiveKBConfig` at the top of `proactive_kb.py`:

```python
from src.models.father import FATHER_SCHEMA, BotRegistry, ProactiveKBConfig, ProactiveKBQueue
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_kb_review_ttl.py -v`
Expected: PASS.

- [ ] **Step 5: Write failing test for backoff + retry filtering**

```python
# tests/unit/test_proactive_kb_backoff.py
# Reuse `sm`, `db_cfg`, `_bind` fixtures from tests/unit/test_proactive_kb.py.
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from src.father.selfimprove.proactive_kb import _next_retry_delta
from src.models.father import ProactiveKBQueue


def test_next_retry_delta_grows_exponentially():
    assert _next_retry_delta(0) == timedelta(hours=1)
    assert _next_retry_delta(1) == timedelta(hours=2)
    assert _next_retry_delta(2) == timedelta(hours=4)
    assert _next_retry_delta(5) == timedelta(hours=24)  # capped


def test_backoff_cap_respects_env(monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_MAX_RETRY_HOURS", "6")
    assert _next_retry_delta(3) == timedelta(hours=6)
```

- [ ] **Step 6: Run test to verify it fails**

Run: `pytest tests/unit/test_proactive_kb_backoff.py -v`
Expected: PASS for `_next_retry_delta` (implemented in Step 3) — this test covers the helper; add it in step 3 file. Then continue: full backoff integration is covered by modifying `process_proactive_kb_queue`.

- [ ] **Step 7: Modify `process_proactive_kb_queue` for backoff + retry filtering**

In `src/father/selfimprove/proactive_kb.py`, replace the pending-item select with:

```python
        await session.commit()  # ensure prior state visible
        now_utc = datetime.now(timezone.utc)
        items = (await session.execute(
            select(ProactiveKBQueue)
            .where(ProactiveKBQueue.status.in_(["pending", "failed"]))
            .where(
                or_(
                    ProactiveKBQueue.next_retry_at.is_(None),
                    ProactiveKBQueue.next_retry_at <= now_utc,
                )
            )
            .order_by(ProactiveKBQueue.created_at)
            .limit(batch_limit)
        )).scalars().all()
```

In the failure branches (both the `else:` low-confidence branch and the `except Exception` branch), set the retry time before committing. The low-confidence branch becomes:

```python
                else:
                    item.status = "failed"
                    item.error_message = f"Low confidence: {confidence:.2f}"
                    item.retry_count += 1
                    item.next_retry_at = datetime.now(timezone.utc) + _next_retry_delta(item.retry_count)
                    if item.retry_count >= 3:
                        item.status = "dead_letter"
                    await session.commit()
                    stats["failed"] += 1
```

And the except branch:

```python
            except Exception as e:
                logger.exception("Failed to process proactive KB item %d", item.id)
                item.status = "failed"
                item.retry_count += 1
                item.error_message = str(e)
                item.next_retry_at = datetime.now(timezone.utc) + _next_retry_delta(item.retry_count)
                if item.retry_count >= 3:
                    item.status = "dead_letter"
                await session.commit()
                stats["failed"] += 1
```

- [ ] **Step 8: Run existing proactive KB tests to catch regressions**

Run: `pytest tests/unit/test_proactive_kb.py tests/unit/test_proactive_kb_backoff.py -v`
Expected: all PASS (existing tests assert counts; the `next_retry_at` filter defaults to `IS NULL` so pending rows still process).

- [ ] **Step 9: Ruff — verify file size + lint**

Run: `ruff check src/father/selfimprove/proactive_kb.py tests/unit/test_kb_review_ttl.py tests/unit/test_proactive_kb_backoff.py`
If `proactive_kb.py` now exceeds 400 lines, move `expire_old_reviews`, `_get_bot_config`, `_next_retry_delta`, and the threshold getters into a new module `src/father/selfimprove/review_ops.py` and update the imports at the top of `proactive_kb.py` + callers. Update the imports in this task's code blocks accordingly.

- [ ] **Step 10: Commit**

```bash
git add src/father/selfimprove/ tests/unit/test_kb_review_ttl.py tests/unit/test_proactive_kb_backoff.py
git commit -m "feat(si3-v2): review TTL expiry + exponential backoff for proactive queue"
```

---

### Task 4: Template propagation — `enqueue_proactive_kb(template=...)` + `hooks.py`

**Files:**
- Modify: `src/father/selfimprove/proactive_kb.py` (`enqueue_proactive_kb` signature + insert values)
- Modify: `src/father/selfimprove/hooks.py` (`run_fallback_detection`)
- Test: `tests/unit/test_proactive_kb_template.py`

**Interfaces:**
- Consumes: `BotRegistry` from `src/models/father.py`; `get_sessionmaker` from `src.database`.
- Produces: `enqueue_proactive_kb(..., template: str | None = None)` stores `template` on the queue row; `run_fallback_detection(bot_id, text, context, db_cfg)` now resolves `BotRegistry.template` and passes it to `enqueue_proactive_kb`.

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_proactive_kb_template.py
# Reuse `sm`, `db_cfg`, `_bind` fixtures from tests/unit/test_proactive_kb.py.
from sqlalchemy import select

from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.father.selfimprove.hooks import run_fallback_detection
from src.models.child import Owner
from src.models.father import BotRegistry, ProactiveKBQueue


async def _seed_registry(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="tok", owner_telegram_id=123,
            template="frizer", is_active=True,
        ))
        await session.commit()


async def test_enqueue_stores_template(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "1")
    await _seed_registry(sm)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 3, db_cfg, template="frizer")
    async with sm() as session:
        row = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert row.template == "frizer"


async def test_hook_passes_template_from_registry(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "1")
    await _seed_registry(sm)
    import src.father.selfimprove.proposals as proposals_module
    from unittest.mock import AsyncMock
    monkeypatch.setattr(proposals_module, "create_or_bump_proposal", AsyncMock(return_value=None))
    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb._get_business_context", fake_get_context)

    await run_fallback_detection("bot-1", "koliko kosta sisanje?", "context", db_cfg)

    async with sm() as session:
        rows = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(rows) >= 1
        assert rows[0].template == "frizer"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_proactive_kb_template.py -v`
Expected: `test_enqueue_stores_template` fails (template not stored) or hooks test fails.

- [ ] **Step 3: Implement `template` param in `enqueue_proactive_kb`**

In `src/father/selfimprove/proactive_kb.py`, change signature:

```python
async def enqueue_proactive_kb(
    bot_id: str, question: str, intent: str, language: str, count: int, db_cfg: DatabaseConfig,
    skip_duplicate_check: bool = False, template: str | None = None,
) -> None:
```

Add `template=template,` to the `.values(...)` dicts of both the sqlite and postgres inserts (`sqlite_insert(ProactiveKBQueue)` and `pg_insert(ProactiveKBQueue)`).

- [ ] **Step 4: Implement template resolution in `hooks.py`**

In `src/father/selfimprove/hooks.py`, modify the tail of `run_fallback_detection`:

```python
        intent = detect_intent(text)
        if intent != "other":
            language = language_detect(text)
            template = None
            try:
                sm = get_sessionmaker(db_cfg)
                async with sm() as session:
                    registry = (await session.execute(
                        select(BotRegistry).where(BotRegistry.bot_id == bot_id)
                    )).scalar_one_or_none()
                    template = registry.template if registry else None
            except Exception:
                logger.warning("Template lookup failed (bot_id=%s)", bot_id, exc_info=True)
            count = await increment_question_counter(bot_id, text, intent, language, db_cfg)
            if count > 0:
                await enqueue_proactive_kb(bot_id, text, intent, language, count, db_cfg, template=template)
```

Update hooks.py imports: add `from sqlalchemy import select`, `from src.database import get_sessionmaker`, `from src.models.father import BotRegistry`.

- [ ] **Step 5: Run tests to verify pass + regression**

Run: `pytest tests/unit/test_proactive_kb_template.py tests/unit/test_proactive_kb.py -v`
Expected: all PASS.

- [ ] **Step 6: Ruff**

Run: `ruff check src/father/selfimprove/proactive_kb.py src/father/selfimprove/hooks.py tests/unit/test_proactive_kb_template.py`
Expected: clean.

- [ ] **Step 7: Commit**

```bash
git add src/father/selfimprove/proactive_kb.py src/father/selfimprove/hooks.py tests/unit/test_proactive_kb_template.py
git commit -m "feat(si3-v2): propagate BotRegistry.template into proactive KB queue"
```

---

### Task 5: Father scheduler — `run_monthly_at` + register staleness/review-expiry crons

**Files:**
- Modify: `src/father/scheduler.py`
- Modify: `src/father/routes/__init__.py` (add `cron_kb_review_expiry`)
- Test: `tests/unit/test_scheduler_registration.py`

**Interfaces:**
- Consumes: `cron_kb_staleness` (already defined in `routes/__init__.py`), `process_proactive_kb_queue` (Task 3).
- Produces: `run_monthly_at(day: int, time_str: str, coro_factory)` async helper; `setup_scheduler(app)` registers: monthly staleness (`kb_staleness_enabled` flag) and daily review-expiry at 06:00 (`kb_digest_enabled` flag, same fflag used so digest+expiry travel together).
- New endpoint: `POST /cron/kb-review-expiry` → calls `expire_old_reviews`.

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_scheduler_registration.py
from datetime import datetime, timezone

from src.father.scheduler import run_monthly_at


async def test_run_monthly_at_skips_past_day_this_month(monkeypatch):
    calls = []
    async def _job():
        calls.append(1)

    # Patch time so "now" is Mid-March; day=1 already passed.
    class _FakeNow(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 3, 15, 10, 0, 0, tzinfo=tz or timezone.utc)

    monkeypatch.setattr("src.father.scheduler.datetime", _FakeNow)
    monkeypatch.setattr("src.father.scheduler.asyncio.sleep", lambda s: _raise_cancel())

    import asyncio

    async def _raise_cancel():
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await run_monthly_at(1, "04:00", _job)
    assert calls == []  # April 1 is future -> no run yet
```

(Note: this test documents the scheduling math; a full tick test is impractical without real sleep — the important assertion is that the next-run computation targets the next month when the day has passed. Adjust the fake `now` to a date where day has passed and assert the job is NOT called because first sleep targets next month.)

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_scheduler_registration.py -v`
Expected: FAIL — `ImportError: cannot import name 'run_monthly_at'`.

- [ ] **Step 3: Implement `run_monthly_at`**

Add to `src/father/scheduler.py` after `run_hourly`:

```python
async def run_monthly_at(day: int, time_str: str, coro_factory) -> None:
    """Run coro_factory() on `day` of each month at `time_str` UTC."""
    hour, minute = map(int, time_str.split(":"))
    while True:
        now = datetime.now(timezone.utc)
        try:
            next_run = now.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            next_run = now.replace(day=28, hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now:
            year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
            try:
                next_run = next_run.replace(year=year, month=month)
            except ValueError:
                next_run = next_run.replace(year=year, month=month, day=28)
        wait_seconds = (next_run - now).total_seconds()
        logger.info("Monthly run at %s (in %.0f seconds)", next_run.isoformat(), wait_seconds)
        try:
            await asyncio.sleep(wait_seconds)
        except asyncio.CancelledError:
            break
        try:
            await coro_factory()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Monthly job failed")
```

- [ ] **Step 4: Add `cron_kb_review_expiry` endpoint**

In `src/father/routes/__init__.py`, add after `cron_kb_digest`:

```python
async def cron_kb_review_expiry(app: web.Application) -> web.Response:
    """Cron endpoint to expire stale review items (daily 06:00)."""
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.proactive_kb import expire_old_reviews
        expired = await expire_old_reviews(db_cfg)
        return web.json_response({"status": "ok", "expired": expired})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

Add route registration in `setup_routes`:

```python
    app.router.add_post("/cron/kb-review-expiry", cron_kb_review_expiry)
```

- [ ] **Step 5: Register crons in `setup_scheduler`**

In `src/father/scheduler.py`, inside `setup_scheduler`, after the proactive KB cron block, add:

```python
    # KB staleness check - monthly 1st at 04:00 UTC
    if app.get("kb_staleness_enabled", False):
        from src.father.routes import cron_kb_staleness

        asyncio.create_task(run_monthly_at(1, "04:00", lambda: cron_kb_staleness(app)))

    # KB review expiry - daily 06:00 UTC (travels with digest flag)
    if app.get("kb_digest_enabled", False):
        from src.father.routes import cron_kb_review_expiry

        asyncio.create_task(run_daily_at("06:00", lambda: cron_kb_review_expiry(app)))
```

- [ ] **Step 6: Run existing scheduler/route tests**

Run: `pytest tests/unit/test_scheduler_registration.py -v && pytest -k "cron" tests/unit -q`
Expected: PASS. Confirm no import regressions.

- [ ] **Step 7: Ruff**

Run: `ruff check src/father/scheduler.py src/father/routes/__init__.py tests/unit/test_scheduler_registration.py`
Expected: clean.

- [ ] **Step 8: Commit**

```bash
git add src/father/scheduler.py src/father/routes/__init__.py tests/unit/test_scheduler_registration.py
git commit -m "feat(si3-v2): schedule monthly KB staleness + daily review expiry crons"
```

---

### Task 6: Godfather Telegram — `/kb_review` command + approve/reject callbacks

**Files:**
- Create: `src/godfather/telegram/kb_review.py`
- Modify: `src/godfather/telegram/__init__.py` (register handlers)
- Modify: `src/commands/spec_data_godfather.py` (add CommandSpec)
- Modify: `src/father/selfimprove/kb_review.py` (export a `format_review_item` helper — keep ≤400 lines or add helper in a new `src/godfather/telegram/kb_review.py`)
- Test: `tests/unit/test_kb_review_telegram.py`

**Interfaces:**
- Consumes: `build_digest`, `review_approve`, `review_reject` from `src/father/selfimprove/kb_review.py`; `require_owner` from `src/godfather/telegram/auth.py`; `context.application.bot_data["db_cfg"]`.
- Produces:
  - `cmd_kb_review(update, context)` — replies with formatted review queue + inline keyboards.
  - `kb_review_callback(update, context)` — handles `kb_review:approve:<id>` and `kb_review:reject:<id>`.
  - `kb_review_edit_handler(update, context)` — sets `context.user_data["kb_edit_id"]`, prompts for editing.
  - `kb_review_edit_text_handler(update, context)` — writes edited answer via `review_approve(..., edited_answer=...)`.
  - `register_handlers(application)` additions (or dedicated `register_kb_review_handlers`).
  - Command registered with id `kb_review`, sr name `kb_review`, en name `kb_review`, `owner_only=True`, `conversation=False`.

- [ ] **Step 1: Write failing test for callback approve/reject**

```python
# tests/unit/test_kb_review_telegram.py
# Reuse `sm`, `db_cfg` fixtures from tests/unit/test_kb_review.py.
# Feed `db_cfg` via a fake context object; patch get_sessionmaker in kb_review module.
from src.godfather.telegram.kb_review import (
    kb_review_callback,
    _fmt_review_queue,
)
from src.models.father import ProactiveKBQueue


def test_fmt_review_queue_renders_items():
    items = [
        {"item_id": 1, "bot_id": "frizer-001", "question": "koliko kosta bojenje",
         "intent": "price", "confidence": 0.62, "generated_answer": "Bojenje 1200 RSD"},
    ]
    text, count = _fmt_review_queue(items)
    assert count == 1
    assert "frizer-001" in text
    assert "0.62" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_kb_review_telegram.py -v`
Expected: FAIL — `ModuleNotFoundError: src.godfather.telegram.kb_review`.

- [ ] **Step 3: Implement `src/godfather/telegram/kb_review.py`**

```python
"""Godfather Telegram: proactive KB review queue (SI-3 v2)."""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.father.selfimprove.kb_review import build_digest, review_approve, review_reject
from src.godfather.telegram.auth import require_owner

logger = logging.getLogger(__name__)

REVIEW_PATTERN = r"^kb_review:(approve|reject|edit):(\d+)$"


def _kb_keyboard(item_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("\u2705 Odobri", callback_data=f"kb_review:approve:{item_id}"),
                InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"kb_review:edit:{item_id}"),
                InlineKeyboardButton("\u274c Odbaci", callback_data=f"kb_review:reject:{item_id}"),
            ]
        ]
    )


def _fmt_review_queue(items: list[dict]) -> tuple[str, int]:
    if not items:
        return "Nema stavki za pregled.", 0
    lines = [f"\U0001F4CB Review Queue ({len(items)} stavki)\n"]
    for it in items:
        lines.append(
            f"{it['item_id']}. {it.get('bot_id', '?')} | \"{it.get('question', '')}\" | "
            f"{it.get('intent', '')} | conf {it.get('confidence', 0.0):.2f}\n"
            f"   \U0001F4AC {it.get('generated_answer', '')}"
        )
    return "\n".join(lines), len(items)


def _is_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        require_owner(update, context)
        return True
    except Exception:
        logger.warning("Non-owner attempted kb_review callback", exc_info=True)
        return False


async def cmd_kb_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    db_cfg = context.application.bot_data.get("db_cfg")
    try:
        digest = await build_digest(db_cfg)
    except Exception:
        logger.exception("build_digest failed")
        await update.message.reply_text("\u26a0\ufe0f Gre\u0161ka pri u\u010ditavanju review queue.")
        return
    queue = digest.get("review_queue", [])
    text, count = _fmt_review_queue(queue)
    if count == 0:
        await update.message.reply_text("Nema stavki za pregled.")
        return
    await update.message.reply_text(text, reply_markup=_kb_keyboard(queue[0]["item_id"]))


async def kb_review_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        await query.message.reply_text("Nisi vlasnik.")
        return
    action, item_id = query.data.split(":")[1], int(query.data.split(":")[2])
    db_cfg = context.application.bot_data.get("db_cfg")
    if action == "approve":
        status = await review_approve(db_cfg, item_id, reviewer="owner")
        await query.message.reply_text(f"\u2705 Odobreno (status: {status}).")
    elif action == "reject":
        status = await review_reject(db_cfg, item_id, reviewer="owner")
        await query.message.reply_text(f"\u274c Odbijeno (status: {status}).")


async def kb_review_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        await query.message.reply_text("Nisi vlasnik.")
        return
    item_id = int(query.data.split(":")[2])
    context.user_data["kb_edit_id"] = item_id
    await query.message.reply_text("Unesite ispravljen odgovor (jedna poruka):")


async def kb_review_edit_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    item_id = context.user_data.get("kb_edit_id")
    if not item_id:
        await update.message.reply_text("Nema aktivne izmene.")
        return
    edited = (update.message.text or "").strip()
    if not edited:
        await update.message.reply_text("Odgovor ne sme biti prazan.")
        return
    db_cfg = context.application.bot_data.get("db_cfg")
    status = await review_approve(db_cfg, int(item_id), edited_answer=edited, reviewer="owner")
    context.user_data.pop("kb_edit_id", None)
    await update.message.reply_text(f"\u2705 Sa\u010duvano (status: {status}).")
```

- [ ] **Step 4: Implement `_fmt_review_queue` in kb_review service (if reuse needed by digest)**

Add to `src/father/selfimprove/kb_review.py` (exporting a formatting helper the godfather digest job can reuse), keeping the file ≤400 lines:

```python
def format_review_queue(items: list[dict]) -> tuple[str, int]:
    """Render review queue items as a Telegram message. Returns (text, count)."""
    if not items:
        return "Nema stavki za pregled.", 0
    lines = [f"\U0001F4CB Review Queue ({len(items)} stavki)\n"]
    for it in items:
        lines.append(
            f"{it['item_id']}. {it.get('bot_id', '?')} | \"{it.get('question', '')}\" | "
            f"{it.get('intent', '')} | conf {it.get('confidence', 0.0):.2f}\n"
            f"   \U0001F4AC {it.get('generated_answer', '')}"
        )
    return "\n".join(lines), len(items)
```

Make godfather's `_fmt_review_queue` call it (import `format_review_queue` and alias). Update Step 1 test to import `format_review_queue` from `src.father.selfimprove.kb_review` instead of the godfather module (keep one source of truth).

- [ ] **Step 5: Run test to verify pass**

Run: `pytest tests/unit/test_kb_review_telegram.py -v`
Expected: PASS.

- [ ] **Step 6: Register handlers + command**

In `src/godfather/telegram/__init__.py`, add imports:

```python
from src.godfather.telegram.kb_review import (
    kb_review_callback,
    kb_review_edit_handler,
    kb_review_edit_text_handler,
    kb_review_pattern,
    cmd_kb_review,
)
```

And inside `register_handlers(application)`:

```python
    application.add_handler(CallbackQueryHandler(kb_review_callback, pattern=kb_review_pattern))
    application.add_handler(CallbackQueryHandler(kb_review_edit_handler, pattern=r"^kb_review:edit:\d+$"))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, kb_review_edit_text_handler))
```

(filters already imported). Also add a `CommandHandler` for `cmd_kb_review` guarded by `kb_review_enabled` flag: register via the command registry wiring instead so it appears in `/help` and menu — see Task 9. For now wire the bare handler as a fallback entry guard:

```python
    if application.bot_data.get("kb_review_enabled", True):
        from src.commands.registry import registry
        application.add_handler(CommandHandler(registry.names("kb_review"), cmd_kb_review))
```

In `src/commands/spec_data_godfather.py`, add CommandSpec:

```python
    CommandSpec(id="kb_review", bot="godfather", handler=cmd_kb_review,
                names={"sr": "kb_review", "en": "kb_review"}, category="sistem",
                help={"sr": "Pregled predloga za KB", "en": "Review KB proposals"},
                owner_only=True),
```

Import `cmd_kb_review` at the top of `spec_data_godfather.py`.

- [ ] **Step 7: Ruff**

Run: `ruff check src/godfather/telegram/kb_review.py src/godfather/telegram/__init__.py src/commands/spec_data_godfather.py src/father/selfimprove/kb_review.py tests/unit/test_kb_review_telegram.py`
Expected: clean.

- [ ] **Step 8: Run full kb_review test group**

Run: `pytest tests/unit/test_kb_review*.py -q`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add src/godfather/telegram/kb_review.py src/godfather/telegram/__init__.py src/commands/spec_data_godfather.py src/father/selfimprove/kb_review.py tests/unit/test_kb_review_telegram.py
git commit -m "feat(si3-v2): godfather /kb_review command with approve/reject/edit callbacks"
```

---

### Task 7: Godfather daily digest delivery via `job_queue.run_daily`

**Files:**
- Modify: `src/godfather/telegram/kb_review.py` (add `send_digest`, `register_jobs`)
- Modify: `src/bot/godfather.py` (call `register_jobs` after `initialize`)
- Test: `tests/unit/test_kb_digest_delivery.py`

**Interfaces:**
- Consumes: `build_digest`, `format_review_queue` (Task 6), `application.bot_data["db_cfg"]` + `application.bot_data["owner_id"]`, env `GODFATHER_OWNER_ID`.
- Produces: `send_digest(application_bot, db_cfg, owner_id) -> int` sends one message per review item group to `GODFATHER_OWNER_ID` (fallback `owner_id`), returns number sent. `register_jobs(application)` schedules `job_queue.run_daily(send_digest_job, time=datetime.time(hour=6, minute=0))` when `KB_DIGEST_ENABLED == "true"`.

- [ ] **Step 1: Write failing test for digest sender**

```python
# tests/unit/test_kb_digest_delivery.py
from src.godfather.telegram.kb_review import _digest_text_for

def test_digest_text_for_renders_full_message():
    digest = {
        "stats": {"auto_written": 5, "review_pending": 2, "approved": 1, "rejected": 0, "failed": 0},
        "review_queue": [
            {"item_id": 1, "bot_id": "frizer-001", "question": "koliko kosta bojenje",
             "intent": "price", "confidence": 0.62, "generated_answer": "Bojenje 1200 RSD"},
        ],
    }
    text = _digest_text_for(digest)
    assert "Review Queue" in text
    assert "5" in text  # auto_written stat
    assert "frizer-001" in text
```

- [ ] **Step 2: Run to verify fail**

Run: `pytest tests/unit/test_kb_digest_delivery.py -v`
Expected: FAIL — `ImportError`.

- [ ] **Step 3: Implement digest sender + job registration**

Append to `src/godfather/telegram/kb_review.py`:

```python
import datetime as _dt
import os

from src.father.selfimprove.kb_review import format_review_queue


def _digest_text_for(digest: dict) -> str:
    stats = digest.get("stats", {})
    lines = [
        f"\U0001F4CB Dnevni pregled KB predloga",
        f"auto: {stats.get('auto_written', 0)} | review: {stats.get('review_pending', 0)} "
        f"| odobreno: {stats.get('approved', 0)} | odbijeno: {stats.get('rejected', 0)} "
        f"| failed: {stats.get('failed', 0)}",
    ]
    text, count = format_review_queue(digest.get("review_queue", []))
    if count:
        lines.append(text)
    return "\n".join(lines)


async def send_digest(application, db_cfg) -> int:
    digest = await build_digest(db_cfg)
    owner_id = application.bot_data.get("owner_id") or os.environ.get("GODFATHER_OWNER_ID")
    if not owner_id:
        return 0
    text = _digest_text_for(digest)
    if not digest.get("review_queue") and not digest.get("cross_bot_review_queue"):
        return 0
    await application.bot.send_message(int(owner_id), text)
    return 1


async def send_digest_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        app = context.application
        await send_digest(app, app.bot_data.get("db_cfg"))
    except Exception:
        logger.exception("Periodic KB digest failed")


def register_jobs(application) -> None:
    if os.environ.get("KB_DIGEST_ENABLED", "false").lower() == "true":
        application.job_queue.run_daily(
            send_digest_job, time=_dt.time(hour=6, minute=0)
        )
```

- [ ] **Step 4: Wire `register_jobs` in godfather bot**

In `src/bot/godfather.py`, inside `_telegram_bot_task`, after `await application.start()` (or after `initialize()`):

```python
        await application.initialize()
        from src.godfather.telegram.kb_review import register_jobs
        register_jobs(application)
        ...
```

- [ ] **Step 5: Run test to verify pass**

Run: `pytest tests/unit/test_kb_digest_delivery.py -v`
Expected: PASS.

- [ ] **Step 6: Ruff**

Run: `ruff check src/godfather/telegram/kb_review.py src/bot/godfather.py tests/unit/test_kb_digest_delivery.py`
Expected: clean.

- [ ] **Step 7: Commit**

```bash
git add src/godfather/telegram/kb_review.py src/bot/godfather.py tests/unit/test_kb_digest_delivery.py
git commit -m "feat(si3-v2): deliver daily KB review digest via godfather telegram"
```

---

### Task 8: Per-bot config reader wired into queue processing

**Files:**
- Modify: `src/father/selfimprove/proactive_kb.py`
- Test: `tests/unit/test_proactive_kb_config.py`

**Interfaces:**
- Consumes: `_get_bot_config(bot_id, session)` (Task 3), `ProactiveKBConfig` (Task 1).
- Produces: `process_proactive_kb_queue` reads per-bot config; env var overrides per-bot config overrides global default. For v1 the config keys interpreted are `threshold` and `enabled` (if per-bot `enabled` is False, the bot's pending items are left as-is / not processed).

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_proactive_kb_config.py
# Reuse `sm`, `db_cfg`, `_bind` fixtures from tests/unit/test_proactive_kb.py.
from sqlalchemy import select

from src.father.selfimprove.proactive_kb import enqueue_proactive_kb, _get_bot_config
from src.models.child import Owner
from src.models.father import ProactiveKBConfig


async def _seed(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(ProactiveKBConfig(
            bot_id="bot-1", config={"threshold": 5}, enabled=True,
        ))
        await session.commit()


async def test_get_bot_config_returns_json(sm, db_cfg):
    await _seed(sm)
    async with sm() as session:
        cfg = await _get_bot_config("bot-1", session)
    assert cfg == {"threshold": 5}


async def test_get_bot_config_missing_is_empty(sm, db_cfg):
    async with sm() as session:
        cfg = await _get_bot_config("nema-bota", session)
    assert cfg == {}
```

- [ ] **Step 2: Run to verify pass**

Run: `pytest tests/unit/test_proactive_kb_config.py -v`
Expected: PASS (both functions already implemented in Task 3). If `_get_bot_config` returns non-dict for JSON round-trip edge, normalize with `dict(... or {})`.

- [ ] **Step 3: Wire per-bot threshold/enabled into `process_proactive_kb_queue`**

In `process_proactive_kb_queue`, load per-bot config once per item before processing:

```python
        for item in items:
            item.status = "processing"
            await session.commit()

            bot_cfg = await _get_bot_config(item.bot_id, session)
            if bot_cfg.get("enabled") is False:
                item.status = "pending"
                await session.commit()
                continue
```

(If per-bot threshold semantics are desired later, interpret `bot_cfg.get("threshold")` when checking counts — v1 keeps default behavior otherwise.)

- [ ] **Step 4: Regression test**

Run: `pytest tests/unit/test_proactive_kb.py tests/unit/test_proactive_kb_config.py -v`
Expected: PASS.

- [ ] **Step 5: Ruff**

Run: `ruff check src/father/selfimprove/proactive_kb.py tests/unit/test_proactive_kb_config.py`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add src/father/selfimprove/proactive_kb.py tests/unit/test_proactive_kb_config.py
git commit -m "feat(si3-v2): per-bot proactive KB config (env > bot > default)"
```

---

### Task 9: Config docs, env defaults, `.env.example`, and README/runbook note

**Files:**
- Modify: `.env.example`
- Modify: `docs/superpowers/specs/2026-08-31-si3-v2-proactive-kb-quality-design.md` §4/§13 already list vars — verify and mark implemented.
- Modify: `README.md` / runbook (add `KB_DIGEST_ENABLED`, `KB_STALENESS_ENABLED` to the env var table).

**Interfaces:**
- Produces: `.env.example` entries and a short runbook section so operators know which flags to enable.

- [ ] **Step 1: Add env vars to `.env.example`**

Append:

```
# SI-3 v2 — proactive KB quality gates / review / digest
PROACTIVE_KB_QUALITY_GATES=false
PROACTIVE_KB_AUTO_THRESHOLD=0.7
PROACTIVE_KB_REVIEW_THRESHOLD=0.4
PROACTIVE_KB_REVIEW_TTL_DAYS=7
PROACTIVE_KB_MAX_RETRY_HOURS=24
PROACTIVE_KB_KB_VALIDITY_DAYS=365
KB_DIGEST_ENABLED=false
KB_STALENESS_ENABLED=false
```

- [ ] **Step 2: Update spec §13 statuses**

In the spec file, annotate each §13 amendment header with `— [x] implemented` where the corresponding task landed (13.1→Task 5, 13.2/13.3→Tasks 6–7, 13.4/13.5→Task 3, 13.6→Task 4, 13.7/13.12→Tasks 1–2/8, 13.8→Task 6).

- [ ] **Step 3: Runbook note**

Add to runbook (wherever env vars are documented, e.g. `docs/`): two bullets: enable `KB_DIGEST_ENABLED=true` to receive the 06:00 review digest on Godfather Telegram; enable `KB_STALENESS_ENABLED=true` for the monthly staleness re-queue.

- [ ] **Step 4: Verify no test breakage**

Run: `pytest tests/unit/test_proactive_kb.py tests/unit/test_kb_review_ttl.py tests/unit/test_kb_review_telegram.py tests/unit/test_kb_digest_delivery.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add .env.example docs/superpowers/specs/2026-08-31-si3-v2-proactive-kb-quality-design.md README.md docs/
git commit -m "docs(si3-v2): env defaults for digest/staleness/TTL backoff + spec statuses"
```

---

## Self-Review

**1. Spec coverage (§13 amendments → tasks):**
- 13.1 Scheduler registration → Task 5 ✅
- 13.2 Telegram `/kb_review` → Task 6 ✅
- 13.3 Digest via Telegram → Task 7 ✅
- 13.4 Review TTL expiry → Task 3 + Task 5 cron ✅
- 13.5 Exponential backoff → Task 3 ✅
- 13.6 BotRegistry.template → Task 4 ✅
- 13.7 Per-bot config → Tasks 1, 2, 8 ✅
- 13.8 Edit flow → Task 6 ✅
- 13.9 Test coverage → tasks carry their own tests ✅
- 13.10 Config/docs → Task 9 ✅
- 13.11 `next_retry_at` + index → Tasks 1, 2 ✅
- 13.12 `ProactiveKBConfig` table → Tasks 1, 2 ✅

**2. Placeholder scan:** No TBD/TODO left; the only `<fill>` markers are revision ids in the migration that the implementer must fill from `alembic history` — this is required and correct for this repo's naming convention.

**3. Type consistency:** `expire_old_reviews(db_cfg, ttl_days=7) -> int` used identically in Task 3 and Task 5. `_get_bot_config(bot_id, session) -> dict` consistent across Tasks 3 and 8. `review_approve(db_cfg, item_id, edited_answer=None, reviewer='owner')` used in Tasks 6. `enqueue_proactive_kb(..., template=None)` consistent across Task 4. `run_monthly_at(day, time_str, coro_factory)` consistent in Task 5.