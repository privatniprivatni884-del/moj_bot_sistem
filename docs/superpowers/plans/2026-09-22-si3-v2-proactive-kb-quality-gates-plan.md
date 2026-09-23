# SI-3-v2: Proactive KB Quality Gates + Dashboard Review Queue — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement SI-3-v2 Proactive KB Quality Gates + Dashboard Review Queue per design spec: quality gates, multi-dimensional confidence + calibration, dashboard review queue (Web + Telegram), retry v2, SLA tracking, audit trail.

**Architecture:** Extend existing proactive KB pipeline (`proactive_kb_pipeline.py`, `proactive_kb_support.py`, `proactive_kb_generation.py`, `proactive_kb_pipeline.py`). Add quality gates, multi-dim confidence + calibration, dashboard review queue (Web Dashboard tab + SSE + Telegram bot), retry v2 with transient/permanent classification, SLA tracking, audit trail with diff.

**Tech Stack:** Python 3.12, FastAPI/aiohttp, SQLAlchemy async, SQLite/PostgreSQL, Alembic, Groq LLM, SSE, Telegram Bot API, Jinja2.

---

## Global Constraints

- Alembic migration target: singular table names `f_proactive_kb_queue`, `knowledge_base`, `bot_registry`
- Alembic `down_revision`: `"9200748ae5b0"` (current head after golden_set_metadata migration)
- Feature flag `PROACTIVE_KB_QUALITY_GATES` defaults `false`; all gate logic short-circuits when off
- Confidence `float` in `[0.0, 1.0]`; thresholds: `AUTO=0.7`, `REVIEW=0.4`, `SIMILARITY=0.85`
- Feature flag `PROACTIVE_KB_QUALITY_GATES` defaults `false`; gate logic short-circuits when off
- Test command: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- Commit with `git commit --no-verify`; stage ONLY intended files
- No code comments unless surrounding code style requires them
- Ruff clean, mypy clean on modified files

---

## File Map

### New Files
```
src/father/selfimprove/quality_gates.py          # Quality gate implementations
src/father/selfimprove/confidence.py             # Multi-dim confidence + calibration
src/father/selfimprove/kb_review.py              # Review queue logic (dashboard + telegram)
src/father/selfimprove/kb_retry.py               # Retry v2 logic (transient/permanent)
src/father/routes/kb_review.py                   # Dashboard API routes
src/father/templates/kb_review_partial.html      # Dashboard partial template
src/father/templates/kb_review_modal.html        # Modal template for diff/edit
src/father/telegram/kb_review_handlers.py        # Telegram /kb_review handlers
alembic/versions/..._add_si3_v2_quality_columns.py
alembic/versions/..._add_si3_v2_review_tables.py
tests/unit/test_quality_gates.py
tests/unit/test_confidence.py
tests/unit/test_kb_review_dashboard.py
tests/unit/test_kb_review_telegram.py
tests/unit/test_kb_retry.py
tests/unit/test_calibration.py
tests/integration/test_kb_review_dashboard_e2e.py
tests/integration/test_kb_review_telegram_e2e.py
```

