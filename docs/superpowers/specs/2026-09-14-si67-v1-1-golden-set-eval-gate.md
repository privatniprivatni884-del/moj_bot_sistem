# SI-6/7-v1-1: Golden-set Eval Gate — Design Specification

**Status**: Draft → For Review  
**Date**: 2026-09-14  
**Related**: SI-6/7-v1-2 (Auto-rollback cron), SI-5-v2-2 (Power Analysis), SI-5-v2-1 (Bandit allocation)  
**Prerequisites**: SI-5-v2-2 (Power Analysis & Sample Size Calculator) ✅, SI-5-v2-1 (Bandit Allocation) ✅, SI-5-v2 (A/B Testing Framework) ✅

---

## 1. Overview & Goals

### Current State (Implemented)
| Component | File | Status |
|-----------|------|--------|
| Golden-set evaluation | `src/father/selfimprove/eval_gate.py` | ✅ Implemented |
| LLM-as-Judge | `eval_gate.py::_judge_response()` | ✅ Implemented |
| Auto-rollback logic | `src/father/selfimprove/optimizer_ops.py` | ✅ Implemented (`auto_rollback_check`, `auto_rollback`) |
| Auto-rollback cron entry | `src/father/selfimprove/rollback_cron.py` | ✅ Implemented |
| Auto-rollback cron registration | `src/father/scheduler.py` | ✅ Registered (hourly) |
| Config defaults | `optimizer_config.py` | ✅ Implemented (`eval.*`, `auto_rollback.*`) |
| API endpoint | `/optimizer/evaluate` | ✅ Implemented |
| Golden set fixtures | `tests/fixtures/golden_sets/booking_v1.json` | ✅ Exists |
| Pre-deploy gate logic | `optimizer_ops.py:evaluate_and_gate_variant()` | ✅ Implemented |
| Pre-deploy gate integration | `approve_proposal()` calls `evaluate_and_gate_variant()` | ✅ Implemented |

### Gaps (To Address)
| Gap | Description | Priority |
|-----|-------------|----------|
| **golden_set column on OptimizerChangeProposal** | Model + migration missing — needed to persist which golden set was used for evaluation | 🔴 High |
| **golden_set column on ProactiveKBQueue** | Model + migration missing — track golden set on KB entries | 🟡 Medium |
| **golden_set column on CrossBotReviewQueue** | Model + migration missing — track golden set on review queue items | 🟡 Medium |
| **Migration for golden_set columns** | SQLite batch_alter_table issue (circular dep) — needs manual DDL or batch=False | 🔴 High |
| **Golden set fixture validation** | JSON schema validation for golden set fixtures | 🟡 Medium |
| **Integration tests** | End-to-end test for pre-deploy gate flow | 🟡 Medium |

---

## 2. Design Changes

### 2.1 Model + Migration: golden_set columns

#### 2.1.1 Models to Update
**File: `src/models/father.py`**

Add `golden_set` column to three models:

```python
# OptimizerChangeProposal (line ~978)
class OptimizerChangeProposal(Base, IdentifiedMixin, TimestampMixin):
    ...
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)

# ProactiveKBQueue (line ~487)
class ProactiveKBQueue(Base, IdentifiedMixin, TimestampMixin):
    ...
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)

# CrossBotReviewQueue (line ~658)
class CrossBotReviewQueue(Base, IdentifiedMixin, TimestampMixin):
    ...
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)
```

#### 2.1.2 Migration
**File: `alembic/versions/XXXXXXXXXXXX_add_golden_set_to_proposals_and_queues.py`**

