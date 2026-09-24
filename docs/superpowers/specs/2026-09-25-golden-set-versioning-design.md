# Golden Set Versioning — Design Spec

**Date:** 2026-09-25
**Scope:** v1-17 (GoldenSetMetadata table + versioning + migration)
**Status:** Approved for implementation

---

## 1. Overview

Add proper versioning for golden sets to replace the current name-only `golden_set` VARCHAR(100) columns with a normalized `GoldenSetMetadata` table and FK references. This enables:
- Multiple versions per golden set name
- Deprecation workflow with `is_active` flag
- Audit trail via FK in `EvaluationHistory`
- Type-safe API with `version_id` instead of strings

---

## 2. Architecture

### 2.1 Data Model

#### New Table: `golden_set_metadata`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | Integer | PK, autoincrement |
| `name` | VARCHAR(100) | NOT NULL |
| `version` | VARCHAR(20) | NOT NULL (semver: "1.0.0") |
| `description` | TEXT | NULL |
| `tags` | JSONB | NULL, default `[]` |
| `author` | VARCHAR(50) | NOT NULL, default "system" |
| `is_active` | Boolean | NOT NULL, default true |
| `deprecated_at` | DateTime(timezone) | NULL |
| `created_at` | DateTime(timezone) | NOT NULL, server_default=now() |
| `updated_at` | DateTime(timezone) | NOT NULL, server_default=now() |

**Unique constraint:** `(name, version)` — each name can have multiple versions.

#### FK Columns (added to existing tables)

| Table | Column | Type | FK Target |
|-------|--------|------|-----------|
| `f_optimizer_change_proposals` | `golden_set_version_id` | Integer | `golden_set_metadata.id` |
| `f_proactive_kb_queue` | `golden_set_version_id` | Integer | `golden_set_metadata.id` |
| `f_cross_bot_review_queue` | `golden_set_version_id` | Integer | `golden_set_metadata.id` |

**FK constraint:** `ON DELETE RESTRICT` — prevents deleting a version that's still referenced.

**Legacy columns:** `golden_set` (VARCHAR(100)) retained for backward compatibility; deprecated but not removed.

#### ORM Models

```python
class GoldenSetMetadata(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_golden_set_metadata"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_golden_set_name_version"),
        {"schema": FATHER_SCHEMA},
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    author: Mapped[str] = mapped_column(String(50), nullable=False, default="system")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

# In OptimizerChangeProposal, ProactiveKBQueue, CrossBotReviewQueue:
golden_set_version_id: Mapped[int | None] = mapped_column(
    Integer, ForeignKey("f_golden_set_metadata.id", ondelete="RESTRICT"), nullable=True
)
```

---

## 3. Migration Strategy (Two Migrations)

### M1: `20260925_01_golden_set_metadata.py`
- Create `f_golden_set_metadata` table
- Add `golden_set_version_id` (nullable, no FK) to 3 tables
- Insert seed row: `('booking_v1', '1.0.0', 'Original booking golden set', 'system', true)`

### M2: `20260925_02_golden_set_version_fk.py`
- Backfill `golden_set_version_id` from `golden_set` name:
  ```sql
  UPDATE f_optimizer_change_proposals SET golden_set_version_id = gsm.id
  FROM golden_set_metadata gsm
  WHERE gsm.name = f_optimizer_change_proposals.golden_set
    AND gsm.version = '1.0.0'
    AND f_optimizer_change_proposals.golden_set IS NOT NULL;
  ```
  (Repeat for `f_proactive_kb_queue`, `f_cross_bot_review_queue`)
- Add FK constraints with `ON DELETE RESTRICT`

---

## 4. API Endpoints

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| GET | `/optimizer/golden-sets` | `golden_sets_list_handler` | List all metadata (supports `?name=&active_only=true`) |
| POST | `/optimizer/golden-sets` | `golden_sets_create_handler` | Create new golden set version |
| GET | `/optimizer/golden-sets/{name}/versions` | `golden_set_versions_handler` | List all versions for a name |
| GET | `/optimizer/golden-sets/{name}/versions/{version}` | `golden_set_version_handler` | Get specific version |
| PUT | `/optimizer/golden-sets/{name}/versions/{version}` | `golden_set_update_handler` | Update metadata (description, tags, is_active) |
| POST | `/optimizer/golden-sets/{name}/versions/{version}/deprecate` | `golden_set_deprecate_handler` | Set `is_active=false`, `deprecated_at=now` |

### `evaluate_variant` Integration

**Signature change:**
```python
async def evaluate_variant(
    variant_id: int,
    golden_set_name: str,
    golden_set_version_id: int | None = None,  # NEW: optional, default latest active
    variant_config: dict | None = None,
    db_cfg: Any = None,
) -> dict:
```

**Logic:**
- If `golden_set_version_id` provided → validate exists and is_active
- If not provided → fetch latest active version for `golden_set_name`
- Load fixture by `golden_set_name` (fixture name unchanged)
- Response includes `golden_set_version_id` used

---

## 5. Components

### 5.1 Migration Files
- `alembic/versions/20260925_01_golden_set_metadata.py`
- `alembic/versions/20260925_02_golden_set_version_fk.py`

### 5.2 Model Updates
- `src/models/father/golden_set_metadata.py` (new file)
- `src/models/father/__init__.py` — export
- Update 3 existing models: add `golden_set_version_id` FK column

### 5.3 Service Layer
- `src/father/selfimprove/golden_set_metadata.py` — CRUD + version resolution logic

### 5.4 Route Handlers
- `src/father/routes/optimizer.py` — 6 new handlers
- `src/father/routes/__init__.py` — register routes

### 5.5 `eval_gate.py` Changes
- `evaluate_variant` — add `golden_set_version_id` parameter, resolution logic
- `load_golden_set_with_fallback` — unchanged (fixture loading by name)

---

## 6. Testing

| Test File | Coverage |
|-----------|----------|
| `tests/unit/test_migration_golden_set_metadata.py` | M1 upgrade/downgrade |
| `tests/unit/test_migration_golden_set_version_fk.py` | M2 backfill + FK |
| `tests/unit/test_golden_set_metadata.py` | CRUD + version resolution |
| `tests/unit/test_optimizer_routes.py` | 6 new endpoint tests |
| `tests/unit/test_eval_gate.py` | `evaluate_variant` with `version_id` |

---

## 7. Acceptance Criteria

1. Both migrations pass on SQLite and PostgreSQL
2. Backfill correctly maps existing `golden_set` names to v1.0.0
3. FK constraints prevent deletion of referenced versions
4. `evaluate_variant` works with both `version_id` and name-only (latest active)
5. Deprecation endpoint marks version inactive, blocks new references
6. All new tests pass, ruff clean, no regression in existing optimizer tests

---

## 8. Rollout

Feature flag: `OPTIMIZER_ENABLED` (existing). No behavior change when disabled.

Backward compatibility: `golden_set` VARCHAR columns retained; `evaluate_variant` defaults to latest active version when `version_id` not provided.

---

## 9. Dependencies

- Current alembic head: `20260924_120000` (golden_set columns)
- Existing `GoldenSetMetadata` not yet created
- `EvaluationHistory` already has `golden_set_version` column (string) — will align to FK in future
