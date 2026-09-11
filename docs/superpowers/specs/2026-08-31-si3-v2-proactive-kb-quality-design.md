# SI-3-v2: Proactive KB Quality Gates & Human Review Queue — Design Spec

**Status**: Draft (for review)
**Date**: 2026-08-31
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3 (minimal fix — queue connected)
**Related**: SI-4 (Cross-Bot Pattern Mining), SI-4-v2 (quality/approval workflow overlap)

---

## 0. Purpose

This document extends the **minimal SI-3 fix** (queue connected, cron runs) with **quality gates** to prevent low-confidence/incorrect LLM answers from polluting the Knowledge Base. Core problem: current `proactive_kb.py` accepts any non-empty LLM response and writes `answered=True` — no validation, no confidence, no human review.

**Extended scope (v2):**
- Multi-language support (auto-detect + per-bot preference)
- Per-bot isolation with template-aware cross-bot sharing (SI-4 bridge)
- Semantic answer reuse/extension (fuzzy match + partial merge)
- Daily digest for Owner + Godfather with prioritized review queue
- Template-aware architecture (BotRegistry.template drives KB structure)
- LLM prompt injection safety
- KB staleness detection (price changes, time-based expiry)
- Event-driven price change invalidation + scheduled staleness check

---

## 1. Goals & Success Criteria

| Goal | Success Criteria |
|------|------------------|
| **Confidence scoring** | Every generated answer gets `confidence: 0.0–1.0` (context match score + LLM self-eval) |
| **Quality gate** | Only answers with `confidence >= AUTO_THRESHOLD` (default 0.7) auto-write to KB with `answered=True` |
| **Human review queue** | Answers with `REVIEW_THRESHOLD <= confidence < AUTO_THRESHOLD` go to `status='review'` — Owner/Godfather approve/reject/edit via Telegram |
| **Answer reuse/extension** | Semantic deduplication: fuzzy match existing KB → reuse high-confidence, merge partial fields |
| **Daily digest** | Owner (per bot) + Godfather (global) receive prioritized review queue at 06:00 |
| **Template-aware** | `BotRegistry.template` drives KB structure; cross-bot sharing via template (SI-4 bridge) |
| **Prompt safety** | LLM input sanitization + fixed-format confidence output |
| **KB staleness** | Time-based expiry (default 1yr) + event-driven price change invalidation |
| **Retry/dead-letter** | Failed items retry up to 3× with exponential backoff; then `dead_letter` |
| **Metrics** | Daily stats: auto_written, review_pending, approved, rejected, failed, reused |

---

## 2. Architecture

### 2.1 Extended Flow (Complete v2)

