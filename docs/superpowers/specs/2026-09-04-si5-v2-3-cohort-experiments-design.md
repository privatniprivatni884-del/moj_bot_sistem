# SI-5 v2-3: Cohort Experiments — Design Specification

**Status**: Draft (for review)
**Date**: 2026-09-04
**Prerequisites**: SI-5 v1 (A/B Testing — implemented), SI-5 v2 (Multi-Armed Bandit — implemented)
**Related**: `docs/superpowers/plans/2026-08-30-si5-abtesting.md`, `docs/superpowers/plans/2026-09-02-si5-v2-multi-armed-bandit.md`

---

## 0. Purpose & Scope

Extends SI-5 v1/v2 (A/B + Bandit) with **cohort-based experimentation**: global cohort registry, criteria-driven definitions, per-cohort traffic allocation, segmented analysis, and full audit/monitoring.

---

## 1. Architecture & Data Flow

(See Section 1 in conversation — complete with all 8 enhancement items)

---

## 2. Data Models (All 8 Items)

### 2.1 `f_user_cohort` — Global Cohort Registry
```sql
CREATE TABLE f_user_cohort (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    cohort_name VARCHAR(50) NOT NULL,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}',
    expires_at TIMESTAMPTZ,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (user_id)
);
CREATE INDEX ix_user_cohort_cohort ON f_user_cohort(cohort_name);
CREATE INDEX ix_user_cohort_expires ON f_user_cohort(expires_at) WHERE expires_at IS NOT NULL;
```

