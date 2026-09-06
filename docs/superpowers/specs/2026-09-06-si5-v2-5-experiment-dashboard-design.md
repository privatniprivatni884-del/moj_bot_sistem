# SI-5-v2-5: Experiment Dashboard UI (Godfather Extension)

**Status**: Draft → For Review
**Created**: 2026-09-06
**Related**: SI-5 v2 (A/B Testing), SI-5 v2-3 (Cohorts), SI-5 v2-4 (Cross-Template)
**Prerequisites**: Godfather dashboard (`/dashboard/outcomes/{bot_id}`) exists with Experiments tab

---

## 1. Overview & Goals

### Problem
The Godfather dashboard at `/dashboard/outcomes/{bot_id}` has an "A/B Testovi" tab showing basic variant comparison tables. Missing:
- Bandit allocation visualization (alpha/beta, allocation probability over time)
- Sequential test early-stop indicators
- Guardrail auto-pause history
- Cross-template experiment results (v2-4)
- Experiment management UI (create/start/pause/conclude)
- Real-time updates, audit trail, export

### Goal
Extend the existing Godfather outcomes dashboard with experiment management + advanced visualizations, reusing the Jinja2/HTMX/Chart.js patterns.

### Success Criteria
| Metric | Target |
|--------|---------|
| Experiment CRUD from dashboard | < 3 clicks create → start |
| Chart latency (SSE) | < 500ms update |
| Audit trail completeness | 100% actions logged |
| Export availability | CSV for all tables/charts |

---

## 2. Scope

### In Scope (this design)
- **Experiments tab**: Full CRUD (create modal, start/pause/conclude actions), bandit/sequential/guardrails sub-tabs
- **Cross-Template section**: Separate section with bridge visualization + propagation status
- **Charts**: Chart.js line/area for bandit allocation, sequential boundaries, guardrail timeline
- **Real-time**: SSE for bandit/sequential/guardrails tabs
- **Audit trail**: `created_by`, `started_by`, `paused_by`, `concluded_by` columns on experiments
- **Export**: CSV for experiment list, variant results, bandit/sequential/guardrail history
- **Auth**: Reuse existing `require_web_session` (BOT_MASTER_KEY cookie)

### Out of Scope (v2+)
- Cohort drill-down tab (separate design)
- Experiment comparison across multiple experiments
- Rollback UI (one-click restore)
- Visual dashboard project (Grafana/Metabase)

---

## 3. Architecture & Data Flow

```
┌─────────────┐    ┌──────────────────────┐    ┌─────────────────────────┐
│ Browser     │───▶│ aiohttp (Godfather)  │───▶│ PostgreSQL (Father)     │
│ (Jinja2/    │    │ routes/outcomes_     │    │ f_experiments           │
│ HTMX/Chart) │    │ dashboard.py         │    │ f_experiment_variants   │
└─────────────┘    │ services.py          │    │ f_experiment_results    │
                   │ metrics.py           │    │ f_bandit_state          │
                   └──────────┬───────────┘    │ f_bandit_allocation_log │
                              │              │ f_cross_template_bridge │
                              ▼              │ f_cross_bot_experiment  │
                     ┌──────────────────┐    │ f_cross_bot_kb_entry    │
                     │ Father selfimprove│    │ f_cohort_health       │
                     │ analysis.py       │    └───────────────────────┘
                     │ bandit_state.py   │
                     │ sequential_test.py│
                     │ cross_template_*  │
                     └──────────────────┘

HTMX partials:
  /dashboard/outcomes/{bot_id}/experiments      → experiments_partial.html (extended)
  /dashboard/outcomes/{bot_id}/bandit           → bandit_partial.html (NEW)
  /dashboard/outcomes/{bot_id}/sequential       → sequential_partial.html (NEW)
  /dashboard/outcomes/{bot_id}/guardrails       → guardrails_partial.html (NEW)
  /dashboard/outcomes/{bot_id}/cross-template   → cross_template_partial.html (NEW)
  /dashboard/experiments/create                 → create_partial.html (NEW modal)

API Endpoints (new):
| Endpoint                                          | Purpose |
|---------------------------------------------------|---------|
| `GET /dashboard/outcomes/{bot_id}/bandit`         | Bandit allocation chart data |
| `GET /dashboard/outcomes/{bot_id}/sequential`     | Sequential test boundaries |
| `GET /dashboard/outcomes/{bot_id}/guardrails`     | Guardrail history |
| `GET /dashboard/outcomes/{bot_id}/cross-template` | Cross-template results |
| `GET /dashboard/outcomes/{bot_id}/export/{type}`  | CSV export (experiments/variants/bandit/sequential/guardrails) |
| `POST /dashboard/experiments/create`              | Create experiment (form) |
| `POST /dashboard/experiments/{id}/start`          | Start experiment |
| `POST /dashboard/experiments/{id}/pause`          | Pause experiment |
| `POST /dashboard/experiments/{id}/conclude`       | Conclude experiment |
| `GET /dashboard/outcomes/{bot_id}/stream`         | SSE for real-time charts (existing pattern) |
```