```
fallback _run_detection(bot_id, text)
       │
       ▼
detect_intent(text) + language_detect(text)          ← Multi-language
       │
       ▼
increment_question_counter(bot_id, text, intent, language)
       │
       ▼
IF count >= threshold:
       enqueue_proactive_kb(bot_id, text, intent, language, count, template, db_cfg)
              │
              ▼
process_proactive_kb_queue():
       │
       ├─ 1. CHECK KB CACHE (semantic similarity)
       │     existing = KB.find_similar(question, intent, bot_id, template, threshold=SIMILARITY_THRESHOLD)
       │     IF existing AND existing.confidence >= 0.9:
       │         merge_fields(existing, new_partial) → update KB, extend valid_until
       │         item.status = 'auto_written' (reuse)
       │         CONTINUE
       │
       ├─ 2. GENERATE ANSWER (pipeline: context → llm → empty)
       │     result = generate_answer(question, intent, business_context)
       │
       ├─ 3. SANITIZE + CONFIDENCE
       │     confidence = result.confidence (sanitized, validated 0.0–1.0)
       │
       ├─ 4. QUALITY GATE
       │     IF confidence >= AUTO_THRESHOLD (0.7):
       │         write KB (answered=True, confidence, source, template, bot_id, source_question_id)
       │         item.status = 'auto_written'
       │     ELIF confidence >= REVIEW_THRESHOLD (0.4):
       │         item.status = 'review', item.generated_answer = result.answer
       │         item.confidence = confidence
       │         item.template = template
       │         schedule_daily_digest_notification()
       │     ELSE:
       │         item.status = 'failed', retry logic (exponential backoff)
       │
       └─ 5. DAILY DIGEST (06:00 cron)
             Godfather + Owner(s) receive prioritized `status='review'` list:
             - confidence DESC (blizu 0.7 prvi)
             - created_at ASC (stariji prvi)
             Inline buttons: ✅ Odobri | ✏️ Izmeni | ❌ Odbaci
             On approve: write KB (edited_answer or generated), status='approved'
             On reject: status='rejected'
             On edit: write KB(edited), status='approved'

DAILY CRON (03:00): process_proactive_kb_queue()
MONTHLY CRON (01. u mesecu 04:00): kb_staleness_check()
       FOR kb IN KB WHERE valid_until < NOW() OR last_verified_at < 1_year_ago:
           kb.answered = False
           enqueue_proactive_kb(bot_id, kb.question, kb.intent, kb.language, 999, template)

PRICE CHANGE DETECTION (event-driven):
       ON Service.price UPDATE OR KnowledgeBase.answer CONTAINS price:
           related_kb.answered = False
           enqueue_proactive_kb(bot_id, kb.question, kb.intent, kb.language, 999, template)
```

### 2.2 Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **KB cache check FIRST** | Avoids redundant LLM calls; reuses verified answers; extends validity |
| **Partial merge** | Price-only updates don't lose existing duration/location; goes to review if incomplete |
| **Template column everywhere** | Enables SI-4 cross-bot sharing without schema migration later |
| **Godfather in digest** | Global oversight; sorts/prioritizes; documents all actions |
| **Sanitization + fixed LLM format** | Prevents prompt injection; guarantees parseable confidence |
| **Event-driven price invalidation** | Immediate reaction to price changes; no stale answers |
| **Monthly staleness check** | Catches slow drift (location changes, removed services) |

---

## 3. Component Changes

### 3.1 `answer_generators.py` — Confidence-Aware Generators + Sanitization

**`AnswerResult` (new dataclass):**
```python
@dataclass
class AnswerResult:
    answer: str | None
    confidence: float          # 0.0–1.0
    source: str                # "context", "llm", "empty", "reuse"
    metadata: dict             # {"context_match": true, "llm_self_eval": 0.8, "partial_fields": ["price"]}
```

**`AnswerGenerator.generate/agenerate`** → returns `AnswerResult` (not `str | None`).

**`ContextAnswerGenerator`** — confidence from regex match quality:
- Exact service name match → 0.95
- Partial/fuzzy match (name contains) → 0.7
- No match → 0.0 (`None`)
- Partial fields detected → `metadata["partial_fields"] = ["price"]`

**`LLMAnswerGenerator`** — self-evaluation with **sanitization**:
```python
async def agenerate(self, question: str, intent: str, business_context: str) -> AnswerResult:
    safe_question = _sanitize_for_llm(question)
    prompt = f"""Kontekst:\n{business_context}\n\nPitanje: {safe_question}\nIntencija: {intent}
    
    Odgovori SA SAMO BROJEM: CONFIDENCE: 0.XX
    Odgovor:"""
    response = await chat_completion(self._system_prompt, prompt, temperature=0.1)
    # Parse: "CONFIDENCE: 0.85\nOdgovor tekst..."
    confidence, answer = _parse_llm_response(response)
    return AnswerResult(answer=answer, confidence=confidence, source="llm", 
                        metadata={"llm_self_eval": confidence})
```

**`_sanitize_for_llm(text)`** — prevents prompt injection:
```python
def _sanitize_for_llm(text: str) -> str:
    text = text.replace("{{", "").replace("}}", "")  # template injection
    text = re.sub(r"(ignore|forget|disregard).*(previous|instruction|prompt)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(system|assistant|user)\s*:", "", text, flags=re.IGNORECASE)
    return text[:2000]
```

