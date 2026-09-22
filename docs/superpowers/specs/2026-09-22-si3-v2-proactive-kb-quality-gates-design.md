# SI-3-v2: Proactive KB Quality Gates + Dashboard Review Queue

**Status:** 📋 Planirano  
**Prioritet:** Srednji  
**Datum:** 2026-09-22  
**Autor:** Brainstorming session  
**Baziran na:** SI-3 Proactive KB Enrichment (v1 - minimalni fix završen 2026-08-31)

---

## 1. Cilj

Unaprediti postojeći SI-3 Proactive KB sistem sa:
- **Quality Gates** - validacija generisanih odgovora pre upisa u KB
- **Multi-dimensional Confidence + Kalibracija** - pouzdaniji confidence scoring
- **Human Review Queue** - Dashboard (Web) + Telegram Bot za human-in-the-loop
- **Retry/Dead-Letter v2** - pametni retry, dead-letter queue, alerting

---

## 2. Tehnička Arhitektura

### Opcija B: Web Dashboard + Telegram Bot integracija

```
┌─────────────────────────────────────────────────────────────┐
│                    Godfather Dashboard (8002)               │
│  ┌─────────┬──────────┬───────────┬─────────┬────────────┐ │
│  │Experim. │ Bandit   │ Sequential│ Guardrails│ Proactive KB│ │  ← NOVI TAB
│  └─────────┴──────────┴───────────┴─────────┴────────────┘ │
│  • KB Queue Table (filter/sort/paginate)                    │
│  • Quality Gate Results (badge, details modal)              │
│  • Review Actions: Approve / Edit / Reject / Requeue        │
│  • Bulk Actions + SLA Badge + Audit Trail                   │
└─────────────────────────────────────────────────────────────┘
                              │
              SSE: kb_queue_update (real-time counts)
                              ▼
┌─────────────────────────────────────────────────────────────┐
│              Telegram Godfather Bot (8001)                  │
│  /kb_review → lista + inline buttons (✅ ✏️ ❌ 🔄)          │
│  Callback handlers: approve / edit / reject / requeue       │
└─────────────────────────────────────────────────────────────┘
```

**Iskorišćene postojeće komponente:**
- Dashboard tabs pattern (Experiments, Bandit, Sequential, Guardrails, Cross-Template)
- SSE event system (`bandit_update`, `sequential_update` → dodati `kb_queue_update`)
- Telegram Godfather bot (komande, callback handlers)
- Jinja2 templates + static files (CSS/JS)
- HMAC auth / Session (API + web UI)
- Cross-template infra (bridges, propagation)
- Telegram callback pattern (`approve/edit/reject` za Feature Requests)

---

## 3. Quality Gates (novi u v2)

| Gate | Implementacija | Threshold (env) | Config |
|------|---------------|-----------------|--------|
| **Completeness** | Heuristika: nema "ne znam", min reči, pokriva sve entitete | `PROACTIVE_KB_COMPLETENESS_MIN_WORDS=20` | env |
| **Consistency** | Token overlap sa postojećim KB > 0.9, nema kontradikcija | `PROACTIVE_KB_CONSISTENCY_THRESHOLD=0.9` | env |
| **Length/Structure** | Min/max reči, obavezne sekcije (cena, vreme, lokacija) | `PROACTIVE_KB_MIN_WORDS=15`, `MAX=500` | env |
| **Intent Alignment** | KL-divergencija između intent-a pitanja i odgovora | `PROACTIVE_KB_INTENT_ALIGNMENT=0.8` | env |

**Gate Result** enum: `PASS` | `PARTIAL` | `FAIL` → stored in `ProactiveKBQueue.quality_gate_result` (JSON)

```json
{
  "completeness": "PASS",
  "consistency": "FAIL",
  "length_structure": "PASS",
  "intent_alignment": "PASS",
  "overall": "PARTIAL",
  "details": {
    "completeness_score": 0.85,
    "consistency_score": 0.72,
    "details": "Answer contradicts existing KB entry for price"
  }
}
```

---

## 3. Multi-Dimensional Confidence + Kalibracija

| Dimenizija | Izvor | Težina |
|------------|-------|--------|
| **Completeness** | Quality gate completeness score | 0.30 |
| **Accuracy** | LLM self-eval + human feedback history | 0.35 |
| **Relevance** | Intent alignment + entity coverage | 0.20 |
| **Consistency** | Cross-KB fact check | 0.15 |

