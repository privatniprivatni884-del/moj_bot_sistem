# Batch Evaluation API — Design Spec (v1-19)

**Date:** 2026-09-25
**Scope:** SI-6/7-v1-19 (Batch evaluation API)
**Status:** Draft → For Review

---

## 1. Overview

Add a batch evaluation endpoint that evaluates multiple variant/golden-set pairs in a single request. Uses hybrid execution: parallel across different golden sets, sequential within each golden set. Returns partial results on errors with detailed error information.

---

## 2. Mapiranje odluka na načelni dizajn (obavezno)

| # | Odluka u ovom spec-u | (a) Načelni dizajn (pasus) | (b) Postojeći kod/uzorak | (c) Obrazloženje |
|---|---|---|---|---|
| 1 | Batch evaluation API uopšte | `2026-09-12-...eval-gate-auto-rollback.md` §7.6 "Batch evaluation — `evaluate_variants_batch([variant_ids], golden_set)` — paralela za CI/CD"; Backlog mapping §7.9 `SI-6/7-v1-19 Batch evaluation API` | `eval_gate.py::evaluate_variant()` (postoji single eval) | Direktna implementacija backlog stavke v1-19; extend postojeće eval funkcije |
| 2 | Hibridno izvršavanje (paralelno po golden set-u, sequential unutar) | `2026-09-12` §5 Risks: "LLM judge unavailability / rate limiting" §7.5 "LLM judge rate limiting" | `eval_gate.py::evaluate_variant()` poziva LLM judge po case-u | Smanjuje LLM rate-limit rizik (načelni §7.5); konsistentan scoring unutar istog golden set-a |
| 3 | Reuse `evaluate_variant` po paru (ne nova evaluaciona petlja) | `2026-09-12` §2.1.2 API endpoint `/optimizer/evaluate`; `2026-09-14` §1 `evaluate_variant` kao jedina eval petlja | `optimizer_evaluate_handler` (single eval endpoint, implementiran) | Konsistencija: identičan prag (`eval.min_quality`, `eval.max_latency_p99_ms`), identičan judge model |
| 4 | Request: per-item `variant_config`, `template`, `intent`, `golden_set_version_id` | `2026-09-14` §8.1 fallback chain (template/intent param) | `evaluate_variant()` već prima `template`, `intent`, `golden_set_version_id`, `variant_config` | Potpuno poravnanje sa postojećim single-eval kontraktom — batch je samo kolekcija single poziva |
| 5 | Partial results: `results[]` + `errors[]` odvojeno | `2026-09-12` §7.2 Resilience / Graceful degradation | `evaluate_variant` single endpoint vraća grešku per-item | Batch ne sme da pada zbog jednog item-a (načelni: graceful degradation) |
| 6 | `max_concurrent_golden_sets` (default 3) kao semafor | `2026-09-12` §7.5 "LLM judge rate limiting (token bucket)" | — (rate limiting nije implementiran; semafor je prvi korak) | Prethodnica ka punom rate limitingu; konfigurabilan paralelizam |
| 7 | Aggregate: total/passed/failed/errors + mean_quality + p99_latency + by_golden_set | `2026-09-14` §8.4 Evaluation History (audit/agregacija) | `evaluate_variant` vraća per-item `quality_score`, `latency_p99_ms`, `passed` | Aggregate izveden iz istih polja; by_golden_set omogućava brzu identifikaciju problematičnih setova |
| 8 | Nove tabele / migracije: NE | `2026-09-14` §8.2 evaluation_history tabela (posebna backlog stavka v1-12) | — | V1-19 je read-only eval; persistencija je v1-12 (već delom urađeno u completions); **nema AMANDMAN-a** |
| 9 | Rezultat se NE upisuje u `OptimizerChangeProposal` / bandit | `2026-09-12` §2.1.1: gate menja status tek u `approve_proposal` | `optimizer_ops.py::evaluate_and_gate_variant()` (jedini koji menja weight/status) | Batch je dijagnostički alat; izmene stanja ostaju u postojećem gate-u (ne menja se načelni tok) |