```python
"""add golden_set columns to proposals and queues

Revision ID: xxxxxxxxxxxx
Revises: 4e607cea3b3b  # current head
Create Date: 2026-09-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'xxxxxxxxxxxx'
down_revision: Union[str, Sequence[str], None] = '4e607cea3b3b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # f_optimizer_change_proposals (Postgres schema)
    op.add_column(
        "f_optimizer_change_proposals",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )
    # f_proactive_kb_queue (Postgres schema)
    op.add_column(
        "f_proactive_kb_queue",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )
    # f_cross_bot_review_queue (Postgres schema)
    op.add_column(
        "f_cross_bot_review_queue",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = None if is_sqlite else "father"
    op.drop_column("f_optimizer_change_proposals", "golden_set", schema=schema)
    op.drop_column("f_proactive_kb_queue", "golden_set", schema=schema)
    op.drop_column("f_cross_bot_review_queue", "golden_set", schema=schema)
```

**Napomena za SQLite:** Tabele `f_optimizer_change_proposals`, `f_proactive_kb_queue`, `f_cross_bot_review_queue` su u `father` šemi (Postgres). U SQLite okruženju (testi) tabele ne postoje — migracija se primenjuje samo na Postgres. Za SQLite testove, kolone se dodaju ručno u test setup-u (vidi `tests/unit/test_si5_v2_integration.py` fixture).

---

### 2.2 Integracija u `approve_proposal` — Već Implementirana

**File: `src/father/selfimprove/optimizer_ops.py` (linije 156-190)**

Logika već postoji:
```python
async def approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human") -> dict:
    ...
    p = await session.get(OptimizerChangeProposal, proposal_id)
    ...
    if p.golden_set and p.parent_version_id:
        # Find variant that uses this prompt_version_id
        result = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.config["prompt_version_id"].astext == str(p.parent_version_id)
            )
        )
        variant = result.scalars().first()
        if variant:
            gate_result = await evaluate_and_gate_variant(db_cfg, variant.id, p.golden_set)
            if not gate_result["passed"]:
                p.status = "rejected"
                await session.commit()
```

**Šta fali:** `p.golden_set` se ne postavlja pri kreiranju proposal-a (fali kolona u modelu + unos u API/servisu).

---

### 2.3 Golden Set Fixture Validation

**File: `tests/fixtures/golden_sets/booking_v1.json`** — već postoji (5 test cases).

**Dodati:** JSON schema validacija u `load_golden_set()`:

```python
# eval_gate.py
GOLDEN_SET_SCHEMA = {
    "type": "object",
    "required": ["name", "template", "intent", "cases"],
    "properties": {
        "name": {"type": "string"},
        "template": {"type": "string"},
        "intent": {"type": "string"},
        "cases": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["input", "expected_intent", "expected_quality"],
                "properties": {
                    "input": {"type": "string"},
                    "expected_intent": {"type": "string"},
                    "expected_quality": {"type": "string"},
                },
            },
        },
    },
}

def load_golden_set(name: str) -> dict:
    path = _GOLDEN_SETS_DIR / f"{name}.json"
    with open(path) as f:
        data = json.load(f)
    # Validate
    jsonschema.validate(data, GOLDEN_SET_SCHEMA)
    return data
```

---

### 2.4 Integration Tests

**File: `tests/unit/test_si6_si7_integration.py`** (novi fajl)

