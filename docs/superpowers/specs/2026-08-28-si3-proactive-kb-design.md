# SI-3: Proactive KB Enrichment Design Specification

**Status**: Draft → For Review
**Created**: 2026-08-28
**Related**: Backlog item SI-3 (Self-Improving Bot System)
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve) — done

---

## 1. Overview & Goals

### Problem
Clients repeatedly ask the same questions (price, location, schedule). The system detects gaps and creates proposals (SI-1/SI-2), but **proactive knowledge base enrichment** is missing: frequent questions should automatically become KB entries without human intervention.

### Goal
Implement **proactive KB enrichment** — automatically detect frequently asked questions, generate answers from business context or LLM, and insert into `KnowledgeBase` with `proactive_source=True`.

### Success Criteria
| Metric | Target |
|--------|---------|
| Detection accuracy | Same question (normalized) asked ≥ N times → KB entry created |
| Answer quality | Context answers used when available; LLM fallback; empty placeholder last |
| Safety | Feature flag default `false`; per-bot disable; no duplicate KB entries |
| Observability | Structured logs for processed/created/skipped/failed |

---

## 2. Scope

### In scope
- Question normalization (diacritics, punctuation, case, language)
- Event-driven counter + cron job hybrid
- `ProactiveKBQueue` table for async processing
- Answer generation pipeline: Context → LLM → Empty placeholder
- Deduplication against existing `KnowledgeBase`
- Per-language counting (sr/en/...)
- Config via env vars + future per-bot override
- Feature flag + rollback

### Out of scope (YAGNI)
- Cross-bot learning (SI-4)
- A/B testing of answer strategies (SI-5)
- Owner notification push (configurable later)

---

## 3. Architecture

### 3.1 Flow

```
Client question
      │
      ▼
fallback.py:_run_detection
      │
      ├─▶ increment_question_counter(bot_id, normalized_question, intent, language)
      │       │
      │       ▼
      │  count >= threshold?
      │       │
      │       ├─ No → continue
      │       │
      │       └─ Yes → enqueue_proactive_kb(bot_id, question, intent, language, count)
      │
      ▼
Cron job (daily 03:00) ──▶ process_proactive_kb_queue()
                                 │
                                 ▼
                    generate_answer(question, intent, business_context)
                                 │
                    ┌────────────┴────────────┐
                    │ Strategy: context,llm,empty │
                    ▼                           ▼
            ContextAnswerGenerator         LLMAnswerGenerator
                    │                           │
                    ▼                           ▼
              EmptyPlaceholderGenerator (fallback)
                                 │
                                 ▼
              upsert_knowledge_base(bot_id, question, answer, proactive_source=True)
                                 │
                                 ▼
                    Mark queue item: done / failed
```

### 3.2 Component Responsibilities

#### `src/father/selfimprove/proactive_kb.py` (core orchestrator)
- `increment_question_counter(bot_id, question, intent, language) -> int` — atomic DB increment, returns new count
- `enqueue_proactive_kb(bot_id, question, intent, language, count) -> None` — upsert into `ProactiveKBQueue`
- `process_proactive_kb_queue(limit=100) -> dict` — cron entrypoint, returns stats
- `generate_answer(question, intent, business_context) -> str | None` — strategy pipeline

#### `src/father/selfimprove/answer_generators.py` (strategy pattern)
- `ContextAnswerGenerator` — extracts from business context (services, locations, schedule)
- `LLMAnswerGenerator` — LLM fallback with structured prompt
- `EmptyPlaceholderGenerator` — returns `None` (placeholder, `answered=False`)
- Registry: `get_generator(strategy_name)` parses `PROACTIVE_KB_STRATEGY` env

#### `src/father/selfimprove/normalize.py` (pure)
- `normalize_question(text: str) -> str` — lower, remove diacritics, strip punctuation, collapse whitespace
- `normalize_for_counter(question: str, intent: str, language: str) -> str` — composite key

#### `src/father/routes/cron_proactive_kb.py` (cron endpoint)
- `cron_proactive_kb()` — called by scheduler daily 03:00

---

## 4. Data & Schema

### 4.1 New Table: `ProactiveKBQueue` (father schema)

