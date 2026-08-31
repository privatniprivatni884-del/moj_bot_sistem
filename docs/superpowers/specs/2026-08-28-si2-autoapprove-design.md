# SI-2: Auto-approve Design Specification

**Status**: ✅ Approved (implemented)
**Created**: 2026-08-28
**Related**: Backlog item SI-2 (Self-Improving Bot System)
**Prerequisites**: SI-1 (OutcomeTracker) — done; existing proposal pipeline (detect → create → validate → owner-approve → apply → measure)

---

## 1. Overview & Goals

### Problem
The system detects knowledge gaps and creates proposals (`AiDecision`), which are validated and then approved **manually by the owner** through the Godfather Telegram bot. SI-1 (OutcomeTracker) now measures the effect of applied proposals. The remaining gap to true "self-improvement" is **autonomy**: low-risk, complete, well-formed proposals still require a human to click "Potvrdi".

### Goal
Implement **auto-approve** — automatically apply **complete and validated** low-risk proposals (`service`, `location`, `kb_answer`) without human intervention, under strict safety guardrails (master switch, validation, daily cap, cooldown on negative outcomes) and with a full audit trail.

### Success Criteria
| Metric | Target |
|--------|---------|
| Low-risk proposal autonomy | Complete+valid proposals applied without human click |
| Safety | No auto-application when `SELFIMPROVE_AUTO_APPROVE` is off |
| Safety | Auto-approve pauses on any `worsened` outcome (cooldown) |
| Volume control | ≤ 3 auto-applications/day globally |
| Audit | Every auto-application recorded in `AiDecisionLog` with `actor='auto'` |
| SI-1 coherence | Auto-applied decisions are measured by OutcomeTracker like manual ones |

---

## 2. Scope

### In scope
- Enhance `detect.py` to extract as many fields as possible from the client's question (no LLM fabrication).
- New `autoapprove.py` module that decides whether a proposal is auto-applied.
- Hook into `create_or_bump_proposal` to trigger auto-approve synchronously at creation.
- Audit trail (`AiDecisionLog` with `actor='auto'`), status marking (`reviewed_by='auto'`, `human_override=False`, `executed_at`).
- Async visibility in reports + filterable list in decisions.
- Config via env vars.

### Out of scope (YAGNI)
- LLM-based inference of business data (price/duration/address) not present in the question.
- Auto-rollback (already handled by SI-1 `try_auto_rollback`).
- Proactive KB enrichment (SI-3).
- Auto-approve for `schedule_override` (too risky; always goes to owner).
- Cross-bot learning (SI-4).

---

## 3. Architecture

### 3.1 Flow

```
client question
      │
      ▼
detect.py ──(enriched GapProposal)──▶ create_or_bump_proposal
                                          │  save_decision(AiDecision, status=pending,
                                          │    escalated_to=godfather)
                                          ▼
                                   autoapprove.evaluate_and_autoapply(bot_id, decision_id)
                                          │
                 ┌────────────────────────┴─────────────────────────┐
                 │ eligible (all guardrails pass)                   │ not eligible
                 ▼                                                   ▼
          apply_proposal(bot_id, decision)                    remains pending
          status='applied'                                     escalated_to='godfather'
          reviewed_by='auto'                                   → weekly_review → owner (manual)
          human_override=False
          AiDecisionLog(actor='auto')
          executed_at set
          (never reaches weekly_review)
```

### 3.2 Component Responsibilities

#### `src/father/selfimprove/detect.py` (enhanced)
Extract maximum fields **from the client's question only**:
- `service`: `name`; optionally `price` and `duration_minutes` if present in text (e.g. "koliko košta šišanje 1500 30min").
- `location`: `address`.
- `kb_answer`: `question` + `answer` (answer may come from the question/template context, never fabricated).
- `schedule_override`: unchanged (never auto-applied).

A proposal whose required fields are not fully extracted is **incomplete** → goes to the owner via the normal flow.

#### `src/father/selfimprove/autoapprove.py` (new)
`async def evaluate_and_autoapply(bot_id: str, decision_id: int, db_cfg) -> bool`

Returns `True` when the proposal was auto-applied, `False` otherwise.

> **Amandman (gap-review):** `decision` dict za `apply_proposal` se **učitava iz baze po `decision_id`** i rekonstruiše (isti obrazac kao `proposal_callbacks._load_decision`: `{"id", "details", "solution", "status", "source_bot_id"}`), jer `create_or_bump_proposal` raspolaže samo `GapProposal` + `decision_id`, a ne dict-om u formatu kojeg `apply_proposal` očekuje. Ovo drži jedinstven izvor istine (AiDecision).