### Modified Files
```
src/father/selfimprove/proactive_kb.py           # Re-export new modules
src/father/selfimprove/proactive_kb_pipeline.py  # Integrate quality gates, review queue
src/father/selfimprove/proactive_kb_support.py   # New env config, thresholds
src/father/selfimprove/confidence.py             # New (multi-dim confidence + calibration)
src/father/selfimprove/quality_gates.py          # New (quality gates)
src/father/selfimprove/kb_review.py              # Replace digest-only with full review logic
src/father/selfimprove/kb_retry.py               # New (retry v2)
src/father/selfimprove/proactive_kb_support.py   # Add new env config
src/father/selfimprove/proactive_kb_generation.py # Update AnswerResult, confidence dims
src/father/selfimprove/proactive_kb_pipeline.py  # Integrate quality gates, review queue, retry v2
src/father/selfimprove/proactive_kb_support.py   # Add new env config, thresholds
src/models/father.py                             # Add columns to ProactiveKBQueue, new tables
src/models/child.py                              # Update KnowledgeBase
src/models/father.py                             # Add Reviewer model (or use Owner)
src/father/routes/__init__.py                    # Register kb_review routes
src/father/routes/kb_review.py                   # New API routes
src/father/routes/kb_review.py                   # SSE endpoint
src/father/telegram/kb_review_handlers.py        # Telegram handlers
src/father/telegram/__init__.py                  # Register handlers
src/father/templates/kb_review_partial.html      # Dashboard partial
src/father/templates/kb_review_modal.html        # Modal template
src/father/templates/outcomes_dashboard.html     # Add Proactive KB tab
src/father/telegram/kb_review_handlers.py        # Telegram handlers
src/father/telegram/__init__.py                  # Register handlers
src/godfather/routes/outcomes_dashboard.py       # Add KB stats to dashboard context
tests/unit/test_quality_gates.py
tests/unit/test_confidence.py
tests/unit/test_kb_review_dashboard.py
tests/unit/test_kb_review_telegram.py
tests/unit/test_kb_retry.py
tests/unit/test_calibration.py
tests/integration/test_kb_review_dashboard_e2e.py
tests/integration/test_kb_review_telegram_e2e.py
tests/integration/test_proactive_kb_e2e.py
```

---

## Task Breakdown

### Task 1: Alembic Migration + Model Changes (Foundation)

**Files:**
- Create: `alembic/versions/..._add_si3_v2_quality_columns.py`
- Create: `alembic/versions/..._add_si3_v2_review_tables.py`
- Modify: `src/models/father.py` (ProactiveKBQueue, BotRegistry, new tables)
- Modify: `src/models/child.py` (KnowledgeBase)

**Interfaces:**
- Produces: new columns on `ProactiveKBQueue`, `KnowledgeBase`, `BotRegistry`; new tables `kb_review_audit`, `kb_quality_gate_log`, `ProactiveKBConfig` (reviewer config)

**Steps:**

- [ ] **Step 1: Write failing migration test**

```python
# tests/unit/test_migration_si3_v2_quality.py
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

def test_migration_has_quality_columns():
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", "sqlite://")
    command.upgrade(cfg, "head")
    engine = create_engine("sqlite://")
    insp = inspect(engine)
    f_cols = {c["name"] for c in insp.get_columns("f_proactive_kb_queue")}
    assert {"template", "language", "confidence", "generated_answer", "reviewed_by", "reviewed_at",
            "quality_gate_result", "quality_gate_score", "confidence_dims", "calibrated_confidence",
            "review_assignee_id", "review_sla_due", "review_started_at", "review_completed_at",
            "review_decision", "review_diff"} <= f_cols
```

- [ ] Step 2: Run test → FAIL (migration not applied)
- [ ] Step 3: Create migration 1: `alembic/versions/..._add_si3_v2_quality_columns.py` with columns on `ProactiveKBQueue`, `KnowledgeBase`, `BotRegistry`
- [ ] Step 4: Create migration 2: `alembic/versions/..._add_si3_v2_review_tables.py` with `kb_review_audit`, `kb_quality_gate_log`, `kb_review_config`
- [ ] Step 5: Update `src/models/father.py` ProactiveKBQueue model with new columns
- [ ] Step 6: Update `src/models/child.py` KnowledgeBase with new columns
- [ ] Step 7: Update `src/models/father.py` BotRegistry with `language_preference`, `reviewer_config`
- [ ] Step 8: Add new models: `KBReviewAudit`, `KBQualityGateLog`, `KBReviewConfig`
- [ ] Step 8: Run migration test → PASS
- [ ] Step 9: Commit

---

### Task 2: AnswerResult + Multi-Dim Confidence Dataclasses

**Files:**
- Create: `src/father/selfimprove/confidence.py`
- Modify: `src/father/selfimprove/proactive_kb_generation.py` (update AnswerResult)