---

## 4. Component Responsibilities

| File | New Responsibilities |
|------|---------------------|
| `src/godfather/routes/outcomes_dashboard.py` | Add 8 new route handlers (bandit, sequential, guardrails, cross-template, create, actions, export, SSE) |
| `src/godfather/services.py` | Add `get_bandit_visualization()`, `get_sequential_visualization()`, `get_guardrail_history()`, `get_cross_template_results()`, `create_experiment_web()`, experiment action helpers, export helpers |
| `src/father/selfimprove/metrics.py` | Add `get_bandit_allocation_history()`, `get_sequential_test_history()`, `get_guardrail_events()`, `get_cross_template_results()` |
| `src/father/selfimprove/bandit_state.py` | Add allocation log queries |
| `src/father/selfimprove/sequential_test.py` | Add history query |
| `src/father/selfimprove/analysis.py` | Add cross-template aggregation |
| `src/godfather/templates/outcomes_experiments_partial.html` | Add tabs for Bandit/Sequential/Guardrails/Cross-Template + Create button |
| `src/godfather/templates/` | 5 new partials (bandit, sequential, guardrails, cross-template, create modal) |

---

## 5. UI/UX — Tab Structure for `/dashboard/outcomes/{bot_id}`

```
┌─────────────────────────────────────────────────────────────────┐
│ Outcome Dashboard — bot_123                                     │
├─────────────────────────────────────────────────────────────────┤
│ Pregled  │  Trendovi  │  Troškovi  │  A/B Testovi  ▼           │
│          │            │            │  Eksperimenti  │ Bandit   │
│          │            │            │  Sekvencijalni │ Guardrails│
│          │            │            │  Cross-Template          │
├─────────────────────────────────────────────────────────────────┤
│  A/B Testovi (default tab)                                      │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ [+ Novo]  Filter: [Status ▼] [Template ▼]               │   │
│  ├─────────────────────────────────────────────────────────┤   │
│  │ #1  price_test      running  prompt  [Start][Pause][Conclude] │   │
│  │    Varijante: A(control) B(treatment)  [Detalji ▼]      │   │
│  ├─────────────────────────────────────────────────────────┤   │
│  │ 🔗 #5  cross_template  running  prompt  [Start][Pause]  │   │
│  │    Bridge: tpl_a → tpl_b (canary 10%)  [Bridge ▼]       │   │
│  │    Target: tpl_b  [Propagacija ▼]                       │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                  │
│  Bandit tab:     Stacked area chart (allocation % over time)   │
│  Sequential tab: Line chart (p-value vs boundary)              │
│  Guardrails tab: Timeline with pause events                    │
│  Cross-Template: Table with bridge visualization               │
└─────────────────────────────────────────────────────────────────┘
```

**Create Experiment Modal** (HTMX + Alpine.js):
```
┌────────────────────────────────────────────────────────────┐
│ [×]  Kreiraj A/B Eksperiment                    [Otkaži]  │
├────────────────────────────────────────────────────────────┤
│ Naziv: [____________________]  Template: [frizer ▼]       │
│ Opis: [____________________________________________]       │
│ Tip varijante: [prompt ▼]  | [workflow] [model]           │
│ Holdout %: [5]  Traffic allocation: {"control":50,"v_a":50}│
│ ────────────────────────────────────────────────────────── │
│ Varijante (min 1 kontrola):                                 │
│ [+ Dodaj varijantu]  [Kontrola] [Naziv] [Weight] [Config]   │
│ ────────────────────────────────────────────────────────── │
│ Bandit: [ ] Enabled  Tip: [thompson_binary ▼]  Config {...}│
│ Sekvencijalno: [ ] Enabled  Metod: [pocock ▼]  α=0.05      │
│ Guardrails: [ ] Enabled  Cost max: [100]  p-threshold:0.05  │
│ ────────────────────────────────────────────────────────── │
│ Cross-template: [ ] Enabled  Source: [tpl_a]  Targets: [+]  │
│ Bridge strategija: [auto ▼]  Propagacija: [canary ▼]       │
│ ────────────────────────────────────────────────────────── │
│ [Kreiraj draft]  [Kreiraj i startuj]                        │
└────────────────────────────────────────────────────────────┘
```

---

## 6. Data Models — API Response Shapes

**Bandit Visualization:**
```json
{
  "experiment_id": 1,
  "variants": [
    {"variant_id": 1, "name": "control", "allocations": [
      {"date": "2026-09-01", "probability": 0.5, "alpha": 10.2, "beta": 8.1},
      {"date": "2026-09-02", "probability": 0.52, "alpha": 11.0, "beta": 7.8}
    ]}
  ]
}
```