```python
"""Integration tests for SI-6/7 Golden-set Eval Gate."""

import pytest
from src.father.selfimprove.optimizer_ops import evaluate_and_gate_variant, approve_proposal
from src.father.selfimprove.eval_gate import load_golden_set
from src.models.father import OptimizerChangeProposal, ExperimentVariant, Experiment

@pytest.mark.asyncio
async def test_pre_deploy_gate_passes(sm, db_cfg):
    """Variant passes golden set eval → approved, enters bandit."""
    # Create experiment with golden_set
    exp = await create_experiment(db_cfg, {
        "name": "golden-gate-test",
        "template": "frizer",
        "variant_type": "prompt",
        "bandit_enabled": True,
        "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
        "holdout_percentage": 0,
    })
    
    # Add variants
    async with sm() as session:
        from src.models.father import ExperimentVariant
        v1 = ExperimentVariant(experiment_id=1, name="control", config={"prompt_version_id": 1}, weight=1.0, is_control=True)
        v2 = ExperimentVariant(experiment_id=1, name="variant_a", config={"prompt_version_id": 2}, weight=1.0, is_control=False)
        session.add_all([v1, v2])
        await session.commit()
    
    # Create proposal with golden_set
    proposal = OptimizerChangeProposal(
        name="test-proposal",
        template="frizer",
        variant_type="prompt",
        status="pending",
        golden_set="booking_v1",  # Uses booking_v1.json fixture
        parent_version_id=2,  # variant_a's prompt_version_id
    )
    async with sm() as session:
        session.add(proposal)
        await session.commit()
    
    # Start experiment
    await start_experiment(db_cfg, exp_id=1)
    
    # Approve proposal → should trigger golden set eval
    result = await approve_proposal(db_cfg, proposal.id, "tester")
    
    # Variant should pass (booking_v1 has cases that variant_a can handle)
    assert result["ok"] is True
    # Variant weight should remain 1.0 (not set to 0)

@pytest.mark.asyncio
async def test_pre_deploy_gate_fails(sm, db_cfg):
    """Variant fails golden set eval → rejected, weight=0."""
    # Similar setup but with golden set that variant will fail
    # e.g., golden set with cases variant cannot handle
    pass
```

---

## 3. Implementation Plan (Tasks)

| Task | Description | Files | Status |
|------|-------------|-------|--------|
| **1.1** | Add `golden_set` column to `OptimizerChangeProposal` model | `src/models/father.py` | 📋 Planirano |
| **1.2** | Add `golden_set` column to `ProactiveKBQueue` model | `src/models/father.py` | 📋 Planirano |
| **1.3** | Add `golden_set` column to `CrossBotReviewQueue` model | `src/models/father.py` | 📋 Planirano |
| **1.4** | Create migration for golden_set columns (Postgres) | `alembic/versions/XXXX_add_golden_set_columns.py` | 📋 Planirano |
| **2.1** | Update `create_experiment` / `create_proposal` to accept & persist `golden_set` | `optimizer_ops.py`, API routes | 📋 Planirano |
| **2.2** | Verify `approve_proposal` persists `p.golden_set` on proposal | `optimizer_ops.py` | 📋 Planirano |
| **3.1** | Add JSON schema validation in `load_golden_set()` | `eval_gate.py` | 📋 Planirano |
| **3.2** | Add `jsonschema` dependency to `pyproject.toml` | `pyproject.toml` | 📋 Planirano |
| **4.1** | Create integration test for pre-deploy gate (pass) | `tests/unit/test_si6_si7_integration.py` | 📋 Planirano |
| **4.2** | Create integration test for pre-deploy gate (fail → reject) | `tests/unit/test_si6_si7_integration.py` | 📋 Planirano |
| **5.1** | Run migrations on Postgres, verify columns exist | Alembic | 📋 Planirano |
| **5.2** | Run full test suite (unit + integration) | pytest | 📋 Planirano |
| **5.3** | Update backlog.md — mark SI-6/7-v1-1 complete | `docs/superpowers/backlog.md` | 📋 Planirano |

---

## 4. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| LLM-as-Judge latency | Cache judge responses per (input, output, criteria) for 1h; async parallel evaluation |
| Golden set maintenance | Version golden sets; add migration for schema changes |
| Auto-rollback false positives | Require `min_pulls=20` default; configurable `sigma_multiplier` |
| LLM judge unavailability | Fallback to heuristic scoring (exact match / fuzzy match) |
| Variant evaluation blocks deploy | Make gate async/optional for v1; synchronous gate in v2 |
| SQLite batch_alter_table circular dep | Use plain `op.add_column` (no batch) for SQLite; raw SQL for Postgres |

---

## 5. Acceptance Criteria

