# SI-6/7-v1-1 & v1-2: Golden-set Eval Gate + Auto-rollback Cron — Design Specification

**Status**: Draft → For Review
**Date**: 2026-09-12
**Related**: Backlog items SI-6/7-v1-1 (§8 Golden-set eval + LLM-as-Judge), SI-6/7-v1-2 (§9 Auto-rollback cron)
**Prerequisites**: SI-5 v2 (bandit engine), SI-6/7 v1 core (optimizer ops, bandit state, prompt versioning)

---

## 1. Overview & Goals

### Current State (Implemented)
| Component | File | Status |
|-----------|------|--------|
| Golden-set evaluation | `src/father/selfimprove/eval_gate.py` | ✅ Implemented |
| LLM-as-Judge | `eval_gate.py::_judge_response()` | ✅ Implemented |
| Auto-rollback logic | `src/father/selfimprove/optimizer_ops.py` | ✅ Implemented (`auto_rollback_check`, `auto_rollback`) |
| Auto-rollback cron entry | `src/father/selfimprove/rollback_cron.py` | ✅ Implemented |

### Gaps (To Address)
| Gap | Description | Priority |
|-----|-------------|----------|
| **Pre-deploy gate** | `evaluate_variant` not integrated as gate before variants enter bandit | 🔴 High |
| **Golden set fixtures** | Need sample golden set JSON fixtures in `tests/fixtures/golden_sets/` | 🟡 Medium |
| **API endpoint** | `/optimizer/evaluate` endpoint for manual/pre-deploy evaluation | 🟡 Medium |
| **Auto-rollback cron registration** | `rollback_cron.py` not registered in scheduler | 🟡 Medium |
| **Configuration** | Add `eval.*` and `auto_rollback.*` keys to `optimizer_config` table | 🟡 Medium |
| **Tests** | Integration tests for pre-deploy gate + auto-rollback flow | 🟡 Medium |

---

## 2. Design Changes

### 2.1 Pre-Deploy Evaluation Gate (SI-6/7-v1-1, §8)

#### 2.1.1 Integration Point
The evaluation gate should run **before** a new variant is added to the bandit (i.e., when a change proposal is approved and a new variant is created). Flow:

```
Approve Proposal → Create PromptVersion + Variant → Evaluate against Golden Set → If PASS → Add to Bandit → If FAIL → Reject/Keep Pending
```

#### 2.1.2 New Integration Points

**File: `src/father/selfimprove/optimizer_ops.py`**
- Add `evaluate_and_gate_variant(db_cfg, variant_id, golden_set_name)` function
- Call from `approve_proposal` after creating the variant
- If evaluation FAILS → set variant weight=0, mark proposal as `rejected` (or keep `pending` with reason)

**File: `src/father/routes/optimizer.py`**
- Add `POST /optimizer/evaluate` endpoint for manual/pre-deploy evaluation
- Accept: `variant_id`, `golden_set_name`, optional `variant_config`

#### 2.1.3 Golden Set Fixtures
**Location**: `tests/fixtures/golden_sets/`
```json
// tests/fixtures/golden_sets/booking_v1.json
{
  "name": "booking_v1",
  "template": "frizer",
  "intent": "booking",
  "cases": [
    {
      "input": "Hoću termin za bojenje za sutra 10h",
      "expected_intent": "booking",
      "expected_quality": "precise"
    },
    {
      "input": "Koliko košta šišanje?",
      "expected_intent": "pricing",
      "expected_quality": "price_included"
    }
  ]
}
```

---

### 2.2 Auto-rollback Cron Registration (SI-6/7-v1-2, §9)

#### 2.2.1 Scheduler Integration
**File: `src/father/selfimprove/experiment_scheduler.py`**
- Import `auto_rollback_check` from `optimizer_ops`
- Add `run_auto_rollback_cron(app)` function
- Register in `setup_schedulers(app)` with hourly interval