**Sequential Test:**
```json
{
  "experiment_id": 1,
  "looks": [
    {"look": 1, "date": "2026-09-01", "variant": "treatment", "p_value": 0.12, "upper_bound": 0.025, "lower_bound": -0.025, "stopped": false},
    {"look": 2, "date": "2026-09-02", "variant": "treatment", "p_value": 0.008, "upper_bound": 0.022, "lower_bound": -0.022, "stopped": true}
  ]
}
```

**Guardrail History:**
```json
{
  "experiment_id": 1,
  "events": [
    {"timestamp": "2026-09-01T10:00:00Z", "type": "cost_threshold", "triggered": true, "value": 125.0, "threshold": 100.0, "action": "paused"},
    {"timestamp": "2026-09-02T14:00:00Z", "type": "outcome_worsened", "triggered": false, "value": 0.03, "threshold": 0.05}
  ]
}
```

**Cross-Template:**
```json
{
  "experiment_id": 5,
  "source_template": "frizer",
  "bridges": [
    {
      "bridge_id": 3,
      "target_template": "kozmeticki_salon",
      "similarity_score": 0.92,
      "status": "canary",
      "canary_percentage": 0.1,
      "propagated_variants": ["treatment"],
      "propagation_active": true
    }
  ]
}
```

**Export CSV (experiments):**
```csv
id,name,status,variant_type,template,holdout_percentage,created_by,started_by,started_at,paused_by,paused_at,concluded_by,concluded_at
1,price_test,running,prompt,frizer,0.05,user1,user1,2026-09-01T10:00:00Z,,,
```

---

## 7. Database Migrations

### Migration 1: Audit trail columns on `f_experiments`
```sql
ALTER TABLE f_experiments ADD COLUMN created_by VARCHAR(50);
ALTER TABLE f_experiments ADD COLUMN started_by VARCHAR(50);
ALTER TABLE f_experiments ADD COLUMN started_at TIMESTAMPTZ;
ALTER TABLE f_experiments ADD COLUMN paused_by VARCHAR(50);
ALTER TABLE f_experiments ADD COLUMN paused_at TIMESTAMPTZ;
ALTER TABLE f_experiments ADD COLUMN concluded_by VARCHAR(50);
ALTER TABLE f_experiments ADD COLUMN concluded_at TIMESTAMPTZ;
```

---

## 8. Real-time (SSE) Implementation

**Existing pattern** in `dashboard.html`:
```javascript
const eventSource = new EventSource("/dashboard/stream");
eventSource.onmessage = function(event) {
    const data = JSON.parse(event.data);
    updateDashboard(data);
};
```

**New SSE events** for experiment tabs:
| Event Type | Payload |
|------------|---------|
| `bandit_update` | `{experiment_id, variant_id, probability, alpha, beta}` |
| `sequential_update` | `{experiment_id, look, variant, p_value, upper_bound, lower_bound, stopped}` |
| `guardrail_event` | `{experiment_id, type, triggered, value, threshold, action}` |

**Implementation:** Extend existing `/dashboard/stream` in `services.py` to also emit experiment events when `get_experiment_context()` detects changes.

---

## 9. Error Handling & Security

| Aspect | Approach |
|--------|----------|
| Auth | Reuse existing `require_web_session` (BOT_MASTER_KEY cookie) |
| Validation | Server-side (dict validation in service layer) + client-side HTMX/Alpine |
| Errors | Return partial with error message; log to existing logger |
| CSRF | HTMX handles via header check (`HX-Request`) |
| Rate limit | Not needed (admin-only, low frequency) |

---

## 10. Testing Strategy

| Test Type | Coverage |
|-----------|----------|
| Unit (metrics.py) | `get_bandit_allocation_history`, `get_sequential_visualization`, `get_guardrail_events`, `get_cross_template_results` |
| Unit (services.py) | `create_experiment_web`, experiment action helpers, export helpers |
| Integration (routes) | HTMX partial rendering, form submission, action endpoints, CSV export |
| Snapshot | Chart JSON outputs for bandit/sequential/guardrails |
| E2E | Create → start → pause → conclude flow via web UI |

---

## 11. Implementation Phases

| Phase | Tasks |
|-------|-------|
| **1. Migrations** | Add audit trail columns to `f_experiments` |
| **2. Metrics** | Add `get_bandit_allocation_history()`, `get_sequential_test_history()`, `get_guardrail_events()`, `get_cross_template_results()` |
| **3. Services** | Add visualization helpers, `create_experiment_web()`, action helpers, export helpers |
| **4. Routes** | Add 8 new route handlers + SSE events |
| **5. Templates** | 5 new partials (bandit, sequential, guardrails, cross-template, create modal) + extend experiments_partial |
| **6. SSE** | Extend existing stream with experiment events |
| **7. Tests** | Unit + integration + E2E |

---

**Design complete. Ready for spec review → implementation plan.**