| Criterion | Verification |
|-----------|--------------|
| **Pre-deploy gate** | Approve proposal with failing eval → variant weight=0, proposal rejected |
| **Pre-deploy gate** | Approve proposal with passing eval → variant added to bandit |
| **Golden set fixtures** | `tests/fixtures/golden_sets/booking_v1.json` loads & validates |
| **API endpoint** | `POST /optimizer/evaluate` returns evaluation result |
| **Auto-rollback cron** | Runs hourly, logs results, respects config flags |
| **Config keys** | `eval.min_quality`, `eval.max_latency_p99_ms`, `eval.judge_model`, `auto_rollback.enabled`, `auto_rollback.min_pulls`, `auto_rollback.sigma_multiplier` in `optimizer_config` |
| **Tests** | All new tests PASS, existing tests still PASS |
| **Ruff** | Clean on all modified/new files |

---

## 6. Approval Gate

> **Design written to `docs/superpowers/specs/2026-09-14-si67-v1-1-golden-set-eval-gate.md`. Please review before implementation.**

---

## 8. Future-Proofing Extensions (MVP v1.1 — Post-MVP, Additive Only)

Ove ekstenzije **ne uticu na postojeću strukturu** (additive only), a značajno poboljšavaju robustnost i buduću održivost. Planirane za **MVP v1.1** (patch release nakon v1.0).

### 8.1 Golden Set Fallback Chain (High Impact, Low Risk)

**Problem:** Ako golden set za specifičan template/intent ne postoji, evaluacija puca.

**Rešenje:** Konfigurabilan fallback chain u `optimizer_config.py`:

```python
# optimizer_config.py - novi config ključ
DEFAULT_EVAL_CONFIG = {
    ...
    "golden_set_fallback_chain": [
        "template_{template}",      # npr. "golden_set_frizer"
        "intent_{intent}",          # npr. "golden_set_booking"
        "global_default",           # fallback
    ],
    "golden_set_require_exact_match": False,
}

# u load_golden_set():
async def load_golden_set(name: str, template: str = None, intent: str = None) -> dict:
    fallback_chain = get_fallback_chain(template, intent)  # iz config
    for candidate in fallback_chain:
        if await golden_set_exists(candidate):
            return load_golden_set(candidate)
    raise GoldenSetNotFoundError(...)
```

**Config ključevi:**
```python
DEFAULT_EVAL_CONFIG = {
    ...
    "golden_set_fallback_chain": [
        "template_{template}",
        "intent_{intent}",
        "global_default",
    ],
    "golden_set_require_exact_match": False,
}
```

---

### 8.2 Golden Set Metadata + Versioning + Audit Trail (Additive Only)

**Nove tabele (additive only — ne diramo postojeće):**

```sql
-- golden_set_metadata: verzija, opis, tagovi, autor, deprecation
CREATE TABLE golden_set_metadata (
    name VARCHAR(100) PRIMARY KEY,
    version VARCHAR(20) NOT NULL DEFAULT '1.0.0',
    description TEXT,
    tags JSONB DEFAULT '[]',
    author VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    deprecated_at TIMESTAMPTZ,
    is_active BOOLEAN DEFAULT TRUE
);

-- evaluation_history: audit trail + verzija golden set-a na evaluaciji
CREATE TABLE evaluation_history (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL,
    variant_id BIGINT NOT NULL,
    golden_set_name VARCHAR(100) NOT NULL,
    golden_set_version VARCHAR(20) NOT NULL,
    result JSONB NOT NULL,
    passed BOOLEAN NOT NULL,
    evaluated_at TIMESTAMPTZ DEFAULT NOW(),
    evaluated_by VARCHAR(50)
);
```

**Migracija:** Nova migracija nakon `golden_set` kolona (additive only — ne diramo postojeće tabele).

---

### 8.3 Golden Set Fallback Chain Config (Konfigurabilan)

**Config ključevi u `optimizer_config.py`:**
```python
DEFAULT_EVAL_CONFIG = {
    ...
    "golden_set_fallback_chain": [
        "template_{template}",      # npr. "booking_frizer"
        "intent_{intent}",          # npr. "booking_general"
        "global_default",           # fallback
    ],
    "golden_set_require_exact_match": False,
}
```