#### 2.2.2 Configuration Keys
Add to `optimizer_config` table:
```json
{
  "auto_rollback.enabled": true,
  "auto_rollback.min_pulls": 20,
  "auto_rollback.sigma_multiplier": 2.0,
  "auto_rollback.check_interval_hours": 1
}
```

---

### 2.3 API Endpoint for Evaluation

**File: `src/father/routes/optimizer.py`**
```python
async def optimizer_evaluate_handler(request: web.Request) -> web.Response:
    """Manual/pre-deploy evaluation of a variant against golden set."""
    try:
        data = await request.json()
        variant_id = data.get("variant_id")
        golden_set_name = data.get("golden_set_name")
        if not variant_id or not golden_set_name:
            return web.json_response({"error": "variant_id and golden_set_name required"}, status=400)
        
        result = await evaluate_variant(
            variant_id=variant_id,
            golden_set_name=golden_set_name,
            variant_config=data.get("variant_config"),
            db_cfg=request.app.get("db_cfg"),
        )
        return web.json_response({"status": "ok", "result": result})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

---

## 3. Implementation Plan

### Task 1: Pre-Deploy Evaluation Gate
**Files:**
- Modify: `src/father/selfimprove/optimizer_ops.py` (add `evaluate_and_gate_variant`)
- Modify: `src/father/selfimprove/optimizer_ops.py` (call in `approve_proposal`)
- Create: `tests/fixtures/golden_sets/booking_v1.json`
- Test: `tests/unit/test_eval_gate_integration.py`

**Steps (TDD):**
1. Write failing test: evaluate new variant against golden set → reject if fails
2. Implement `evaluate_and_gate_variant` in `optimizer_ops.py`
3. Call from `approve_proposal` after variant creation
4. Add `golden_set` field to `OptimizerChangeProposal` model (optional, for tracking)
5. Test: approve proposal with failing eval → variant weight=0, proposal rejected
6. Test: approve proposal with passing eval → variant added to bandit

### Task 2: Golden Set Fixtures + API Endpoint
**Files:**
- Create: `tests/fixtures/golden_sets/booking_v1.json`
- Modify: `src/father/routes/optimizer.py` (add `/optimizer/evaluate` endpoint)
- Test: `tests/unit/test_optimizer_evaluate_api.py`

**Steps:**
1. Create `booking_v1.json` golden set fixture
2. Add `POST /optimizer/evaluate` endpoint in `optimizer.py`
3. Test: POST with valid variant + golden set → returns evaluation result
3. Test: POST with invalid golden set → 404

### Task 3: Auto-rollback Cron Registration
**Files:**
- Modify: `src/father/selfimprove/experiment_scheduler.py` (add `run_auto_rollback_cron`)
- Modify: `src/father/selfimprove/experiment_scheduler.py` (register in `setup_schedulers`)
- Test: `tests/unit/test_rollback_cron.py`

**Steps:**
1. Add `run_auto_rollback_cron(app)` function in `experiment_scheduler.py`
2. Call `auto_rollback_check` from `optimizer_ops`
3. Register in `setup_schedulers(app)` with hourly interval
4. Add `auto_rollback.*` config keys to `optimizer_config` table (migration if needed)
4. Test: cron runs hourly, logs results

### Task 4: Configuration + Tests
**Files:**
- Modify: `src/father/selfimprove/optimizer_config.py` (add `eval.*` and `auto_rollback.*` defaults)
- Test: `tests/unit/test_eval_gate.py` (extend), `tests/unit/test_auto_rollback.py` (extend)

---

## 4. Acceptance Criteria

| Criterion | Verification |
|-----------|--------------|
| **Pre-deploy gate** | Approve proposal with failing eval → variant weight=0, proposal rejected |
| **Pre-deploy gate** | Approve proposal with passing eval → variant added to bandit |
| **Golden set fixtures** | `tests/fixtures/golden_sets/booking_v1.json` exists and loads |
| **API endpoint** | `POST /optimizer/evaluate` returns evaluation result |
| **Auto-rollback cron** | Runs hourly, logs results, respects config flags |
| **Config keys** | `eval.min_quality`, `eval.max_latency_p99_ms`, `eval.judge_model`, `auto_rollback.enabled`, `auto_rollback.min_pulls`, `auto_rollback.sigma_multiplier` in `optimizer_config` |
| **Tests** | All new tests PASS, existing tests still PASS |
| **Ruff** | Clean on all modified/new files |

---

## 5. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| LLM-as-Judge latency | Cache judge responses per (input, output, criteria) for 1h; async parallel evaluation |
| Golden set maintenance | Version golden sets; add migration for schema changes |
| Auto-rollback false positives | Require `min_pulls=20` default; configurable `sigma_multiplier` |
| LLM judge unavailability | Fallback to heuristic scoring (exact match / fuzzy match) |
| Variant evaluation blocks deploy | Make gate async/optional for v1; synchronous gate in v2 |

---

## 6. Approval Gate

> **Design written to `docs/superpowers/specs/2026-09-12-si67-v1-1-2-eval-gate-auto-rollback.md`. Please review before implementation.**

---

## 7. Future Enhancements (Post-MVP)

Ove stavke **nije blokiraju MVP** (v1), ali bi značajno unapredile robustnost, operativnost i skalabilnost. Upisane su u backlog kao F-stavke za buduće sprintove.

### 7.1 Observability & Metrics

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **Eval gate metrics** | Prometheus metrike: `eval_gate_duration_seconds`, `eval_gate_pass_total`, `eval_gate_fail_total`, `llm_judge_latency_seconds` | Visok |
| **Auto-rollback metrics** | `auto_rollback_triggered_total`, `auto_rollback_variant_id`, `rollback_reason` | Visok |
| **LLM judge cost tracking** | Praćenje troškova (tokens × cena) po evaluaciji — budget alerting | Visok |

### 7.2 Resilience & Graceful Degradation

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **LLM judge fallback** | Ako LLM judge padne/timeout → fallback na heuristic scoring (exact match / fuzzy match / keyword match) | Visok |
| **Circuit breaker** | Ako LLM judge greške > N puta → prekini evaluacije, alert, fallback na heuristic | Visok |
| **Timeout & retry policy** | Eksplicitan timeout (30s) + exponential backoff retry za LLM judge pozive | Visok |
| **Partial/batch evaluation** | Evaluacija golden set-a po batch-evima (npr. po 10) sa timeout-om po batch-u | Srednji |

### 7.3 Audit Trail & Governance

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **Evaluation history table** | Tabela `evaluation_history` (variant_id, golden_set_name, result, score, latency_ms, judge_model, timestamp, evaluator) | Visok |
| **Human override audit log** | Ko je ručno odobrio variant koji je pao evaluaciju (audit trail) | Visok |
| **Rollback history endpoint** | `GET /optimizer/rollback/history` — ko, kada, zašto, prethodni reward (SI-6/7-v1-3) | Srednji |

### 7.4 Golden Set Lifecycle Management

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **Golden set versioning** | `golden_set_version` kolonu + migracija šeme (v1 → v2) bez prekida evaluacija | Srednji |
| **Schema validation** | JSON schema validacija pri load-u golden set-a (fail fast ako nevalidan) | Srednji |
| **Golden set diff tool** | CLI/API za poređenje dve verzije (diff cases, added/removed) | Nizak |

### 7.5 Cost Control & Rate Limiting

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **LLM judge rate limiting** | Token bucket / leaky bucket za LLM judge pozive (po minut / dan) | Visok |
| **Cost budget alerting** | Monthly budget za LLM judge (npr. $50/mesec) → alert pri 80% | Visok |
| **Token usage tracking** | Praćenje input/output tokens po evaluaciji (cost analytics) | Srednji |

### 7.6 Advanced Evaluation Features

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **Batch evaluation** | `evaluate_variants_batch([variant_ids], golden_set)` — paralela za CI/CD | Srednji |
| **Canary evaluation** | Evaluacija na % saobraćaja pre punog gate-a (canary eval) | Nizak |
| **Human-in-the-loop override** | Emergency "force approve" sa audit logom (za hitne hotfix-e) | Srednji |
| **Multi-language golden sets** | Isti golden set za više jezika (template-level localization) | Nizak |

### 7.7 Integration with Bandit/Metrics

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| **Eval gate → bandit weight mapping** | Eval score → mapiranje na initial bandit weight (score 0.9 → weight 0.8) | Srednji |
| **Auto-rollback → bandit sync** | Prilikom rollback-a: reset bandit state za tu varijantu, ne samo pause | Srednji |

---

### 7.8 Priority Matrix (Summary)

| Prioritet | Stavke (broj) |
|-----------|---------------|
| **Visok** | Eval gate metrics, Auto-rollback metrics, LLM judge cost tracking, LLM judge fallback, Circuit breaker, Timeout/retry, Evaluation history table, Human override audit, LLM judge rate limiting, Cost budget alerting |
| **Srednji** | Partial/batch evaluation, Rollback history endpoint, Golden set versioning, Schema validation, Token usage tracking, Batch evaluation, Human override override, Eval→bandit mapping, Auto-rollback→bandit sync |
| **Nizak** | Golden set diff tool, Canary evaluation, Multi-language golden sets |

---

### 7.9 Backlog Mapping (F-stavke)

Ove stavke su mapirane na backlog stavke za buduće sprintove:

| F-broj | Stavka | Prioritet | Status |
|--------|--------|-----------|--------|
| SI-6/7-v1-6 | Eval gate metrics (Prometheus) | Visok | 📋 Planirano |
| SI-6/7-v1-7 | Auto-rollback metrics | Visok | 📋 Planirano |
| SI-6/7-v1-8 | LLM judge cost tracking + budget alerting | Visok | 📋 Planirano |
| SI-6/7-v1-9 | LLM judge fallback (heuristic) | Visok | 📋 Planirano |
| SI-6/7-v1-10 | Circuit breaker za LLM judge | Visok | 📋 Planirano |
| SI-6/7-v1-11 | Timeout & retry policy (30s + exp backoff) | Visok | 📋 Planirano |
| SI-6/7-v1-12 | Evaluation history table + audit log | Visok | 📋 Planirano |
| SI-6/7-v1-13 | Human override audit log | Visok | 📋 Planirano |
| SI-6/7-v1-14 | LLM judge rate limiting (token bucket) | Visok | 📋 Planirano |
| SI-6/7-v1-15 | Cost budget alerting | Visok | 📋 Planirano |
| SI-6/7-v1-16 | Rollback history endpoint | Srednji | 📋 Planirano |
| SI-6/7-v1-17 | Golden set versioning + migracija | Srednji | 📋 Planirano |
| SI-6/7-v1-18 | JSON schema validacija golden set-a | Srednji | 📋 Planirano |
| SI-6/7-v1-19 | Batch evaluation API | Srednji | 📋 Planirano |
| SI-6/7-v1-20 | Human override (force approve) | Srednji | 📋 Planirano |
| SI-6/7-v1-21 | Eval score → bandit weight mapping | Srednji | 📋 Planirano |
| SI-6/7-v1-22 | Auto-rollback → bandit state sync | Srednji | 📋 Planirano |
| SI-6/7-v1-23 | Golden set diff tool (CLI/API) | Nizak | 📋 Planirano |
| SI-6/7-v1-24 | Canary evaluation | Nizak | 📋 Planirano |
| SI-6/7-v1-25 | Multi-language golden sets | Nizak | 📋 Planirano |
| SI-6/7-v1-26 | Golden set diff tool (CLI/API) | Nizak | 📋 Planirano |
| SI-6/7-v1-27 | Token usage tracking (cost analytics) | Nizak | 📋 Planirano |

---

> **Napomena:** Ove stavke **ne blokiraju MVP (v1)**. MVP ostaje: pre-deploy gate, golden set fixture, API endpoint, auto-rollback cron, config defaults, testovi. Ove增强 Post-MVP.