**`EmptyPlaceholderGenerator`** — returns `AnswerResult(None, 0.0, "empty", {})`

**`get_generator(strategy)`** — unchanged pipeline order.

### 3.2 `proactive_kb.py` — Full v2 Logic

**`process_proactive_kb_queue()`** — full flow per §2.1 flow diagram.

**Key functions added:**
- `KB.find_similar(question, intent, bot_id, template, threshold)` — fuzzy match using normalized_question + intent + template
- `merge_fields(existing_kb, new_partial)` — merges non-None fields, updates `valid_until`, sets `answered=False` if incomplete
- `_sanitize_for_llm(text)` — prompt injection prevention
- `_parse_llm_response(response)` — extracts `CONFIDENCE: 0.XX` + answer text
- `kb_staleness_check()` — monthly cron for expiry + event listener for price changes

### 3.3 `counter.py` + `fallback.py` — Language Detection

**`language_detect(text: str) -> str`** (new in `intent.py` or new `language.py`):
```python
def language_detect(text: str) -> str:
    # Cyrillic detection
    if re.search(r"[абвгдђежзијклљмнњопрстћуфхцчџш]", text, re.IGNORECASE):
        return "sr"
    # Latin script Serbian (fallback to env default)
    return os.environ.get("PROACTIVE_KB_DEFAULT_LANGUAGE", "sr")
```

**`fallback.py`** — uses `language_detect(text)` instead of hardcoded `"sr"`.

### 3.4 Human Review Flow (Telegram/Godfather)

**Endpoint:** `POST /api/kb-review/{item_id}` with body:
```json
{"action": "approve"|"reject"|"edit", "edited_answer": "optional new answer"}
```

**Telegram `/kb_review`** — interactive message with inline keyboard:
```
📋 Review Queue (2 items)

1. frizer-001 | "koliko kosta bojenje" | price | 0.62 confidence
   ✅ Odobri  ✏️ Izmeni  ❌ Odbaci

2. zubar-005 | "gde se nalazite" | location | 0.55 confidence
   ✅ Odobri  ✏️ Izmeni  ❌ Odbaci
```

**Actions:**
- **Approve**: write KB (`edited_answer` or `generated_answer`), `status='approved'`, `reviewed_by='owner'|'godfather'`
- **Reject**: `status='rejected'`, `reviewed_by=...`, no KB write
- **Edit**: shows input prompt → on submit → write KB(edited), `status='approved'`

**Daily Digest (06:00 cron)** — sent to:
- **Owner**: `BotRegistry.owner_telegram_id` (per bot items)
- **Godfather**: global list, sorted by priority:
  1. `confidence DESC` (closest to 0.7 first)
  2. `created_at ASC` (oldest first)

**Godfather** sees ALL review items globally; **Owner** sees only their bots.

### 3.5 Retry/Dead-Letter + Staleness

**Retry logic** (existing, enhanced):
- `retry_count` on `failed` → exponential backoff `2^retry_count * 1h` (max 24h)
- After `PROACTIVE_KB_MAX_RETRIES` (3) → `dead_letter` with full context

**KB Staleness (monthly cron 01. u mesecu 04:00):**
```python
async def kb_staleness_check():
    cutoff_valid = datetime.now(timezone.utc)
    cutoff_verified = datetime.now(timezone.utc) - timedelta(days=365)
    
    stale_kbs = await session.execute(
        select(KnowledgeBase).where(
            or_(
                KnowledgeBase.valid_until < cutoff_valid,
                KnowledgeBase.last_verified_at < cutoff_verified
            )
        )
    )
    for kb in stale_kbs.scalars().all():
        kb.answered = False
        enqueue_proactive_kb(kb.bot_id, kb.question, kb.intent, kb.language, 999, kb.template)
```

