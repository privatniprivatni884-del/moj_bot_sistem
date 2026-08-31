# SI-1 Per-Bot Cost Amendment — Design Spec

**Status:** Draft (pending approval)
**Date:** 2026-08-31
**Author:** opencode
**Amends:** `docs/superpowers/specs/2026-08-30-si1-outcometracker-completion-design.md` (Approved)
**Related:** SI-1 backlog item, SI-5 A/B Testing (done)

---

## 0. Purpose of This Document

This document is a **targeted amendment** to the approved SI-1 OutcomeTracker
completion design. It reintroduces the **per-bot cost** surface that the original
design specified, and documents the **one necessary schema change** that the
original design closed as "Zero schema changes".

It supersedes the shipped global-only cost overview (`/api/cost/overview`) for the
cost tab, while **keeping** that global overview as a system-level control.

---

## 1. Connection to the Governing Design (obavezno — must-read)

Per house rule, every decision below references its source in the governing design
or existing architecture. If a decision contradicts the original spec, it is called
out explicitly as an **amendment**.

| # | Decision | Source / Rationale |
|---|----------|--------------------|
| D1 | Cost is per-bot (`/api/outcomes/{bot_id}/cost-summary`) | Original spec §2 Goal "Cost Summary API" (line 33) and §3.3 endpoint table (line 74): per-bot cost-summary joining outcomes + AiCostLog per window. |
| D2 | `/api/outcomes/{bot_id}/cost-summary` is the endpoint name | Original spec §3.3 line 74. Matches `/api/outcomes/{bot_id}/trending|measurements` family already shipped. |
| D3 | Cost joins measurements + AiCostLog on `bot_id` + window | Original spec §4.1 `get_cost_summary` CTE approach (lines 106-113): costs aggregated by `bot_id`, `DATE(created_at)` joined to measurements on bot + window (approximate). |
| D4 | **AMENDMENT:** add nullable `bot_id` to `AiCostLog` | Original spec §2 line 38 closed "Zero schema changes". That is **impossible** for per-bot cost because `AiCostLog` currently has no `bot_id` and no `decision_id` linking it to a bot. This is the **single** schema change; explicitly reopens the closed item. |
| D5 | Legacy rows keep `bot_id = NULL` (no backfill) | No `decision_id` on `AiCostLog` to retroactively join to `AiDecision.bot_id` (father.py AiCostLog has only experiment_id/variant_id). Backfill would be lossy. |
| D6 | System cost (grand_grandfather weekly review) stays `NULL` = system-level | `grand_grandfather.py` reviews all bots' decisions in one call; cannot be attributed to a single bot. Matches original spec §9 "Deferred" spirit + keeps ledger truthful. |
| D7 | Global overview is retained beside per-bot | Shipped in SI-1 Task 3 (`get_cost_overview`). Kept as system control; not the primary cost surface. |
| D8 | Attribute `bot_id` at write sites where derivable | `AiDecision` rows carry `bot_id` (father.py:31); escalations derive from them (db.py `get_pending_escalations`); fallback is per-bot. |

---

## 2. Context & Problem

Original design (line 33) already calls for per-bot cost summary. SI-1's shipped
implementation could not deliver it because `AiCostLog` lacks `bot_id`. Now the
system is scaling to ~1000 bots, so per-bot cost visibility is the primary need:
operators must attribute LLM cost to each bot, and see which bot costs what and
how that relates to measured outcome improvements.

Net effect:
- Restore the per-bot cost-summary contract from the original design.
- Add `bot_id` to `AiCostLog` (nullable) so future logs are attributable.
- Keep system-level cost separate and explicit.

---

## 3. Goals

| Goal | Success Criteria |
|------|------------------|
| Per-bot Cost Summary API | `GET /api/outcomes/{bot_id}/cost-summary` returns `[{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]` per original spec §3.3 (line 74) row shape |
| Attributable cost writes | New `AiCostLog` rows for bot-scoped calls (fallback, strategist, analyst, godfather ai route) carry `bot_id` |
| System cost isolated | `grand_grandfather` weekly review rows keep `bot_id = NULL`, shown separately as system cost |
| Dashboard per-bot tab | Cost tab on `/dashboard/outcomes/{bot_id}` shows this bot's cost + system cost |
| Global overview retained | `/api/cost/overview` still works (system control) |
| Migration present | Alembic migration adds nullable `bot_id` to father `ai_cost_log`; `test_schema_alignment` passes for this column |

---

## 4. Architecture

### 4.1 Data Layer (schema change — D4)