**Fallback chain logika u `load_golden_set()`:**
```python
async def load_golden_set(name: str, template: str = None, intent: str = None) -> dict:
    fallback_chain = get_fallback_chain(template, intent)  # iz config
    for candidate in fallback_chain:
        if await golden_set_exists(candidate):
            return load_golden_set(candidate)
    raise GoldenSetNotFoundError(...)
```

### 8.4 Evaluation History Persistence (Audit Trail)

**U `evaluate_and_gate_variant()` dodati persistenciju evaluacije:**

```python
async def evaluate_and_gate_variant(db_cfg, variant_id: int, golden_set_name: str) -> dict:
    ...
    # Existing evaluation logic
    result = await evaluate_variant(...)
    
    # NEW: Persist evaluation history with golden_set version
    from src.father.selfimprove.power_analysis import _get_default
    golden_set_version = _get_default(f"golden_set.{golden_set_name}.version") or "1.0.0"
    
    await persist_evaluation_history(
        db_cfg, variant_id, golden_set_name, 
        golden_set_version, result, passed
    )
    
    return result
```

**Nova funkcija u `analysis.py`:**
```python
async def persist_evaluation_history(
    db_cfg, variant_id: int, golden_set_name: str, 
    golden_set_version: str, result: dict, passed: bool
) -> None:
    """Persist evaluation history for audit trail."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(EvaluationHistory(
            experiment_id=...,  # get from variant
            variant_id=variant_id,
            golden_set_name=golden_set_name,
            golden_set_version=golden_set_version,
            result=result,
            passed=passed,
        ))
        await session.commit()
```

---

## 8.5 Implementation Plan (v1.1 — Post-MVP)

| Task | Description | Files | Priority | Effort |
|------|-------------|-------|----------|--------|
| **8.1** | Add `golden_set_fallback_chain` to `DEFAULT_EVAL_CONFIG` | `optimizer_config.py` | 🟢 Low risk | 0.5h |
| **8.2** | Add fallback chain logic to `load_golden_set()` | `eval_gate.py` | 🟢 Low risk | 1h |
| **8.3** | Create `golden_set_metadata` + `evaluation_history` tables | New migration | 🟢 Additive only | 1h |
| **8.4** | Add fallback chain logic to `load_golden_set()` | `eval_gate.py` | 🟢 Low risk | 1h |
| **8.5** | Add evaluation history persistence in `evaluate_and_gate_variant()` | `optimizer_ops.py` + `analysis.py` | 🟢 Low risk | 1h |
| **8.6** | Add JSON schema validation in `load_golden_set()` | `eval_gate.py` + `jsonschema` dep | 🟡 Medium | 1h |
| **8.7** | Add migration for `golden_set_metadata` + `evaluation_history` | New alembic migration | 🟢 Additive only | 0.5h |
| **8.8** | Update backlog with v1.1 tasks | `backlog.md` | 🟢 Low risk | 0.25h |

**Total estimated effort:** ~7.5h (može u jednom sprintu)

---

## 8.6 Backlog Mapping (v1.1 Tasks)

| F-broj | Stavka | Prioritet | Status |
|--------|--------|-----------|--------|
| SI-6/7-v1-1.1 | Golden Set Fallback Chain config + logic | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1-1.2 | Golden Set Metadata + Versioning tables | 🟢 Additive only | 📋 Planirano |
| SI-6/7-v1-1.3 | Evaluation History persistence (audit trail) | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1-1.4 | Golden Set fallback chain config + logic | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1-1.5 | JSON schema validation for golden sets | 🟡 Medium | 📋 Planirano |
| SI-6/7-v1-1.5 | Migration for metadata + evaluation_history tables | 🟢 Additive only | 📋 Planirano |

---

> **Napomena:** Sva ova unapređenja su **additive only** — ne diramo postojeće API-je, ne menjamo postojeće tabele, ne menjamo postojeće kontrakte. Može se uraditi u jednom sprintu kao **SI-6/7-v1.1.1** (patch release).
