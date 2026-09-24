# Golden-set Eval Gate Completions — Design Spec

**Date:** 2026-09-24
**Scope:** A (Golden-set eval gate completions: SI-6/7-v1-1 + v1-5 + v1-12/13)
**Status:** Approved for implementation

---

## 1. Overview

Complete the pre-deploy evaluation gate (SI-6/7 §8) by adding the missing pieces that were deferred from MVP v1:
- Persist `golden_set` reference on proposals and KB/review queues (migration + model)
- Symmetric `reject_proposal` endpoint (mirror of existing `approve_proposal`)
- Rollback history endpoint with pagination/filtering
- Wire both into `optimizer.py` routes

This is a **minimal delta** (Approach 1) — no new tables, no audit log table, focused on closing the v1 gaps.

---

## 2. Architecture

### 2.1 Data Model Changes

| Table | Column | Type | Nullable | Purpose |
|-------|--------|------|----------|---------|
| `f_optimizer_change_proposals` | `golden_set` | VARCHAR(100) | YES | Which golden set was used for pre-deploy eval |
| `f_proactive_kb_queue` | `golden_set` | VARCHAR(100) | YES | Track eval for KB enrichment items |
| `f_cross_bot_review_queue` | `golden_set` | VARCHAR(100) | YES | Track eval for cross-bot review items |

ORM models (`OptimizerChangeProposal`, `ProactiveKBQueue`, `CrossBotReviewQueue`) get `golden_set: Mapped[str | None]` field.

### 2.2 New Functions (in `optimizer_ops.py`)

```python
async def reject_proposal(
    db_cfg,
    proposal_id: int,
    reviewed_by: str = "human",
    reason: str | None = None
) -> dict:
    """
    Symmetric to approve_proposal.
    Sets status="rejected", reviewed_by, reviewed_at=now,
    writes reason into existing `reasoning` column.
    """
```

```python
async def get_rollback_history(
    db_cfg,
    page: int = 1,
    limit: int = 20,
    experiment_id: int | None = None,
    from_date: datetime | None = None
) -> dict:
    """
    Returns paginated rollback history from TWO sources:
    1. Manual rollbacks (rejected proposals): OptimizerChangeProposal where status='rejected'
       (created by reject_proposal)
    2. Auto rollbacks: ExperimentEvent where event_type='auto_rollback'
       (created by auto_rollback cron)
    
    Both sources unified into items with fields:
    - id (proposal_id or event_id)
    - type: 'manual' | 'auto'
    - proposal_id (for manual) / variant_id (for auto)
    - experiment_id
    - reason
    - rolled_back_at (reviewed_at for manual, created_at for auto)
    - rolled_back_by (reviewed_by for manual, 'auto_rollback_cron' for auto)
    
    Query filters by experiment_id and from_date on the timestamp field.
    Returns: {"items": [...], "page": page, "limit": limit, "total": total_count}
    """
```

### 2.3 New Routes (in `optimizer.py`)

| Method | Path | Handler | Request | Response |
|--------|------|---------|---------|----------|
| POST | `/optimizer/proposals/{id}/reject` | `optimizer_proposals_reject_handler` | JSON: `{reviewed_by?, reason?}` | `{"status":"ok", "proposal_id": N, "status":"rejected"}` |
| GET | `/optimizer/rollback/history` | `optimizer_rollback_history_handler` | Query: `page, limit, experiment_id, from_date` | Paginated JSON (see above) |

### 2.4 Migration Strategy