Guardrail checks (all must pass):

1. **Gap type eligible**: `details.gap_type in {"service", "location", "kb_answer"}` (never `schedule_override`).
2. **Master switch**: `SELFIMPROVE_AUTO_APPROVE == "true"` (default `false`).
3. **Complete**: all required fields for the gap type present.
4. **Valid**: field validation (numeric positivity etc., same rules as `analyst._validate_content_gap` → verdict `recommended`).
5. **Daily cap**: fewer than `AUTO_APPROVE_DAILY_CAP` (default 3) auto-applications **today, globally** (count `AiDecisionLog` rows with `event_type='applied'` and `actor='auto'` since start-of-day, across all bots).
6. **Cooldown**: no auto-applied decision has `outcome_status='worsened'` (otherwise pause for `AUTO_APPROVE_COOLDOWN_DAYS`).

On success:
- Load the `AiDecision` row (reconstructed dict as above) and call `apply_proposal(bot_id, decision)`.
- After `apply_proposal` succeeds, explicitly set the auto markers — **do not rely on `apply_proposal`'s internal `_record_applied`**, which sets `status='applied'` and writes `AiDecisionLog(actor='agent')` but does **not** set `reviewed_by`/`human_override`/`executed_at`:
  - `AiDecision.status='applied'`
  - `AiDecision.reviewed_by='auto'`
  - `AiDecision.human_override=False`
  - `AiDecision.executed_at=now`
  - `AiDecisionLog(decision_id, event_type='applied', actor='auto', previous_status='pending', new_status='applied')`
- Because `_record_applied` already flips `status='applied'` and the `actor='agent'` log row is redundant, the autoapprove path should additionally write the `actor='auto'` audit row (and may leave the `agent` row; the `reviewed_by='auto'` + `actor='auto'` markers are authoritative). All attribute writes happen in one transaction where practical.

> **Amandman (gap-review, SI-1 koherentnost):** `executed_at` se **nikad ne postavlja** u postojećem produkcijskom kodu (`_record_applied` i `update_decision_status` ga ne diraju), a SI-1 `get_decisions_ready_for_measurement` traži `executed_at IS NOT NULL` — latentni gap SI-1 (manualne aplikacije se ne bi merile). SI-2 **mora** postaviti `executed_at=now` (već je postavljeno gore) da bi SI-1 merila auto-applied. Pre-egzistirajući gap za manualni tok (SI-1 follow-up; postaviti `executed_at` u `update_decision_status`/`_record_applied`) — bilježi se u backlog.

#### `src/father/selfimprove/proposals.py` (hook)
In `create_or_bump_proposal`, after `save_decision` returns a `decision_id` for a newly created decision, call `evaluate_and_autoapply(bot_id, decision_id)`. If it returns `True`, do **not** leave it escalated for owner review. The decision's `status='applied'` means `get_pending_escalations` (which filters `status='pending'`) automatically skips it.

---

## 4. Data & Audit

### 4.1 Status marking (auto-applied)
- `AiDecision.status = 'applied'`
- `AiDecision.reviewed_by = 'auto'`
- `AiDecision.human_override = False`
- `AiDecision.executed_at = <now>`
- `AiDecisionLog(decision_id=..., event_type='applied', actor='auto', new_status='applied', previous_status='pending')`

Distinguishing auto vs manual applications is done via `reviewed_by='auto'` (and the `actor='auto'` audit log); `status='applied'` stays uniform so SI-1 OutcomeTracker and downstream consumers (PP2: reports, metrics) treat auto and manual identically.

### 4.2 Proposed default: hidden `reviewed_by = auto`
Manual applications keep `reviewed_by='owner'` (current behaviour). This is the **only** marker that separates the two paths for reporting/cooldown queries, alongside `AiDecisionLog.actor='auto'`.

---

## 5. Configuration (env vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `SELFIMPROVE_AUTO_APPROVE` | `false` | Master switch; `true` enables auto-approve |
| `AUTO_APPROVE_DAILY_CAP` | `3` | Max auto-applications/day globally |
| `AUTO_APPROVE_COOLDOWN_DAYS` | `7` | Pause auto-approve for N days after any auto-applied `worsened` outcome |

---

## 6. Integration Points