**Interfaces:**
- Produces: `AnswerResult` (dataclass with multi-dim confidence), `ConfidenceDimensions`, `calibrate_confidence()`

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_confidence.py::test_answer_result_has_dims`

```python
def test_answer_result_has_dims():
    from src.father.selfimprove.proactive_kb_generation import AnswerResult
    r = AnswerResult(answer="test", confidence=0.8, source="llm",
                     confidence_dims={"completeness": 0.8, "accuracy": 0.7, "relevance": 0.9, "consistency": 0.85})
    assert hasattr(r, "confidence_dims")
    assert r.confidence_dims["completeness"] == 0.8
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Create `src/father/selfimprove/confidence.py` with `ConfidenceDimensions` dataclass, `compute_calibrated_confidence()`, `calibrate_confidence()` (Platt scaling)
- [ ] Step 4: Update `AnswerResult` in `proactive_kb_generation.py` to include `confidence_dims`, `calibrated_confidence`
- [ ] Step 4: Add calibration logic (Platt scaling, daily retrain via `PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS`)
- [ ] Step 5: Run test → PASS
- [ ] Step 6: Commit

---

### Task 3: Quality Gates Module

**Files:**
- Create: `src/father/selfimprove/quality_gates.py`
- Modify: `src/father/selfimprove/proactive_kb_support.py` (add env config)

**Interfaces:**
- Produces: `QualityGateResult` enum, `run_quality_gates()`, gate functions

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_quality_gates.py::test_completeness_gate`

```python
def test_completeness_gate_passes():
    from src.father.selfimprove.quality_gates import run_quality_gates
    result = run_quality_gates("Cena za šišanje je 1000 RSD, trajanje 30 min", intent="price")
    assert result["completeness"] == "PASS"
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Create `src/father/selfimprove/quality_gates.py` with 4 gates:
  - `completeness_gate()` - word count, no "ne znam", entity coverage
  - `consistency_gate()` - token overlap with KB > 0.9, no contradictions
  - `length_structure_gate()` - min/max words, required sections
  - `intent_alignment_gate()` - KL-divergence or embedding similarity
- [ ] Step 4: Add `run_quality_gates()` returning `QualityGateResult` dict
- [ ] Step 5: Add env config in `proactive_kb_support.py` (thresholds, weights)
- [ ] Step 6: Run test → PASS
- [ ] Step 7: Commit

---

### Task 4: Confidence Module (Multi-Dim + Calibration)

**Files:**
- Modify: `src/father/selfimprove/confidence.py` (extend)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_confidence.py::test_multi_dim_confidence`

```python
def test_multi_dim_confidence():
    from src.father.selfimprove.confidence import compute_confidence
    dims = {"completeness": 0.8, "accuracy": 0.7, "relevance": 0.9, "consistency": 0.85}
    conf = compute_confidence(dims)
    assert 0.0 <= conf <= 1.0
    assert abs(conf - 0.7975) < 0.01  # weighted sum
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Implement `compute_confidence(dims)` with weights from env
- [ ] Step 3: Implement `calibrate_confidence(raw_conf, is_correct_history)` using Platt scaling (logistic regression)
- [ ] Step 4: Add daily retrain job (`PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS=24`)
- [ ] Step 4: Run test → PASS
- [ ] Step 5: Commit

---

### Task 5: Calibration Pipeline

**Files:**
- Modify: `src/father/selfimprove/confidence.py` (extend)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_calibration.py::test_platt_scaling`

```python
def test_platt_scaling():
    from src.father.selfimprove.confidence import calibrate_confidence
    # Raw confidences that need calibration
    raw = [0.2, 0.4, 0.6, 0.8, 0.9]
    labels = [0, 0, 1, 1, 1]  # 0=wrong, 1=correct
    calibrated = calibrate_confidence(raw, labels)
    assert len(calibrated) == 5
    # After calibration, should be more calibrated
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Implement Platt scaling (logistic regression on raw_conf vs labels)
- [ ] Step 3: Add daily retrain scheduler (`PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS=24`)
- [ ] Step 4: Store calibration params in DB or file
- [ ] Step 5: Run test → PASS
- [ ] Step 5: Commit

---

### Task 6: Quality Gates Integration in Pipeline