**Final Confidence** = weighted sum → mapped to [0,1]

**Calibration:** Logistic regression na human feedback (is_correct ~ confidence) → Platt scaling, re-train dnevno.

```python
# Weights (configurable via env)
PROACTIVE_KB_WEIGHT_COMPLETENESS=0.30
PROACTIVE_KB_WEIGHT_ACCURACY=0.35
PROACTIVE_KB_WEIGHT_RELEVANCE=0.20
PROACTIVE_KB_WEIGHT_CONSISTENCY=0.15
```

**Calibration:** Logistic regression na human feedback (is_correct ~ confidence) → Platt scaling, re-train dnevno (`PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS=24`).

---

## 4. Review Queue - Dashboard + Telegram

### Dashboard Tab (`/dashboard/outcomes/{bot_id} → "Proactive KB"`)

| Kolona | Tip | Akcija |
|--------|-----|--------|
| Pitanje | text (truncate) | click → modal sa punim tekstom |
| Intent / Template | badge | filter |
| Confidence | badge (color: green/yellow/red) | sort |
| Quality Gates | badge array (✅/⚠️/❌) | hover → detalji |
| Status | badge | click → status change modal |
| Assignee | avatar/name | dropdown za dodelu |
| SLA | badge (green/yellow/red/expired) | auto-refresh |
| Created / SLA Due | datetime | sort |
| Akcije | dropdown | ✅ ✏️ ❌ 🔄 📋 |

**Bulk actions:** ✅ Approve / ❌ Reject / 🔄 Requeue / 📥 Export CSV

**SSE Event:** `kb_queue_update` → `{counts: {...}, item_id?, action?}` (real-time badge update)

### Telegram `/kb_review`

```
/kb_review [status] [bot_id] [limit=10]
```

Inline keyboard per item:
```
[✅ Approve] [✏️ Edit] [❌ Reject] [🔄 Requeue] [📋 Details]
```

Callback data: `kb_review:{action}:{item_id}`

**Callback handlers:** `approve`, `edit`, `reject`, `requeue`, `details`

---

## 5. Retry / Dead-Letter v2

### Status Flow

| Status Flow | Uslov | Akcija |
|-------------|-------|--------|
| `pending` → `processing` | - | start |
| `processing` → `done` | quality gates PASS + confidence ≥ auto | auto-write KB |
| `processing` → `auto_written` | confidence ≥ auto, partial merge OK | merge + KB write |
| `processing` → `review` | confidence ∈ [review, auto) OR quality gate PARTIAL | queue for review |
| `processing` → `failed` | confidence < review OR quality gate FAIL | retry logic |
| `failed` → `pending` (retry) | retry_count < max_retries AND error transient | exponential backoff |
| `failed` → `dead_letter` | retry_count ≥ max_retries OR error permanent | alert + DLQ |

**Transient errors:** timeout, rate_limit, temporary DB lock  
**Permanent errors:** validation_error, schema_error, auth_failed

**Dead Letter Queue:** dashboard tab + Telegram alert (`🚨 DLQ: item #1234`)

---

## 5. Model Changes (Migracija)

### ProactiveKBQueue - nove kolone
```sql
quality_gate_result JSONB      -- {"completeness": "PASS", "consistency": "FAIL", ...}
quality_gate_score FLOAT       -- 0.0-1.0 aggregate
confidence_dims JSONB          -- {"completeness": 0.8, "accuracy": 0.7, ...}
calibrated_confidence FLOAT    -- kalibrisan confidence
review_assignee_id INTEGER     -- FK na Owner/User
review_sla_due TIMESTAMP       -- SLA deadline
review_started_at TIMESTAMP    -- kada je review počeo
review_completed_at TIMESTAMP  -- kada je završen
review_decision VARCHAR(20)    -- APPROVED/EDITED/REJECTED/REQUEUED
review_diff JSONB              -- diff između generated i final
```

### Nove tabele za dashboard
```sql
kb_review_audit (
    id, queue_item_id, reviewer_id, action, old_status, new_status,
    diff_json, created_at
)

kb_quality_gate_log (
    queue_item_id, gate_name, result, score, details_json, created_at
)
```

---

## 6. API / SSE / Telegram Kontrakti