```sql
CREATE TABLE f_proactive_kb_queue (
    id BIGSERIAL PRIMARY KEY,
    bot_id VARCHAR(255) NOT NULL,
    question_text TEXT NOT NULL,
    normalized_question TEXT NOT NULL,
    intent VARCHAR(50) NOT NULL,
    language VARCHAR(10) NOT NULL DEFAULT 'sr',
    occurrence_count INT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- pending/processing/done/failed
    retry_count INT NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ,
    UNIQUE (bot_id, normalized_question, intent, language)
);
```

### 4.2 KnowledgeBase Extension

Add column to existing `knowledge_base` (child schema):
```sql
ALTER TABLE knowledge_base ADD COLUMN proactive_source BOOLEAN NOT NULL DEFAULT FALSE;
```

### 4.3 Config (env vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `PROACTIVE_KB_ENABLED` | `false` | Master switch |
| `PROACTIVE_KB_THRESHOLD` | `3` | Min occurrences to trigger |
| `PROACTIVE_KB_ELIGIBLE_INTENTS` | `price,location,schedule` | CSV of intents |
| `PROACTIVE_KB_STRATEGY` | `context,llm,empty` | Fallback order |
| `PROACTIVE_KB_QUEUE_TTL_DAYS` | `30` | Cleanup done items older than N days |
| `PROACTIVE_KB_MAX_RETRIES` | `3` | Max retries for failed items |
| `PROACTIVE_KB_BATCH_LIMIT` | `100` | Max items per cron run |

---

## 5. Detailed Behaviors

### 5.1 Question Normalization
```python
def normalize_question(text: str) -> str:
    # 1. Lowercase
    # 2. Remove diacritics (š→s, č→c, ž→z, đ→d, ć→c)
    # 3. Remove punctuation (?.,!;:)
    # 4. Collapse whitespace
    # 5. Strip
```

Counter key: `f"{bot_id}:{language}:{intent}:{normalized_question}"`

### 5.2 Event-Driven Counter (atomic)
```sql
INSERT INTO question_counters (bot_id, language, intent, normalized_question, count)
VALUES (?, ?, ?, ?, 1)
ON CONFLICT (bot_id, language, intent, normalized_question) 
DO UPDATE SET count = question_counters.count + 1
RETURNING count;
```
*Note: Uses existing `QuestionLog` as source of truth; counter can be materialized view or separate table.*

### 5.3 Deduplication Against KnowledgeBase
Before enqueueing, check:
```sql
SELECT 1 FROM knowledge_base 
WHERE owner_id = (SELECT id FROM owners WHERE bot_id = ?) 
  AND normalize_question(question) = ?
  AND answered = TRUE;
```
If exists → skip enqueue, log `skipped_duplicate`.

### 5.4 Answer Generation Pipeline

**Strategy order** (from `PROACTIVE_KB_STRATEGY`):
1. `context` — `ContextAnswerGenerator`: looks up in business context
   - `price` → find Service by name in context → "Usluga X kosta Y RSD, trajanje Z min"
   - `location` → find Location → "Naše lokacije: adresa A, radno vreme B"
   - `schedule` → find ScheduleOverride → "Radno vreme: ..."
2. `llm` — `LLMAnswerGenerator`: structured prompt with business context
3. `empty` — `EmptyPlaceholderGenerator`: returns `None` → KB entry with `answered=False`

Each generator returns `str | None`. Pipeline tries next on `None` or exception.

### 5.5 Queue Processing (Cron)

```python
async def process_proactive_kb_queue(batch_limit=100) -> dict:
    stats = {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0}
    items = await fetch_pending_queue(batch_limit)
    for item in items:
        await mark_processing(item.id)
        try:
            answer = await generate_answer(item.question_text, item.intent, business_context)
            if answer is None:
                answer = ""  # placeholder
                answered = False
            else:
                answered = True
            await upsert_knowledge_base(item.bot_id, item.question_text, answer, answered, proactive_source=True)
            await mark_done(item.id)
            stats["created"] += 1
        except Exception as e:
            await mark_failed(item.id, str(e))
            stats["failed"] += 1
        stats["processed"] += 1
    await cleanup_old_done(ttl_days)
    return stats
```

### 5.6 Language Support
- `QuestionLog.language` (default `sr`) flows through counter → queue → KB
- KB entries are per-language; same question in `sr` and `en` = two KB entries

### 5.7 Race Conditions
- Counter: **atomic UPSERT** (single SQL statement)
- Queue: **unique constraint** on `(bot_id, normalized_question, intent, language)` prevents duplicate queue entries
- KB insert: **ON CONFLICT** on `(owner_id, normalized_question, language)` → update `answer`, `answered`, `proactive_source`