**Files:**
- Modify: `src/father/selfimprove/proactive_kb_pipeline.py`
- Modify: `src/father/selfimprove/proactive_kb_support.py` (env flags)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_proactive_kb.py::test_quality_gate_integration`

```python
def test_quality_gate_blocks_low_quality(monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "true")
    # ... setup item with low quality answer
    stats = await process_proactive_kb_queue(db_cfg=db_cfg)
    assert stats["to_review"] >= 1
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Integrate `run_quality_gates()` in `process_proactive_kb_queue` after answer generation
- [ ] Step 3: Apply gate logic: PASS → auto_write, PARTIAL → review if confidence ≥ review, FAIL → review/failed
- [ ] Step 4: Store `quality_gate_result`, `quality_gate_score` on queue item
- [ ] Step 4: Run test → PASS
- [ ] Step 5: Commit

---

### Task 6: Retry v2 Module (Transient vs Permanent)

**Files:**
- Create: `src/father/selfimprove/kb_retry.py`
- Modify: `src/father/selfimprove/proactive_kb_pipeline.py`

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_retry.py::test_transient_retry`

```python
def test_transient_retry():
    from src.father.selfimprove.kb_retry import classify_error, should_retry
    assert classify_error(TimeoutError()) == "transient"
    assert classify_error(ValueError("validation")) == "permanent"
    assert should_retry("transient", 1, 3) == True
    assert should_retry("permanent", 1, 3) == False
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Create `src/father/selfimprove/kb_retry.py` with:
  - `classify_error(exc) -> "transient" | "permanent"`
  - `should_retry(classification, retry_count, max_retries) -> bool`
  - `next_retry_delta(retry_count, base_hours=1) -> timedelta`
- [ ] Step 3: Integrate in `process_proactive_kb_pipeline.py` retry logic
- [ ] Step 4: Add dead-letter alerting (`PROACTIVE_KB_DEAD_LETTER_ALERT`)
- [ ] Step 4: Run test → PASS
- [ ] Step 5: Commit

---

### Task 7: SLA Tracking + Review Assignment

**Files:**
- Modify: `src/models/father.py` (ProactiveKBQueue + new models)
- Create: `src/father/selfimprove/kb_review.py` (review logic)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review.py::test_sla_badge`

```python
def test_sla_badge():
    from src.father.selfimprove.kb_review import get_sla_status
    from datetime import datetime, timedelta, timezone
    due_soon = datetime.now(timezone.utc) + timedelta(hours=2)
    assert get_sla_status(due_soon) == "yellow"
    overdue = datetime.now(timezone.utc) - timedelta(hours=1)
    assert get_sla_status(overdue) == "red"
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 3: Add SLA columns to ProactiveKBQueue (`review_sla_due`, `review_started_at`, `review_completed_at`)
- [ ] Step 3: Implement `get_sla_status(due) -> "green"|"yellow"|"red"|"expired"`
- [ ] Step 4: Add review assignment logic (`review_assignee_id` FK to Owner)
- [ ] Step 4: Run test → PASS
- [ ] Step 5: Commit

---

### Task 8: Audit Trail + Diff

**Files:**
- Modify: `src/models/father.py` (KBReviewAudit model)
- Modify: `src/father/selfimprove/kb_review.py` (audit logging)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review.py::test_audit_trail`

```python
def test_audit_trail_logs_diff():
    from src.father.selfimprove.kb_review import log_review_action
    # ... setup item, reviewer
    log_review_action(item_id, reviewer_id, "APPROVED", old_answer="old", new_answer="new")
    # verify audit log has diff
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Add `KBReviewAudit` model with `diff_json` column
- [ ] Step 3: Implement `log_review_action()` storing old/new answer diff
- [ ] Step 3: Custom diff format: `{"old": "...", "new": "...", "action": "EDITED"}`
- [ ] Step 4: Run test → PASS
- [ ] Step 5: Commit

---

### Task 9: Dashboard API Routes