**AMANDMAN / izmena načelnog dizajna:** NEMA. Sve odluke su ekstenzija ili poravnanje sa načelnim dizajnom (§7.6 batch evaluation je eksplicitno planiran).

---

## 2b. Nalazi design-gap-review (2026-09-25) — usvojeno

| # | Nalaz | Izmena u spec-u |
|---|-------|-----------------|
| A1 | Postojeći `evaluate_variant` return koristi `golden_set` (NE `golden_set_name`) + dodatne ključeve `min_quality_threshold`, `max_latency_threshold_ms` (eval_gate.py:269-279) | Response `results[].item` preslikava stvarni return shape: `golden_set`, `golden_set_version_id`, `quality_score`, `latency_p99_ms`, `passed`, `details` (+ prihvata se i `min_quality_threshold`, `max_latency_threshold_ms` u passthrough). Batch wrapper NE dodaje `golden_set_name` — klijent koristi `golden_set` iz `evaluate_variant` return-a. |
| A2 | `GoldenSetNotFoundError` klasa ne postoji — kod baca `FileNotFoundError` (eval_gate.py:65,120,143) | `error_type: "NOT_FOUND"` mapira se iz `FileNotFoundError`; `ValueError` → `error_type: "SCHEMA_INVALID"`; sve ostalo → `error_type: "EVAL_ERROR"` |
| A3 | Postojeće regresije iz v1-17 (test_eval_gate.py: 4 failed `_engine_key` zbog `resolve_golden_set_version_id(db_cfg=None)`; test_si6_si7_integration.py: 2 errors `NoReferencedTableError`) | **Obuhvat ovog rada:** pre/uz v1-19 implementaciju popraviti ove regresije (mock `resolve_golden_set_version_id` u test fixtures; `f_golden_set_metadata` u test DB schema) — korisnička odluka 2026-09-25 |

---

## 3. Architecture

### 3.1 Request/Response

**Endpoint:** `POST /optimizer/evaluate/batch`

**Request:**
```json
{
  "items": [
    {
      "variant_id": 1,
      "golden_set_name": "booking_v1",
      "golden_set_version_id": 1,
      "variant_config": {"prompt_version_id": 1, "model": "openai/gpt-oss-120b"},
      "template": "frizer",
      "intent": "booking"
    },
    {
      "variant_id": 2,
      "golden_set_name": "support_v2"
    }
  ],
  "max_concurrent_golden_sets": 3
}
```

**Response (200):**
```json
{
  "results": [
    {
      "variant_id": 1,
      "golden_set": "booking_v1",
      "golden_set_version_id": 1,
      "quality_score": 0.85,
      "latency_p99_ms": 1200,
      "passed": true,
      "min_quality_threshold": 0.7,
      "max_latency_threshold_ms": 5000,
      "details": []
    }
  ],
  "errors": [
    {"variant_id": 5, "golden_set": "missing_v1", "error": "Golden set not found: missing_v1", "error_type": "NOT_FOUND"}
  ],
  "aggregate": {
    "total": 2,
    "passed": 1,
    "failed": 0,
    "errors": 1,
    "mean_quality": 0.85,
    "p99_latency_ms": 1200,
    "by_golden_set": {
      "booking_v1": {"total": 1, "passed": 1, "failed": 0, "errors": 0, "mean_quality": 0.85}
    }
  },
  "execution_meta": {
    "total_duration_ms": 4500,
    "golden_sets_executed_parallel": 2,
    "items_per_golden_set_sequential": true
  }
}
```

**Napomena (nalaz A1):** `results[].item` preslikava stvarni return `evaluate_variant()` — ključ je `golden_set`, ne `golden_set_name`. `errors[].field` takođe koristi `golden_set`.

**Validacija request-a (400):** `items` obavezno, ne-prazna lista; svaki item mora imati `variant_id` (int) i `golden_set_name` (str); `max_concurrent_golden_sets` u opsegu 1–10 (default 3).