- **Single migration** with `batch=False` (SQLite-safe)
- Uses `op.execute("ALTER TABLE ... ADD COLUMN golden_set VARCHAR(100)")` for all 3 tables
- `down_revision = "20260922_120001"` (current alembic head, verified)
- No FK constraints on `golden_set` (it's a fixture name reference, not a DB FK)

---

## 3. Components

### 3.1 Migration File
```
alembic/versions/<uuid>_golden_set_columns.py
```
- `_is_sqlite()` + `_schema_arg()` pattern (consistent with SI-5 v2 bandit migration)
- `upgrade()`: 3 `op.execute(ALTER TABLE ... ADD COLUMN golden_set VARCHAR(100))`
- `downgrade()`: 3 `op.drop_column(...)` (Alembic supports this with batch=False on SQLite)

### 3.2 Model Updates (3 files)
| Model | File | Import Path |
|-------|------|-------------|
| `OptimizerChangeProposal` | `src/models/father/optimizer_models.py` | `from src.models.father.optimizer_models import OptimizerChangeProposal` |
| `ProactiveKBQueue` | `src/models/father/proactive_kb_models.py` | `from src.models.father.proactive_kb_models import ProactiveKBQueue` |
| `CrossBotReviewQueue` | `src/models/father/cross_bot_kb_models.py` | `from src.models.father.cross_bot_kb_models import CrossBotReviewQueue` |

Add to each model class:
```python
golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)
```

### 3.3 `optimizer_ops.py` Additions
- `reject_proposal` (see 2.2)
- `get_rollback_history` (see 2.2)

### 3.4 Route Handlers (`src/father/routes/optimizer.py`)
- `optimizer_proposals_reject_handler` (POST /optimizer/proposals/{id}/reject)
- `optimizer_rollback_history_handler` (GET /optimizer/rollback/history)
- Update `__all__` exports

### 3.5 Registration (`src/father/routes/__init__.py`)
Add both handlers to route registration (same pattern as existing optimizer routes).

---

## 4. Data Flow

### Reject Proposal Flow
```
Client POST /optimizer/proposals/123/reject {reviewed_by, reason}
    → optimizer_proposals_reject_handler
        → reject_proposal(db_cfg, 123, reviewed_by, reason)
            → load OptimizerChangeProposal(id=123)
            → set status="rejected", reviewed_by, reviewed_at=now, reasoning=reason
            → commit
            → return {"ok": True, "proposal_id": 123, "status": "rejected"}
```

### Rollback History Flow
```
Client GET /optimizer/rollback/history?page=1&limit=20&experiment_id=5
    → optimizer_rollback_history_handler
        → parse query params
        → get_rollback_history(db_cfg, page=1, limit=20, experiment_id=5, from_date=None)
            → Source 1: OptimizerChangeProposal WHERE status='rejected'
               → filter by experiment_id (parse from target "experiment:N:variant:M")
               → filter by from_date on reviewed_at
            → Source 2: ExperimentEvent WHERE event_type='auto_rollback'
               → filter by experiment_id direct column
               → filter by from_date on created_at
            → UNION + sort by timestamp DESC
            → paginate, return unified dict
        → return paginated JSON
```

---

## 5. Error Handling

| Scenario | HTTP Status | Response |
|----------|-------------|----------|
| Proposal not found | 404 | `{"status":"error","error":"proposal N not found"}` |
| Invalid proposal_id | 400 | `{"status":"error","error":"invalid proposal_id"}` |
| Proposal not in pending/approved state | 400 | `{"status":"error","error":"proposal not rejectable"}` |
| DB error | 500 | `{"status":"error","error":"..."}` |

`get_rollback_history`: invalid query params → 400; DB error → 500.

---

## 6. Testing

### Migration Test
`tests/unit/test_migration_golden_set.py`:
- Fresh SQLite → `alembic upgrade head` → verify 3 columns exist
- Fresh PG (CI) → same

### Unit Tests (extend existing)
`tests/unit/test_optimizer_ops.py`:
- `test_reject_proposal_sets_status_rejected`
- `test_reject_proposal_writes_reason_to_reasoning`
- `test_reject_proposal_returns_correct_shape`
- `test_get_rollback_history_pagination`
- `test_get_rollback_history_filter_by_experiment_id`
- `test_get_rollback_history_filter_by_from_date`
- `test_get_rollback_history_includes_auto_rollbacks`

`tests/unit/test_optimizer_routes.py`:
- `test_reject_proposal_endpoint_200`
- `test_reject_proposal_endpoint_404`
- `test_rollback_history_endpoint_pagination`
- `test_rollback_history_endpoint_filters`

### Integration Test
`tests/unit/test_si6_si7_integration.py`:
- Full flow: create proposal → approve → reject → verify rollback history entry

---

## 7. Scope Boundaries (YAGNI)

**NOT included in this spec:**
- New `optimizer_audit_log` table (Approach 2 rejected)
- Webhook/notification on reject (out of scope)
- Bulk reject endpoint (not needed)
- Soft-delete/restore for proposals (not needed)
- Golden set versioning/metadata tables (v1.1 scope)

---

## 8. Dependencies

- Current alembic head (run `.venv/bin/alembic heads` at implementation time)
- Existing `OptimizerChangeProposal` model + `approve_proposal` function
- Existing `auto_rollback_check` creates proposals with status='rolled_back' (verify)
- Existing route registration pattern in `__init__.py`

---

## 9. Rollout

Feature flag: `OPTIMIZER_ENABLED` (already exists). These endpoints only work when optimizer is enabled (existing guard in `optimizer_assignment.py` not applied to routes; routes always mounted but return 400 if optimizer disabled — acceptable).

No behavior change when `OPTIMIZER_ENABLED=false` — endpoints simply operate on proposals table which is only populated when optimizer runs.

---

## 10. Acceptance Criteria

1. Migration passes on SQLite and PostgreSQL (CI)
2. `reject_proposal` symmetric with `approve_proposal` (same fields, same semantics)
3. `GET /optimizer/rollback/history` returns paginated results with filters
4. All new tests pass (unit + integration)
5. Ruff clean on all new/modified files
6. No regression in existing optimizer/bandit tests