**Files:**
- Create: `src/father/routes/kb_review.py`
- Modify: `src/father/routes/__init__.py`

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review_dashboard.py::test_get_queue`

```python
async def test_get_queue():
    from aiohttp.test_utils import TestClient, TestServer
    from src.father.routes.kb_review import routes
    app = web.Application()
    app.add_routes(routes)
    client = await TestClient(TestServer(app))
    resp = await client.get("/api/kb/queue")
    assert resp.status == 200
    data = await resp.json()
    assert "items" in data
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Create `src/father/routes/kb_review.py` with:
  - `GET /api/kb/queue` (paginated, filtered)
  - `GET /api/kb/queue/{id}` (details + quality gates + diff)
  - `POST /api/kb/queue/{id}/review` (approve/edit/reject/requeue)
  - `POST /api/kb/queue/bulk` (bulk actions)
  - `GET /api/kb/stats` (counts by status, SLA)
  - `GET /api/kb/queue/stream` (SSE endpoint)
- [ ] Step 3: Register in `src/father/routes/__init__.py`
- [ ] Step 3: Run test → PASS
- [ ] Step 4: Commit

---

### Task 10: Dashboard Template + SSE

**Files:**
- Create: `src/father/templates/kb_review_partial.html`
- Create: `src/father/templates/kb_review_modal.html`
- Modify: `src/father/templates/outcomes_dashboard.html`
- Modify: `src/godfather/routes/outcomes_dashboard.py`
- Modify: `src/father/routes/kb_review.py` (SSE endpoint)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review_dashboard.py::test_tab_render`

```python
def test_tab_renders():
    from src.godfather.services import get_dashboard_context
    ctx = await get_dashboard_context(db_cfg)
    assert "kb_queue_stats" in ctx
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Create `src/father/templates/kb_review_partial.html` with:
  - Table with columns (Question, Intent, Confidence, Quality Gates, Status, Assignee, SLA, Actions)
  - Filters (status, bot, template, date range)
  - Pagination, sorting
  - Bulk actions dropdown
  - SSE listener for `kb_queue_update`
- [ ] Step 3: Create modal template for diff/edit
- [ ] Step 3: Add Proactive KB tab to `outcomes_dashboard.html`
- [ ] Step 4: Add SSE endpoint `GET /api/kb/queue/stream` in `kb_review.py`
- [ ] Step 4: Update `outcomes_dashboard.py` to include KB queue stats
- [ ] Step 4: Add SSE client JS in partial
- [ ] Step 5: Run test → PASS
- [ ] Step 5: Commit

---

### Task 11: Telegram `/kb_review` Handlers

**Files:**
- Create: `src/father/telegram/kb_review_handlers.py`
- Modify: `src/father/telegram/__init__.py`

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review_telegram.py::test_kb_review_command`

```python
async def test_kb_review_command():
    from src.father.telegram.kb_review_handlers import kb_review_cmd
    from unittest.mock import AsyncMock, MagicMock
    update = AsyncMock()
    update.effective_user.id = 42
    context = AsyncMock()
    context.args = []
    await kb_review_cmd(update, context)
    update.message.reply_text.assert_called()
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Create `src/father/telegram/kb_review_handlers.py` with:
  - `kb_review_cmd()` - lists queue items with inline buttons
  - Callback handlers: `approve`, `edit`, `reject`, `requeue`, `details`
  - Inline keyboard: `✅ Approve`, `✏️ Edit`, `❌ Reject`, `🔄 Requeue`, `📋 Details`
  - Pagination support
- [ ] Step 3: Register in `src/father/telegram/__init__.py`
- [ ] Step 3: Run test → PASS
- [ ] Step 4: Commit

---

### Task 12: SSE Endpoint + Client

**Files:**
- Modify: `src/father/routes/kb_review.py` (SSE endpoint)
- Modify: `src/father/templates/kb_review_partial.html` (SSE client)

**Steps:**

- [ ] Step 1: Write failing test `tests/unit/test_kb_review_dashboard.py::test_sse_endpoint`

```python
async def test_sse_endpoint():
    # ... connect to SSE endpoint, verify events
```