| Endpoint / Event | Opis |
|------------------|------|
| `GET /api/kb/queue` | paginated, filterable queue |
| `GET /api/kb/queue/{id}` | item details + quality gates + diff |
| `POST /api/kb/queue/{id}/review` | `{action: approve/edit/reject/requeue, comment?, edited_answer?}` |
| `POST /api/kb/queue/bulk` | bulk actions |
| `GET /api/kb/stats` | counts by status, SLA compliance |
| **SSE: `kb_queue_update`** | `{counts: {...}, item_id?, action?}` |
| **Telegram `/kb_review`** | list + inline actions |
| **Telegram callback** | `kb_review:{action}:{item_id}` |

---

## 6. Environment Config (nove)

```env
# Quality Gates
PROACTIVE_KB_QUALITY_GATES=true
PROACTIVE_KB_COMPLETENESS_MIN_WORDS=20
PROACTIVE_KB_CONSISTENCY_THRESHOLD=0.9
PROACTIVE_KB_MIN_WORDS=15
PROACTIVE_KB_MAX_WORDS=500
PROACTIVE_KB_INTENT_ALIGNMENT=0.8

# Confidence dim weights
PROACTIVE_KB_WEIGHT_COMPLETENESS=0.30
PROACTIVE_KB_WEIGHT_ACCURACY=0.35
PROACTIVE_KB_WEIGHT_RELEVANCE=0.20
PROACTIVE_KB_WEIGHT_CONSISTENCY=0.15

# Review queue
PROACTIVE_KB_REVIEW_SLA_HOURS=24
PROACTIVE_KB_MAX_RETRIES=3
PROACTIVE_KB_DEAD_LETTER_ALERT=true

# Calibration
PROACTIVE_KB_CALIBRATION_ENABLED=true
PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS=24
```

---

## 6. Migracija + Rollout

1. **Migracija** - dodaje kolone + tabele (additive, bez downtime)
2. **Feature flag** `PROACTIVE_KB_QUALITY_GATES=false` (default off)
3. **Rollout:** enable per-bot via `ProactiveKBConfig.config.quality_gates=true`
4. **Dashboard** - dodaje tab uslovno (ako feature flag on)
5. **Telegram** - `/kb_review` komanda registruje se uslovno

---

## 7. Test Plan

| Layer | Coverage |
|-------|----------|
| Unit | quality gates, confidence calc, calibration, retry logic |
| Integration | pipeline sa quality gates, review flow, retry→DLQ |
| Dashboard E2E | tab render, filters, bulk actions, SSE |
| Telegram E2E | `/kb_review` flow, callbacks, approve/edit/reject |
| E2E Pipeline | enqueue → process → quality gates → review → KB write |

---

## 6. Success Criteria (Definition of Done)

- [ ] Quality gates rade i loguju rezultate
- [ ] Multi-dim confidence + kalibracija radi (kalibracija se pokreće dnevno)
- [ ] Dashboard tab radi: filter, sort, paginacija, bulk actions, SSE real-time
- [ ] Telegram `/kb_review` radi: approve/edit/reject/requeue + audit trail
- [ ] Retry logic: transient retry, permanent → DLQ, alert na DLQ
- [ ] SLA badge radi: green/yellow/red/expired
- [ ] Audit trail: ko šta kada sa diff-om
- [ ] Test coverage ≥ 90% na novom kodu
- [ ] Ruff clean, mypy clean, suite green

---

## 7. Open Questions (pre implementacije)

1. **Reviewer model:** Da li koristi postojeći `Owner` model ili novi `Reviewer` model? → **Koristi `Owner`** (već ima telegram_id, auth)
2. **WebSocket vs SSE:** SSE je jedniji (server→client), WebSocket za bi-directional. SSE dovoljan? → **SSE dovoljan** (server→client update je jedina potreba)
3. **Diff format:** JSON patch (RFC 6902) ili custom diff (old/new string)? → **Custom diff** (old_answer, new_answer strings)
4. **Batch size:** Default batch_limit za cron procesiranje (sada 100)? → **Ostavi 100, konfigurabilno**

---

## 8. Reference

- SI-3 v1: `src/father/selfimprove/proactive_kb.py`, `proactive_kb_pipeline.py`, `proactive_kb_support.py`, `review_ops.py`
- SI-4 cross-template: bridge infra za KB propagacija
- Dashboard: `src/godfather/templates/`, `src/godfather/routes/`, `src/godfather/services.py`
- Telegram: `src/godfather/telegram/`, callback pattern u `proposal_callbacks.py`
- SI-4-v2-5 Cross-template learning: bridge infra za KB propagacija po template-ima

---

**Status:** ✅ Design completed. Ready for implementation plan via `writing-plans` skill.