### 5.8 Queue TTL & Cleanup
- Cron cleans `done` items older than `PROACTIVE_KB_QUEUE_TTL_DAYS` (default 30)
- `failed` items with `retry_count >= PROACTIVE_KB_MAX_RETRIES` → move to `dead_letter` table or delete

### 5.9 Answer Quality Validation
- `ContextAnswerGenerator`: if no data in context → returns `None` (fallback to next)
- `LLMAnswerGenerator`: validates non-empty, not `"ne znam"`, not error
- Empty string `""` → treated as `None` (fallback)

### 5.10 Per-Bot Config Storage (Extensible)
For MVP: **env vars only** (global).
Future: new table `ProactiveKBConfig(bot_id PK, config JSONB)` with env fallback.

### 5.11 Rollback / Disable
- `PROACTIVE_KB_ENABLED=false` → cron no-op, counter still increments (for later enable)
- Per-bot: `ProactiveKBConfig.enabled = false` (future)

### 5.12 Metrics / Observability
Structured log per cron run:
```
proactive_kb_cron {
  "bot_id": "...",
  "processed": 5,
  "created": 3,
  "skipped_duplicate": 1,
  "skipped_existing_kb": 1,
  "failed_generation": 0,
  "queue_ttl_cleaned": 2
}
```

---

## 6. Integration Points

### 6.1 `fallback.py:_run_detection`
After `detect_gap` (or before), call:
```python
await increment_question_counter(bot_id, question_text, detected_intent, language)
```

### 6.2 Scheduler
Register `cron_proactive_kb` at 03:00 UTC daily.

### 6.3 SI-1 OutcomeTracker
Auto-created KB entries have `proactive_source=True` → filterable in analytics.

---

## 7. Testing Strategy

### Unit tests (`tests/unit/`)
- `normalize_question`: diacritics, punctuation, case, whitespace
- `ContextAnswerGenerator`: price/location/schedule context lookup
- `LLMAnswerGenerator`: mock LLM, error handling
- `EmptyPlaceholderGenerator`: returns None
- `generate_answer`: strategy pipeline order, fallback
- Counter: atomic increment, language separation
- Deduplication: existing KB → skip

### Async-DB tests (`tests/unit/test_proactive_kb.py`)
- Full pipeline: QuestionLog → counter → queue → KB insert
- Cron job: batch processing, stats, cleanup
- Config overrides via env vars
- Language separation
- Duplicate prevention (counter + KB)

### Coverage
- Suite-wide `--cov-fail-under=90`

---

## 8. Rollout / Migration

### Migration 1: `ProactiveKBQueue` table + `KnowledgeBase.proactive_source`
```bash
alembic revision -m "add proactive_kb_queue + knowledge_base.proactive_source"
alembic upgrade head
```

### Migration 2: (future) `ProactiveKBConfig` table

### Deployment
- Ship behind `PROACTIVE_KB_ENABLED=false`
- Enable per-bot via env when ready
- Backfill: cron can process historical `QuestionLog` (optional script)

---

## 9. Dependencies & Risks

| Item | Risk | Mitigation |
|------|------|------------|
| Normalization quality | False positives/negatives in matching | Test extensively with real data; log normalization samples |
| LLM cost | `llm` strategy calls Groq | Default strategy `context,empty` (no LLM); `llm` opt-in |
| Answer hallucination | LLM invents business data | Context-first strategy; LLM only for gaps |
| Queue growth | Unprocessed items accumulate | TTL cleanup + batch limit + monitoring |
| Duplicate KB | Race condition on insert | ON CONFLICT upsert + unique constraint |

---

## 10. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-08-28-si3-proactive-kb-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**

---

## Appendix: File Structure

```
src/father/selfimprove/
├── proactive_kb.py          # NEW: core orchestrator
├── answer_generators.py     # NEW: strategy implementations
├── normalize.py             # NEW: question normalization
├── __init__.py              # UPDATE: exports

src/father/routes/
├── cron_proactive_kb.py     # NEW: cron endpoint
├── __init__.py              # UPDATE: register cron

alembic/versions/
├── ..._add_proactive_kb_queue.py
├── ..._add_kb_proactive_source.py

tests/unit/
├── test_proactive_kb.py          # NEW
├── test_answer_generators.py     # NEW
├── test_normalize.py             # NEW
```
