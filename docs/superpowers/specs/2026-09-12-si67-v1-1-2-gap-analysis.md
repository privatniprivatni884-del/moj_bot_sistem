# Design Gap Analysis — SI-6/7-v1-1 & v1-2

**Date**: 2026-09-12
**Status**: Saved for reference

---

## ✅ Already Implemented
- `eval_gate.py` — `evaluate_variant`, `_judge_response`, `load_golden_set`
- `optimizer_ops.py` — `auto_rollback_check`, `auto_rollback`
- `rollback_cron.py` — cron entry point
- `tests/fixtures/golden_sets/booking_v1.json` — 5 cases, exists ✅
- `optimizer_config.py` — exists, needs new keys

---

## 🔴 CRITICAL GAPS (Priority Order)

### 1. Pre-deploy gate integration in `approve_proposal`
**File**: `src/father/selfimprove/optimizer_ops.py:109`
**Action**: Call `evaluate_and_gate_variant()` after proposal approval, before variant enters bandit
**Function to create**: `evaluate_and_gate_variant(db_cfg, variant_id, golden_set_name)`

### 2. Golden set field on OptimizerChangeProposal
**File**: `src/models/father.py` + migration
**Action**: Add `golden_set` column to `OptimizerChangeProposal` model + migration

### 3. Auto-rollback cron registration
**File**: `src/father/selfimprove/experiment_scheduler.py`
**Action**: Add `run_auto_rollback_cron(app)` + register hourly

### 4. Config defaults
**File**: `src/father/selfimprove/optimizer_config.py`
**Add keys**:
- `eval.min_quality` (default 0.7)
- `eval.max_latency_p99_ms` (default 5000)
- `eval.judge_model` (default "openai/gpt-oss-120b")
- `auto_rollback.enabled` (default true)
- `auto_rollback.min_pulls` (default 20)
- `auto_rollback.sigma_multiplier` (default 2.0)
- `auto_rollback.check_interval_hours` (default 1)

### 5. API endpoint
**File**: `src/father/routes/optimizer.py`
**Add**: `POST /optimizer/evaluate` → calls `evaluate_variant`

### 6. Scheduler integration
**File**: `experiment_scheduler.py`
**Add**: `run_auto_rollback_cron(app)` + register hourly

### 7. Golden set field on proposal model
**File**: `models/father.py` + migration
**Add**: `golden_set` column to `OptimizerChangeProposal`

---

## 📋 Implementation Order (Priority)

1. **Config defaults** (`optimizer_config.py`) — foundation for others
2. **Model + migration** (`golden_set` field on proposal)
3. **Pre-deploy gate** (`evaluate_and_gate_variant` + call in `approve_proposal`)
4. **API endpoint** (`/optimizer/evaluate`)
4. **Auto-rollback cron registration** (scheduler)
5. **Tests & fixtures**

---

## 📝 Notes
- Golden set fixture `booking_v1.json` already exists ✅
- `eval_gate.py`, `optimizer_ops.py`, `rollback_cron.py` already exist ✅
- Need migration for `golden_set` field on `OptimizerChangeProposal`
- Scheduler already has cron pattern — just add hourly registration