### 6.1 `get_pending_escalations` / weekly_review
Filters on `status='pending'`. Auto-applied decisions have `status='applied'` → **automatically excluded** from owner review. No change required there.

### 6.2 Async visibility (owner)
- Auto-applications appear in the Godfather daily/monthly report alongside manual ones (uniform `status='applied'`), with `reviewed_by='auto'` available for breakdown.
- Filterable list in the decisions view that can surface `reviewed_by='auto'` rows.
- **No** per-proposal push notification to the owner.
- The owner can still remove/undo an auto-applied item via the existing tooling (manual removal path).

### 6.3 SI-1 OutcomeTracker
Because auto-applied decisions have `status='applied'` + `executed_at`, `get_decisions_ready_for_measurement` and `measure_outcome` treat them identically to manual applications. `outcome_status` driven by SI-1 feeds the SI-2 cooldown check.

---

## 7. Error Handling & Failure Modes

- **Missing `decision_id`**: if `create_or_bump_proposal` hits the dedup race (returns `None`), auto-approve is skipped (the existing bump path already handled). No double-apply.
- **`apply_proposal` failure**: returns `(False, msg)` → decision stays `pending`/escalated to owner. Log the reason; do not leave partial state. (Same semantics as a failed manual apply.)
- **Concurrent creation**: the partial-unique `gap_key` pending index (existing) prevents duplicate pending proposals; auto-approve runs on the winner. `AiDecisionLog` uniquely records each application.
- **Cooldown query failures**: fail closed — if the cooldown check cannot run, do not auto-approve (treat as not eligible).

---

## 8. Testing Strategy

### Unit tests (`tests/unit/`)
- `evaluate_and_autoapply` guardrails in isolation (mock DB for daily count / cooldown query):
  - gap type eligibility (schedule_override never auto)
  - master switch off → never auto
  - incomplete proposal → not auto
  - invalid fields (e.g. price ≤ 0) → not auto
  - daily cap reached → not auto
  - cooldown (existing `worsened` auto-applied) → not auto
  - all guardrails pass → auto (calls `apply_proposal`, writes audit, sets status)
- `detect.py` enriched field extraction:
  - service price/duration parsed from question text
  - location address extracted
  - kb_answer question+answer
  - incomplete cases → proposal marked incomplete (goes to owner)

### Async-DB tests (pattern from `tests/unit/test_selfimprove_proposals.py`)
- Inline sqlite, local `sm`/`db_cfg` fixtures:
  - full auto-approve path writes to child DB (Service/Location/KnowledgeBase) and audit log, sets `status='applied'`
  - non-eligible proposal remains `pending` + `escalated_to='godfather'`
  - daily cap counting is global (across bots)
  - cooldown triggers pause
- Regression: existing manual-approve flow unchanged when switch is off.
- **Fixture note (from gap-review):** because `autoapprove` is invoked from `create_or_bump_proposal`, existing fixtures that patch `get_sessionmaker` in the `proposals` module must **also** patch `autoapprove`'s `get_sessionmaker` (and stub `apply_proposal`/`child_session`) to the local in-memory sessionmaker for the async-DB tests. `test_creates_new_proposal` stays green unchanged (switch is off and its proposal is incomplete → stays `pending`).

### Coverage
- Suite-wide `fail-under=90`; ruff clean; full suite green (current baseline ~2385 passed, 92%+).

---

## 9. Rollout / Migration

No DB schema migration is required for SI-2 itself — it reuses the existing `AiDecision`/`AiDecisionLog` columns (`reviewed_by`, `human_override`, `executed_at`, `status`). Ship behind the `SELFIMPROVE_AUTO_APPROVE` master switch (default off) so behaviour is unchanged until explicitly enabled.

---

## 10. Dependencies & Risks

| Item | Risk | Mitigation |
|------|------|------------|
| `detect.py` extraction | Client questions may not contain price/duration → few complete proposals | Only auto-approve when fully extracted; incomplete still handled by owner |
| Field validation | Numeric fields malformed in proposal | Same validation rule as analyst; auto-approve only on verdict `recommended` |
| Cooldown accuracy | False "worsened" due to small samples | Reuses SI-1 `outcome_status`; cooldown is conservative (fail closed) |
| Owner trust | Owner unaware of auto changes | Async report + filterable list + explicit switch; no push spam |

---

## 11. Approval Gate

> **Spec written and committed to `docs/superpowers/specs/2026-08-28-si2-autoapprove-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**