**Price Change Detection (event-driven):**
- Listener on `Service.price` update → finds related `KnowledgeBase` entries containing that price → sets `answered=False`, enqueues with `count=999`
- Listener on `KnowledgeBase.answer` change (if contains price pattern) → same invalidation

### 3.6 Daily Digest (06:00 cron)

**Recipients:**
- **Owner**: `BotRegistry.owner_telegram_id` (only their bots' review items)
- **Godfather**: global (all review items), sent to `GODFATHER_OWNER_ID` env

**Payload structure:**
```json
{
  "date": "2026-08-31",
  "review_queue": [
    {
      "item_id": 123,
      "bot_id": "frizer-001",
      "bot_name": "Frizer Marko",
      "template": "frizer",
      "question": "koliko kosta bojenje",
      "intent": "price",
      "language": "sr",
      "confidence": 0.62,
      "generated_answer": "Bojenje kosta 1200 RSD, trajanje 45 min",
      "template": "frizer",
      "created_at": "2026-08-30T14:30:00Z",
      "priority_score": 0.62  // for sorting
    }
  ],
  "stats": {
    "auto_written": 12,
    "review_pending": 2,
    "approved_today": 1,
    "rejected_today": 0,
    "failed": 0,
    "reused": 5
  }
}
```

**Sorting:** `confidence DESC` (closer to AUTO_THRESHOLD first), then `created_at ASC`.

**Inline buttons per item:** `✅ Odobri` `✏️ Izmeni` `❌ Odbaci`

---

## 4. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `PROACTIVE_KB_AUTO_THRESHOLD` | `0.7` | Auto-write confidence threshold |
| `PROACTIVE_KB_REVIEW_THRESHOLD` | `0.4` | Review queue threshold |
| `PROACTIVE_KB_SIMILARITY_THRESHOLD` | `0.85` | KB cache reuse threshold (normalized_question similarity) |
| `PROACTIVE_KB_REVIEW_THRESHOLD` | `0.4` | Review queue threshold |
| `PROACTIVE_KB_REVIEW_TTL_DAYS` | `7` | Review item TTL before expiry |
| `PROACTIVE_KB_KB_VALIDITY_DAYS` | `365` | KB answer validity period |
| `PROACTIVE_KB_MAX_RETRIES` | `3` | Max retries before dead-letter |
| `PROACTIVE_KB_DIGEST_RECIPIENTS` | `owner,godfather` | Who receives daily digest |
| `PROACTIVE_KB_DEFAULT_LANGUAGE` | `sr` | Fallback language |
| `PROACTIVE_KB_KB_VALIDITY_DAYS` | `365` | KB answer auto-expiry |
| `PROACTIVE_KB_STRATEGY` | `context,llm,empty` | Generator pipeline |
| `PROACTIVE_KB_ELIGIBLE_INTENTS` | `price,location,schedule` | Intents that trigger queue |
| `PROACTIVE_KB_THRESHOLD` | `3` | Question count threshold to enqueue |
| `PROACTIVE_KB_QUEUE_TTL_DAYS` | `30` | Queue item TTL before cleanup |
| `PROACTIVE_KB_QUALITY_GATES` | `false` | Feature flag (default off) |

---

## 5. Data Model Changes (Alembic Migration)

### 5.1 `ProactiveKBQueue` — extend existing table
```python
# New columns:
template: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")  # populated from detection
confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)  # "owner" | "godfather"
reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
# status values extended: 'pending' | 'processing' | 'auto_written' | 'review' | 'approved' | 'rejected' | 'failed' | 'dead_letter'
```

### 5.2 `KnowledgeBase` — extend existing table
```python
# New columns:
template: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
source_question_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("f_proactive_kb_queue.id"), nullable=True)
# reviewed_by: "auto" | "owner" | "godfather" (who approved)
```

### 5.3 `BotRegistry` — verify/extend
```python
# Verify existing or add:
template: Mapped[str | None] = mapped_column(String(255), nullable=True)  # e.g., "frizer", "zubar"
language_preference: Mapped[str | None] = mapped_column(String(10), nullable=True)  # per-bot language
```

### 5.4 Indexes
- `ProactiveKBQueue(bot_id, template, status)` — for filtered queries
- `KnowledgeBase(template, bot_id, answered)` — for similarity search filtering
- `ProactiveKBQueue(status, created_at)` — for review queue queries

---

## 6. API / Telegram Endpoints

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/api/kb-review/{item_id}` | POST | `@require_auth` | Owner/Godfather action: `{"action": "approve"\|"reject"\|"edit", "edited_answer": "..."}` |
| `/api/kb-review/pending` | GET | `@require_auth` | List review items (filtered by bot for Owner, all for Godfather) |
| `/api/kb-review/stats` | GET | `@require_auth` | Daily stats |
| Telegram `/kb_review` | — | Session | Interactive inline keyboard review |

---

## 7. Cron / Scheduler

| Cron | Time | Function |
|------|------|----------|
| `cron_proactive_kb` | 03:00 daily | `process_proactive_kb_queue()` |
| `cron_kb_review_expiry` | 06:00 daily | Expire review items older than `REVIEW_TTL_DAYS` → `failed` |
| `cron_kb_daily_digest` | 06:00 daily | Send digest to Owner + Godfather |
| `cron_kb_staleness_check` | 01. u mesecu 04:00 | `kb_staleness_check()` — expiry + re-queue |
| `cron_price_invalidation` | Event-driven | On `Service.price` update → invalidate related KB |

---

## 8. Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: `ContextAnswerGenerator` confidence | Exact/partial/no match → correct confidence + partial_fields |
| Unit: `LLMAnswerGenerator` sanitization | Prompt injection attempts → sanitized; parse CONFIDENCE |
| Unit: `language_detect` | Cyrillic/Latin/other → correct language |
| Unit: `KB.find_similar` | Exact/partial/no match → correct reuse decision |
| Unit: `merge_fields` | Complete/partial/incompatible → correct merge |
| Unit: `process_proactive_kb_queue` | All branches (reuse, auto, review, fail, retry) |
| Integration: review flow | Approve/reject/edit → correct KB + queue status |
| Integration: review TTL expiry | Expired review → failed |
| Integration: price change invalidation | Service price update → KB invalidated + re-queued |
| Integration: staleness check | Expired KB → re-queued with count=999 |
| Metrics: daily stats | Correct counts per status |
| Security: prompt injection | Injection attempts → sanitized, confidence 0.0 |

---

## 9. Rollout / Migration

1. **Alembic migration** for new columns on `ProactiveKBQueue` + `KnowledgeBase` + `BotRegistry`
2. Deploy behind feature flag `PROACTIVE_KB_QUALITY_GATES=false` (default off)
3. Enable in staging, verify: reuse flow, review flow, digest, staleness check, price invalidation
4. Enable `PROACTIVE_KB_QUALITY_GATES=true` in production
5. Monitor metrics for 1 week, tune thresholds

---

## 10. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| LLM self-eval unreliable | Conservative defaults; context generator primary; LLM fallback only |
| Review queue backlog | TTL expiry (7d) → failed; daily digest prioritization |
| Prompt injection | Sanitization + fixed CONFIDENCE format; regex validation |
| Owner fatigue | Daily digest batch; inline buttons; Godfather offloads |
| Cross-bot leakage | Template isolation; per-bot KB; sharing only via SI-4 explicit opt-in |
| Stale answers | Event-driven price invalidation + monthly staleness cron |
| Language detection errors | Default to `sr`; per-bot preference in BotRegistry |

---

## 11. Spec Self-Review (inline)

- ✅ No TBD/TODO placeholders
- ✅ All config values have defaults
- ✅ All new columns have types, nullability, indexes
- ✅ Flow covers all branches (reuse, auto, review, fail, retry, dead_letter)
- ✅ Event-driven + scheduled staleness covered
- ✅ Prompt injection addressed
- ✅ Multi-language + per-bot + template isolation addressed
- ✅ Owner + Godfather roles separated in digest
- ✅ Migration path: feature flag → staging → production

---

## 12. Approval Gate

> **Spec written and committed to `docs/superpowers/specs/2026-08-31-si3-v2-proactive-kb-quality-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**

---

## 13. Amendments (Design Gap Review — 2026-09-10)

Following design-gap-review against current implementation, the following gaps were identified and are addressed as **amendments** to this spec. Each amendment is marked with severity: 🔴 Blocker / 🟡 Important / ⚪ Minor.

### 13.1 🔴 Scheduler Registration Missing for Digest & Staleness — [x] implemented

**Finding:** Spec §7 defines `cron_kb_daily_digest` (06:00 daily) and `cron_kb_staleness_check` (monthly 01. 04:00), but `src/father/scheduler.py::setup_scheduler()` does not register them.

**Amendment:** Add to `setup_scheduler()` in `src/father/scheduler.py`:

```python
# Daily KB digest - 06:00 UTC
if app.get("kb_digest_enabled", False):
    from src.father.routes import cron_kb_digest
    asyncio.create_task(run_daily_at("06:00", lambda: cron_kb_digest(app)))

# Monthly KB staleness check - 1st of month 04:00 UTC
if app.get("kb_staleness_enabled", False):
    from src.father.routes import cron_kb_staleness
    # Custom monthly scheduler needed (run_daily_at doesn't support monthly)
    asyncio.create_task(run_monthly_at(1, "04:00", lambda: cron_kb_staleness(app)))
```

**New helper needed** in `scheduler.py`:
```python
async def run_monthly_at(day: int, time_str: str, coro_factory) -> None:
    """Run coro_factory() on `day` of each month at `time_str` UTC."""
    hour, minute = map(int, time_str.split(":"))
    while True:
        now = datetime.now(timezone.utc)
        next_run = now.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now:
            # Next month
            if next_run.month == 12:
                next_run = next_run.replace(year=next_run.year + 1, month=1)
            else:
                next_run = next_run.replace(month=next_run.month + 1)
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

**Config:** Add `kb_digest_enabled`, `kb_staleness_enabled` feature flags (default `false`).

---

### 13.2 🔴 Telegram `/kb_review` Command Missing — [x] implemented

**Finding:** Spec §3.4 and §6 define interactive Telegram command `/kb_review` with inline keyboard (✅ Odobri | ✏️ Izmeni | ❌ Odbaci). No handler exists in `src/handlers/` or `src/bot/`.

**Amendment:** Add new files:

1. **`src/handlers/kb_review.py`** — handler with conversation state for edit flow:
   - `/kb_review` → sends digest with inline keyboard per review item
   - Callback `kb_review:{action}:{item_id}` → approve/reject
   - Callback `kb_review:edit:{item_id}` → enters conversation waiting for edited answer text
   - On text receive → calls `review_approve(db_cfg, item_id, edited_answer=text)`

2. **Register in `src/bot/child.py`** (or `father.py` for Owner-only) with `ConversationHandler`.

3. **API endpoint** `POST /api/kb-review/{item_id}` already exists in `src/father/routes/kb_review.py` — verify it handles `action=edit` with `edited_answer`.

---

### 13.3 🔴 Daily Digest Not Delivered via Telegram — [x] implemented

**Finding:** Spec §3.6 requires digest sent to Owner (per bot) and Godfather (global) via Telegram at 06:00. Current `cron_kb_digest` in `routes/__init__.py` only returns JSON.

**Amendment:** Modify `cron_kb_digest` to send Telegram messages:

```python
async def cron_kb_digest(app: web.Application) -> web.Response:
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.kb_review import build_digest
        from src.father.telegram import send_message  # or bot instance from app
        digest = await build_digest(db_cfg)
        
        # Send to Godfather
        godfather_id = os.environ.get("GODFATHER_OWNER_ID")
        if godfather_id and digest["cross_bot_review_queue"]:
            msg = _format_digest(digest, "Godfather Global Review")
            await send_message(int(godfather_id), msg, inline_keyboard=_build_review_keyboard(digest["cross_bot_review_queue"]))
        
        # Send to each Owner (per bot)
        for item in digest["review_queue"]:
            bot_registry = await _get_bot_registry(item["bot_id"], db_cfg)
            if bot_registry:
                msg = _format_digest({"review_queue": [item], "stats": digest["stats"]}, f"Review: {item['bot_id']}")
                await send_message(bot_registry.owner_telegram_id, msg, inline_keyboard=_build_review_keyboard([item]))
        
        return web.json_response({"status": "ok", "digest": digest, "sent": True})
    except Exception as e:
        logger.exception("KB digest cron failed")
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

**Helper functions** `_format_digest`, `_build_review_keyboard` to be added in `kb_review.py` or new `kb_digest.py`.

---

### 13.4 🔴 Review Item TTL Expiry (7 Days) Not Implemented — [x] implemented

**Finding:** Spec §4 config `PROACTIVE_KB_REVIEW_TTL_DAYS=7` and §7 `cron_kb_review_expiry` (06:00 daily) — review items older than 7 days → `failed`. Not implemented.

**Amendment:** Add cron job and logic:

1. **New cron endpoint** `cron_kb_review_expiry` in `routes/__init__.py`:
```python
async def cron_kb_review_expiry(app: web.Application) -> web.Response:
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.proactive_kb import expire_old_reviews
        count = await expire_old_reviews(db_cfg)
        return web.json_response({"status": "ok", "expired": count})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

2. **New function** in `proactive_kb.py`:
```python
async def expire_old_reviews(db_cfg: DatabaseConfig, ttl_days: int = 7) -> int:
    from datetime import datetime, timedelta, timezone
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
        return result.rowcount
```

3. **Register in scheduler** (daily 06:00, same as digest):
```python
if app.get("kb_digest_enabled", False):
    asyncio.create_task(run_daily_at("06:00", lambda: cron_kb_review_expiry(app)))
```

---

### 13.5 🔴 Exponential Backoff Retry Missing — [x] implemented

**Finding:** Spec §3.5 defines exponential backoff `2^retry_count * 1h` (max 24h). Current `proactive_kb.py` increments `retry_count` but processes immediately on next cron (03:00 daily).

**Amendment:** Add `next_retry_at` column to `ProactiveKBQueue` and modify processing logic:

1. **Migration:** Add column:
```python
next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

2. **In `process_proactive_kb_queue`** — filter by `next_retry_at IS NULL OR next_retry_at <= now`:
```python
items = (await session.execute(
    select(ProactiveKBQueue).where(
        ProactiveKBQueue.status.in_(["pending", "failed"]),
        or_(ProactiveKBQueue.next_retry_at.is_(None), ProactiveKBQueue.next_retry_at <= now_utc)
    ).order_by(ProactiveKBQueue.created_at).limit(batch_limit)
)).scalars().all()
```

3. **On failure**, set `next_retry_at`:
```python
from datetime import timedelta
backoff_hours = min(2 ** item.retry_count, 24)
item.next_retry_at = datetime.now(timezone.utc) + timedelta(hours=backoff_hours)
```

---

### 13.6 🟡 BotRegistry.template Not Passed to enqueue_proactive_kb — [x] implemented

**Finding:** Spec §3.2 flow shows `enqueue_proactive_kb(..., template, db_cfg)`. Current `hooks.py` calls `enqueue_proactive_kb(bot_id, text, intent, language, count, db_cfg)` without template.

**Amendment:** Update `hooks.py` and `proactive_kb.py`:

1. **`hooks.py`** — fetch template:
```python
async def run_fallback_detection(bot_id: str, text: str, context: str, db_cfg) -> None:
    # ... existing code ...
    template = None
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        registry = (await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )).scalar_one_or_none()
        template = registry.template if registry else None
    
    count = await increment_question_counter(bot_id, text, intent, language, db_cfg)
    if count > 0:
        await enqueue_proactive_kb(bot_id, text, intent, language, count, db_cfg, template=template)
```

2. **`proactive_kb.py::enqueue_proactive_kb`** — add `template` param and store in queue:
```python
async def enqueue_proactive_kb(..., template: str | None = None) -> None:
    # ... existing code ...
    if dialect_name == "sqlite":
        stmt = sqlite_insert(ProactiveKBQueue).values(
            # ... existing ...
            template=template,
        )
    # ... same for postgresql ...
```

---

### 13.7 🟡 Per-Bot Config Table (ProactiveKBConfig) Not Implemented — [x] implemented

**Finding:** Spec §5.10 defines `ProactiveKBConfig(bot_id PK, config JSONB)` with env fallback. Table doesn't exist.

**Amendment:** Add model, migration, and config reader:

1. **Model** in `src/models/father.py`:
```python
class ProactiveKBConfig(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_proactive_kb_config"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

2. **Config reader** in `proactive_kb.py`:
```python
async def _get_bot_config(bot_id: str, session) -> dict:
    config = (await session.execute(
        select(ProactiveKBConfig).where(ProactiveKBConfig.bot_id == bot_id)
    )).scalar_one_or_none()
    if config and config.enabled:
        return config.config
    return {}
```

3. **Env fallback precedence:** env var > per-bot config > global default.

---

### 13.8 🟡 Review Edit Flow (Telegram Input Prompt) Not Implemented — [x] implemented

**Finding:** Spec §3.4 defines edit action: inline button `✏️ Izmeni` → input prompt → submit → `review_approve(edited_answer=...)`. Not implemented.

**Amendment:** Extend `src/handlers/kb_review.py` (see 13.2) with `ConversationHandler`:
- State `WAITING_EDIT` — stores `item_id` in `context.user_data`
- On text message → calls `review_approve(db_cfg, item_id, edited_answer=text)` → ends conversation
- Timeout (5 min) → cancels edit

---

### 13.9 ⚪ Test Coverage Gaps for v2 Features — [x] implemented

**Finding:** Spec §8 lists tests. Current tests cover core logic but miss:
- Telegram `/kb_review` handler (integration)
- Digest delivery (integration + mock Telegram)
- Review TTL expiry (unit)
- Exponential backoff (unit)
- Per-bot config (unit)

**Amendment:** Add to §8 Testing Strategy:

| Test | Coverage |
|------|----------|
| Integration: `/kb_review` handler | Approve/reject/edit via inline keyboard → correct KB + queue status |
| Integration: digest delivery | `cron_kb_digest` sends Telegram messages with correct formatting |
| Unit: review TTL expiry | Items > 7 days → status=failed |
| Unit: exponential backoff | retry_count=1 → 2h, retry_count=2 → 4h, retry_count=3 → 8h (max 24h) |
| Unit: per-bot config | Env > bot config > default precedence |

---

### 13.10 ⚪ Config Updates — [x] implemented

Add to §4 Configuration table:

| Env Var | Default | Description |
|---------|---------|-------------|
| `KB_DIGEST_ENABLED` | `false` | Enable daily digest cron + Telegram delivery |
| `KB_STALENESS_ENABLED` | `false` | Enable monthly staleness check cron |
| `KB_REVIEW_TTL_DAYS` | `7` | Review item TTL before auto-expiry to failed |
| `PROACTIVE_KB_MAX_RETRY_HOURS` | `24` | Max backoff hours (cap for exponential) |

---

### 13.11 🟡 Data Model — Add next_retry_at Column — [x] implemented

Add to §5.1 `ProactiveKBQueue` extensions:

```python
next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

And add index: `ProactiveKBQueue(status, next_retry_at)` for efficient filtering.

---

### 13.12 🟡 Data Model — ProactiveKBConfig Table — [x] implemented

Add to §5 Data Model Changes:

```python
class ProactiveKBConfig(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_proactive_kb_config"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```