**Rate limit / preopterećenje:** Ako `len(items) > 50` → 400 sa error-om (zaštita od slučajnog masovnog pozivanja; batch je namenjen CI/CD i ručnom pokretanju).

### 3.2 Execution Strategy (Hibridno — odobreno)

1. **Grupisanje** item-a po `golden_set_name`
2. **Paralelno** izvršavanje preko golden set-ova (`asyncio.gather` + `asyncio.Semaphore(max_concurrent_golden_sets)`)
3. **Sequential** izvršavanje unutar svakog golden set-a (isti judge, isti case-ovi → konzistentan scoring)
4. **Skupljanje** rezultata + grešaka, računanje aggregate

### 3.3 Error Handling (Partial results — odobreno)

Svaki item u `try/except`:
- `FileNotFoundError` → `error_type: "NOT_FOUND"` (nema klase `GoldenSetNotFoundError`; kod baca `FileNotFoundError`)
- `ValueError` (schema validacija, loš variant_id) → `error_type: "INVALID_ITEM"` / `"SCHEMA_INVALID"`
- timeout/LLM greška → `error_type: "EVAL_ERROR"`

Greška jednog item-a ne prekida ostale. Aggregate se računa **samo iz uspešnih** rezultata (greške se broje posebno).

---

## 4. Components

### 4.1 Nova funkcija: `evaluate_variant_batch` (`src/father/selfimprove/eval_gate.py`)

```python
async def evaluate_variant_batch(
    items: list[dict],
    max_concurrent_golden_sets: int = 3,
    db_cfg: Any = None,
) -> dict:
    """Evaluira listu (variant, golden_set) parova hibridnim izvršavanjem."""
```

- Grupiše po `golden_set_name`
- Po grupi: semaphore-bounded gather preko grupa, sequential unutar grupe
- Poziva postojeći `evaluate_variant()` za svaki item
- Skuplja `results`, `errors`, računa `aggregate` + `execution_meta`

### 4.2 Route handler (`src/father/routes/optimizer.py`)

`optimizer_evaluate_batch_handler(request)` — validacija, poziv `evaluate_variant_batch`, JSON response (uzorak: `optimizer_evaluate_handler`).

### 4.3 Registracija rute (`src/father/routes/__init__.py`)

`app.router.add_post("/optimizer/evaluate/batch", optimizer.optimizer_evaluate_batch_handler)`

---

## 5. Testing

| Tip | Test |
|-----|------|
| Unit | `test_eval_batch.py`: grupisanje po golden set-u; semaphore ograničenje; partial error (missing golden set) ne prekida ostale; aggregate tačnost |
| Route | validan request 200; prazan `items` 400; `len(items)>50` 400; missing `variant_id` 400 |
| Regression | postojeći single-eval testovi (`test_eval_gate.py`, `test_optimizer_routes.py`) i dalje prolaze |
| **Regresije v1-17 (nalaz A3)** | **Popraviti pre batch rada:** (1) `test_eval_gate.py` 4 failed — mock `resolve_golden_set_version_id` u fixtures (uzorak: `TestEvaluateVariantVersioning.mock_resolve_version_id`); (2) `test_si6_si7_integration.py` 2 errors — obezbediti `f_golden_set_metadata` u test DB schema |
| Ruff | čist na svim novim/modifikovanim fajlovima |

---

## 6. Acceptance Criteria

1. Batch endpoint evaluira N item-a hibridnim izvršavanjem (paralelno po setu, sequential unutar)
2. Partial greške vraćene bez prekida ostatka batch-a
3. Aggregate računat samo iz uspešnih rezultata (+ by_golden_set)
4. `max_concurrent_golden_sets` poštovan (1–10, default 3)
5. Ograničenje `len(items) ≤ 50`
6. Nema novih migracija/tabela; nema menjanja postojećeg gate toka
7. Ruff čist; svi testovi prolaze

---

## 7. Approval Gate

> Spec napisan. Čeka design-gap-review + korisnički pregled pre writing-plans faze.