### 2.2 `f_cohort_definition` — Cohort Configurations
```sql
CREATE TABLE f_cohort_definition (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(50) NOT NULL UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    description TEXT,
    priority INT NOT NULL DEFAULT 0,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    criteria JSONB NOT NULL DEFAULT '{}',
    reeval_cron VARCHAR(50),
    reeval_trigger JSONB DEFAULT '{}',
    assignment_ttl_days INT DEFAULT 30,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 2.3 `f_user_cohort_history` — Audit Trail
```sql
CREATE TABLE f_user_cohort_history (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    old_cohort VARCHAR(50),
    new_cohort VARCHAR(50) NOT NULL,
    reason VARCHAR(100) NOT NULL,
    changed_by VARCHAR(50) NOT NULL DEFAULT 'system',
    metadata JSONB DEFAULT '{}',
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_cohort_history_user ON f_user_cohort_history(user_id);
CREATE INDEX ix_cohort_history_changed ON f_user_cohort_history(changed_at);
```

### 2.4 `f_cohort_health` — Health Monitoring
```sql
CREATE TABLE f_cohort_health (
    id BIGSERIAL PRIMARY KEY,
    cohort_name VARCHAR(50) NOT NULL,
    measured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    total_users INT NOT NULL DEFAULT 0,
    active_users INT NOT NULL DEFAULT 0,
    new_users_24h INT NOT NULL DEFAULT 0,
    churned_users_24h INT NOT NULL DEFAULT 0,
    assignment_stability_pct FLOAT,
    drift_rate_24h FLOAT,
    reeval_triggered_24h INT NOT NULL DEFAULT 0,
    drift_alert BOOLEAN NOT NULL DEFAULT FALSE,
    size_alert BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (cohort_name, measured_at)
);
CREATE INDEX ix_cohort_health_cohort ON f_cohort_health(cohort_name);
CREATE INDEX ix_cohort_health_measured ON f_cohort_health(measured_at);
```

### 2.5 `f_experiment` Extensions
```python
cohort_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
cohort_allocation: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
assignment_ttl_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
cohort_consistency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

### 2.6 `f_experiment_assignment` — New Assignment Type
```python
# assignment_type values: "bot", "template", "user", "cohort"  <-- NEW
```

### 2.7 `f_cohort_assignment_ttl` — Per-Experiment Cohort TTL
```sql
CREATE TABLE f_cohort_assignment_ttl (
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    cohort_name VARCHAR(50) NOT NULL,
    ttl_days INT NOT NULL DEFAULT 30,
    reeval_on_expiry BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (experiment_id, cohort_name)
);
```

### 2.8 New Indexes & Constraints
- `f_user_cohort`: unique(user_id), idx(cohort_name), idx(expires_at) partial
- `f_cohort_definition`: unique(name), idx(priority)
- `f_user_cohort_history`: idx(user_id), idx(changed_at)
- `f_cohort_health`: unique(cohort_name, measured_at)

---

## 3. Assignment Engine & Cohort Resolution Logic

### 3.1 New Module: `src/father/selfimprove/cohort_registry.py`

**Exports:**
- `get_user_cohort(user_id, db_cfg) -> str | None`
- `assign_user_cohort(user_id, cohort_name, reason, metadata, db_cfg) -> UserCohort`
- `resolve_cohort_precedence(user_id, db_cfg) -> str`
- `re_evaluate_user_cohort(user_id, db_cfg) -> str | None`

**Logic:**
```python
async def resolve_cohort_precedence(user_id: int, db_cfg) -> str | None:
    """Resolve user's cohort using CohortDefinition priority."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get active cohort definitions ordered by priority DESC
        definitions = await session.execute(
            select(CohortDefinition).where(
                CohortDefinition.is_active.is_(True)
            ).order_by(CohortDefinition.priority.desc())
        )
        defs = list(definitions.scalars().all())
        
        # Get user profile data for criteria evaluation
        user_profile = await _build_user_profile(user_id, session)
        
        for defn in defs:
            if _matches_criteria(user_profile, defn.criteria):
                return defn.name
        
        # Fallback to default
        default = await session.scalar(
            select(CohortDefinition).where(CohortDefinition.is_default.is_(True))
        )
        return default.name if default else None
```

### 3.2 Module: `src/father/selfimprove/cohort_criteria.py`

**Exports:**
- `_matches_criteria(profile: dict, criteria: dict) -> bool`
- `_build_user_profile(user_id: int, session) -> dict`
- `evaluate_reeval_trigger(user_id: int, trigger: dict, session) -> bool`

**Criteria matching:** intent, template, tenure_days range, value_tier range, min_appointments, geo.

### 3.3 Module: `src/father/selfimprove/cohort_assignment.py`

**Exports:**
- `get_cohort_assignment(exp_id, cohort_name, db_cfg) -> ExperimentVariant | None`
- `get_variant_for_request_with_cohort(...)` — wraps v1/v2 assignment

**Cohort allocation logic:**
```python
async def get_cohort_variant(exp: Experiment, cohort_name: str, db_cfg) -> ExperimentVariant | None:
    if not exp.cohort_enabled or not exp.cohort_allocation:
        return None
    
    alloc = exp.cohort_allocation.get(cohort_name)
    if not alloc:
        return None
    
    # Check per-cohort holdout
    holdout = alloc.get("holdout", 0.0)
    if holdout > 0:
        holdout_key = f"{exp.id}:cohort:{cohort_name}:{user_id}:{session_id}"
        if _hash_to_float(holdout_key) < holdout:
            return None
    
    # Get variant
    variant_name = alloc.get("variant")
    if variant_name:
        variants = await _get_variants_for_experiment(exp.id, sm)
        for v in variants:
            if v.name == variant_name:
                return v
    
    # Fallback to weight-based within cohort
    weight = alloc.get("weight", 1.0)
    # ... weighted selection
```

### 3.4 Updated `get_variant_for_request` (in `assignment.py`)

**New priority order:**
1. Holdout check (global + per-cohort)
2. Ramp check
3. **Bot-level assignment**
4. **Template-level assignment**
5. **Cohort-level assignment** <-- **NEW** (posle template, pre user)
6. **User/session-level assignment**
7. Weighted random

**Cohort resolution flow:**
```python
# Inside get_variant_for_request
# ... after template assignment ...

# NEW: Cohort-level assignment
if exp.cohort_enabled:
    cohort_name = await resolve_cohort_precedence(user_id, db_cfg)
    if cohort_name:
        # Check per-cohort holdout
        alloc = exp.cohort_allocation.get(cohort_name, {})
        if alloc.get("holdout", 0) > 0:
            if _hash_to_float(f"{exp.id}:cohort:{cohort_name}:{user_id}:{session_id}") < alloc["holdout"]:
                return None
        
        cohort_variant = await get_cohort_assignment(exp.id, cohort_name, db_cfg)
        if cohort_variant:
            # Persist cohort assignment
            await assign_entity(exp.id, cohort_variant.id, "cohort", cohort_name)
            return cohort_variant
```

### 3.5 Cohort Re-evaluation Cron (`cohort_scheduler.py`)

```python
async def cron_cohort_reeval(app) -> None:
    """Re-evaluate user cohorts based on CohortDefinition.re_eval_cron."""
    # 1. Get all active cohort definitions with reeval_cron
    # 2. For each, find users whose cohort expired or trigger matches
    # 3. Re-evaluate criteria, assign new cohort if changed
    # 4. Write to UserCohort + UserCohortHistory

async def cron_cohort_health(app) -> None:
    """Daily cohort health metrics (size, drift, stability)."""
    # Compute per-cohort metrics, write to f_cohort_health
    # Alert if drift_rate > COHORT_DRIFT_THRESHOLD or size < COHORT_MIN_SIZE_ALERT
```

### 3.6 Cohort TTL / Refresh Logic (#7)

```python
async def check_cohort_ttl(exp: Experiment, cohort_name: str, user_id: int, db_cfg) -> bool:
    """Check if cohort assignment expired for this experiment."""
    if not exp.assignment_ttl_days:
        return False  # no TTL
    
    # Check f_cohort_assignment_ttl or exp.assignment_ttl_days
    ttl_days = exp.assignment_ttl_days
    
    # Get last cohort assignment timestamp
    assignment = await get_cohort_assignment_ts(exp.id, cohort_name, user_id, db_cfg)
    if not assignment:
        return True  # never assigned -> needs assignment
    
    age_days = (datetime.now(timezone.utc) - assignment.assigned_at).days
    return age_days >= ttl_days
```

### 3.7 Cross-Experiment Cohort Consistency (#8)

- `UserCohort` is **global** (per user, not per experiment)
- When `Experiment.cohort_consistency=True` (default), the cohort name from `UserCohort` is reused across experiments
- Only changes when `resolve_cohort_precedence` returns different name (criteria changed or re-eval triggered)

---

## 4. Segmented Analysis & Cohort Sequential Testing

### 4.1 Extended `analysis.py`

```python
async def compute_cohort_metrics(
    exp_id: int, cohort_name: str, window_days: int, db_cfg
) -> dict:
    """Compute metrics for a specific cohort within experiment."""
    # Filter decisions/assignments by cohort
    # Compute metrics same as aggregate_results but filtered
    pass

async def aggregate_results_by_cohort(
    exp_id: int, window_days: int = 7, db_cfg=None
) -> dict[str, ExperimentResults]:
    """Returns {cohort_name: ExperimentResults} for all cohorts in experiment."""
    pass
```

### 4.2 Per-Cohort Sequential Testing

```python
# In sequential_test.py
async def update_cohort_sequential_test(
    exp_id: int, cohort_name: str, variant_results: dict
) -> SequentialResult:
    """Pocock/OBF boundary per cohort."""
    pass

async def should_stop_early_for_cohort(exp_id: int, cohort_name: str) -> bool:
    pass
```

### 4.3 Per-Cohort Guardrails

```python
# In guardrails.py
async def check_cohort_guardrails(exp_id: int, cohort_name: str) -> GuardrailResult:
    """Evaluate cost/outcome guardrails per cohort."""
    pass
```

---

## 5. API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/abtest/cohorts/definitions` | Create cohort definition |
| GET | `/abtest/cohorts/definitions` | List cohort definitions |
| PUT | `/abtest/cohorts/definitions/{name}` | Update cohort definition |
| POST | `/abtest/cohorts/assign` | Manually assign user to cohort |
| GET | `/abtest/cohorts/health` | Cohort health metrics |
| GET | `/abtest/experiments/{id}/results/by-cohort` | Segmented results |
| POST | `/abtest/cohorts/reeval/{user_id}` | Trigger manual re-eval |

---

## 6. Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: cohort precedence | Priority resolution, default fallback |
| Unit: criteria matching | Intent/template/tenure/value_tier match |
| Unit: cohort assignment | Per-cohort holdout, weight, variant mapping |
| Unit: re-eval logic | TTL expiry, trigger match, criteria change |
| Unit: cohort health metrics | Size, drift, stability computation |
| Integration: full lifecycle | Create cohort def → assign users → run exp → segmented results |
| Integration: cross-exp consistency | Same user, multiple experiments -> same cohort |
| Integration: TTL refresh | Expired assignment -> re-eval -> new cohort |

---

## 7. Migration Order

1. `f_cohort_definition` (no FK dependencies)
2. `f_user_cohort` (FK to Owner)
3. `f_user_cohort_history` (FK to Owner)
4. `f_cohort_health` (standalone)
5. `f_cohort_assignment_ttl` (FK to f_experiments)
6. `f_experiment` new columns (cohort_enabled, cohort_allocation, assignment_ttl_days, cohort_consistency)
7. `f_experiment_assignment` -- extend assignment_type check constraint to include "cohort"

---

## 8. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-09-04-si5-v2-3-cohort-experiments-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**