`src/models/father.py` — `AiCostLog`:

```python
bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
```

New Alembic revision adds the column to father `ai_cost_log` (SQLite-safe
`batch_alter_table`, mirroring `c2d3e4f5a6b7` pattern but on the **singular**
`ai_cost_log` table that the model/create_all actually produce).

### 4.2 Write sites (D8 attribute where derivable)

| Call site | bot_id source | Change |
|-----------|---------------|--------|
| `CostTracker.log_call(...)` | new optional param | add `bot_id: str \| None = None`, set on `AiCostLog` |
| `strategist_crew.analyze_escalation(escalation, ...)` | add `bot_id` param | pass into `log_call` |
| `analyst.run_analysis(escalation, ...)` | add `bot_id` param | pass into `log_call` |
| `weekly_review.godfather_ai_loop` | `escalation["bot_id"]` | pass bot_id into strategist/analyst |
| `crews/godfather/db.get_pending_escalations` | `AiDecision.bot_id` | add `bot_id` to returned dict |
| `father/routes/fallback._log_cost(session, ...)` | per-bot context | add `bot_id` param |
| `grand_grandfather.run_weekly_review` | — (multi-bot) | unchanged; row keeps `bot_id = NULL` (D6) |

### 4.3 Aggregation layer (`metrics.py`)

```python
async def get_cost_summary(bot_id: str, days: int = 30,
                           windows: list[int] = None,
                           db_cfg: DatabaseConfig = None) -> list[dict]:
    """Per-bot cost, per original spec §4.1 (lines 106-113).
    CTE of costs grouped by bot_id, DATE(created_at); CTE of OutcomeMeasurement
    for this bot by window; join on bot_id + window. Return one row per
    (window_days, outcome_status)."""
    # returns [{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]
```

`get_cost_overview` (already shipped) is extended to also return a
`system_cost` breakdown for rows with `bot_id IS NULL`, distinguishing
bot-scoped vs system-scoped spend.

### 4.4 API layer (`outcomes.py`)

| Endpoint | Response | CSV |
|----------|----------|-----|
| `GET /api/outcomes/{bot_id}/cost-summary` | `[{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]` | ✅ |

Reuses `_maybe_csv` (shipped).

### 4.5 Dashboard (`outcomes_dashboard.py` + cost partial)

`outcomes_cost_partial.html` renders:
- This bot's cost-summary table (per window × outcome status) + bar chart.
- System cost line (global overview + `system_cost`).
- CSV export button.

---

## 5. Error Handling

| Scenario | Handling |
|----------|----------|
| No cost rows for bot | Empty array, UI "Nema podataka" |
| No measurement rows for window | `null` outcome counts, UI "N/A" |
| bot_id NULL (system) | Excluded from per-bot, grouped in `system_cost` |

---

## 6. Security

- Same `@require_auth` / `@require_web_session` as the rest of SI-1. No new perms.

---

## 7. Configuration

No new env vars. Reuses `GET /api/outcomes/{bot_id}/cost-summary?days=30&format=csv`.

---

## 8. Tests

| File | Coverage |
|------|----------|
| `tests/unit/test_metrics.py` | `get_cost_summary`; `get_cost_overview` system-cost split |
| `tests/unit/test_outcomes_route.py` | `/api/outcomes/{bot_id}/cost-summary` JSON + CSV |
| `tests/unit/test_outcomes_dashboard.py` | cost partial renders per-bot + system |
| `tests/unit/test_schema_alignment.py` | father `ai_cost_log` has `bot_id` after migration (already asserts model cols exist) |
| cost_tracker/strategist/analyst | `bot_id` propagated into `AiCostLog` |

---

## 9. Deferred / Out of Scope

- Backfill of legacy cost rows (D5) — lossy, not done.
- Per-decision cost attribution (would require `decision_id` on `AiCostLog`) — future.
- Cost-allocation of multi-bot/system calls across bots — deliberately not done (D6).

---

## 10. References

- Governing design: `docs/superpowers/specs/2026-08-30-si1-outcometracker-completion-design.md`
- Shipped SI-1 completion plan: `docs/superpowers/plans/2026-08-30-si1-outcometracker-completion.md`
- Model: `src/models/father.py` (`AiCostLog` :195, `OutcomeMeasurement` :267, `AiDecision` :162)
- Cost writers: `src/crews/godfather/cost_tracker.py`, `src/crews/godfather/db.py`, `src/father/routes/fallback.py`
- Migration pattern: `alembic/versions/c2d3e4f5a6b7_add_abtest_decision_cost_columns.py`