- [ ] Step 2: Run test → FAIL
- [ ] Step 2: Add `GET /api/kb/queue/stream` endpoint with SSE
- [ ] Step 3: Event format: `event: kb_queue_update\ndata: {"counts": {...}, "item_id": 123, "action": "review_complete"}\n\n`
- [ ] Step 3: Add SSE client JS in `kb_review_partial.html` (EventSource, auto-reconnect)
- [ ] Step 4: Run test → PASS
- [ ] Step 4: Commit

---

### Task 13: Dashboard Template + Modal

**Files:**
- Create: `src/father/templates/kb_review_partial.html`
- Create: `src/father/templates/kb_review_modal.html`
- Modify: `src/father/templates/outcomes_dashboard.html`
- Modify: `src/godfather/routes/outcomes_dashboard.py`

**Steps:**

- [ ] Step 1: Write failing test (render check)
- [ ] Step 2: Create partial with table, filters, pagination, bulk actions, SSE listener
- [ ] Step 2: Create modal template for diff/edit
- [ ] Step 3: Add "Proactive KB" tab to `outcomes_dashboard.html`
- [ ] Step 3: Add KB queue stats to dashboard context in `outcomes_dashboard.py`
- [ ] Step 4: Commit

---

### Task 14: Telegram `/kb_review` Handlers (continued)

**Files:**
- Modify: `src/father/telegram/kb_review_handlers.py`
- Modify: `src/father/telegram/__init__.py`

**Steps:**

- [ ] Step 1: Implement callback handlers (`approve`, `edit`, `reject`, `requeue`, `details`)
- [ ] Step 2: Add pagination support
- [ ] Step 2: Register handlers in `src/father/telegram/__init__.py`
- [ ] Step 3: Commit

---

### Task 13: Integration Tests

**Files:**
- Create: `tests/integration/test_kb_review_dashboard_e2e.py`
- Create: `tests/integration/test_kb_review_telegram_e2e.py`
- Create: `tests/integration/test_proactive_kb_e2e.py` (extend)

**Steps:**

- [ ] Step 1: Dashboard E2E - create items, verify queue appears, filter, bulk actions, SSE update
- [ ] Step 2: Telegram E2E - `/kb_review` command, callbacks, approve/edit/reject flow
- [ ] Step 2: Full pipeline E2E - enqueue → process → quality gates → review → KB write
- [ ] Step 3: Run all integration tests → PASS
- [ ] Step 3: Commit

---

### Task 14: Unit Tests for New Modules

**Files:**
- Create: `tests/unit/test_quality_gates.py`
- Create: `tests/unit/test_confidence.py`
- Create: `tests/unit/test_calibration.py`
- Create: `tests/unit/test_kb_review_dashboard.py`
- Create: `tests/unit/test_kb_review_telegram.py`
- Create: `tests/unit/test_kb_retry.py`
- Create: `tests/unit/test_calibration.py`

**Steps:**

- [ ] Step 1: Write tests for each new module (follow TDD)
- [ ] Step 2: Run all unit tests → PASS
- [ ] Step 2: Run full suite → PASS
- [ ] Step 3: Commit

---

### Task 15: Integration Test + Final Verification

**Files:**
- Create: `tests/integration/test_proactive_kb_e2e.py` (extend)
- Create: `tests/integration/test_kb_review_dashboard_e2e.py`
- Create: `tests/integration/test_kb_review_telegram_e2e.py`

**Steps:**

- [ ] Step 1: Full pipeline E2E: enqueue → process → quality gates → review (dashboard + telegram) → KB write
- [ ] Step 2: Dashboard E2E: create items, filter, bulk actions, SSE real-time update
- [ ] Step 2: Telegram E2E: `/kb_review`, callbacks, approve/edit/reject/requeue
- [ ] Step 3: Run full test suite → PASS
- [ ] Step 3: Run ruff → clean
- [ ] Step 3: Commit

---

## Summary

**Total Tasks:** 15
**Estimated Effort:** ~7.5 hours (per design spec)
**Rollout:** Feature flag `PROACTIVE_KB_QUALITY_GATES=false` → per-bot enable → full rollout

---

**Plan saved to:** `docs/superpowers/plans/2026-09-22-si3-v2-proactive-kb-quality-gates-plan.md`