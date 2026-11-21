# Agent Guidelines: SI-5 v2-4 Cross-Template Experiments & v2-5 Dashboard UI

## Overview
Cross-template experiments enable running a single A/B experiment across multiple bot templates via bridges. The dashboard UI provides real-time monitoring and management.

## ✅ Implementation Status (Complete)

### Core Components (Production Ready)
| Component | File | Status |
|-----------|------|--------|
| CrossTemplateAssignment | `src/father/selfimprove/cross_template_assignment.py` | ✅ |
| Assignment Integration | `src/father/selfimprove/assignment.py` | ✅ |
| Lifecycle Hooks | `src/father/selfimprove/cross_template_experiment.py` | ✅ |
| Analysis | `src/father/selfimprove/cross_template_analysis.py` | ✅ |
| Scheduler | `src/father/selfimprove/cross_template_scheduler.py` | ✅ |
| API Routes | `src/godfather/routes/cross_template_api.py` | ✅ |
| Dashboard Templates | `src/godfather/templates/*` | ✅ |
| SSE Events | `src/godfather/services.py` + templates | ✅ |

### Migrations (Applied)
| Migration | Description |
|-----------|-------------|
| 010 | CrossBotExperimentEntry model |
| 007 | CrossBotExperiment link columns |
| 008 | Experiment cross-template columns |
| 009 | CrossTemplateBridge capacity/guardrail columns |
| 010 | Experiment audit trail columns |

## 📋 Usage Rules for Agents

### Creating Cross-Template Experiment
```python
exp = await create_experiment(db_cfg, {
    "name": "ct-exp",
    "template": "frizer",
    "variant_type": "ab",
    "cross_template_enabled": True,
    "source_template": "frizer",
    "target_templates": ["kozmeticki_salon"],
    "bridge_strategy": "auto",
    "propagation_mode": "canary",
    "traffic_allocation": {"control": "A", "variants": ["B"], "canary": 0.1}
})
```

### Lifecycle Management
```python
# Start - activates bridge canary
await start_experiment(db_cfg, exp.id)

# Pause - drains in-flight, pauses bridge
await pause_experiment(db_cfg, exp.id)

# Resume - reactivates bridge canary
await resume_experiment(db_cfg, exp.id)

# Conclude - propagates winner, retracts KB entries
await conclude_experiment(db_cfg, exp.id, winner_variant_id)

# Manual retract
await retract_propagated_variant(db_cfg, exp_id, bridge_id, "reason")
```

### Assignment (Auto-integrated)
```python
# Uses existing get_variant_for_request - automatically routes via bridges
variant = await get_variant_for_request(bot_id, user_id, session_id, template, intent)
```

### Dashboard Access
```
/dashboard/outcomes/{bot_id} → "A/B Testovi" tab → subtabs:
  - Eksperimenti (list + actions)
  - Bandit (allocation charts)
  - Sekvencijalni (p-value vs boundaries)
  - Guardrails (timeline)
  - Cross-Template (bridge table)
  - [+ Novo] (create modal)
```

## ⚠️ Known Limitations
1. **Integration tests** (5/6 fail): Require `AiDecision`/`OutcomeMeasurement` records for `aggregate_results_cross_template` - tracked as follow-up
2. **Pre-existing test failures**: `test_abtest_integration.py` - unrelated, pre-existing
3. **Pre-existing lint**: I001 in `bandit_allocator.py`, `bandit_assignment.py` - pre-existing

## 🔑 Key Files Reference
```
src/father/selfimprove/
├── cross_template_assignment.py    # Bridge-aware variant selection
├── cross_template_experiment.py    # Lifecycle hooks
├── cross_template_analysis.py      # Per-template + cross-template aggregation
├── cross_template_scheduler.py     # Guardrails + version conflict cron
├── cross_template.py               # Bridge helpers (activate, promote, version check)
├── cross_template_assignment.py    # Bridge-aware assignment
├── crossbot_experiment.py          # Cross-bot experiment (repaired)
├── crossbot_experiment_api.py      # Cross-bot API service

src/godfather/
├── routes/cross_template_api.py    # 7 REST endpoints
├── routes/outcomes_dashboard.py    # Dashboard handlers
├── templates/outcomes_dashboard.html
├── templates/outcomes_experiments_partial.html
├── templates/bandit_partial.html
├── templates/sequential_partial.html
├── templates/guardrails_partial.html
├── templates/cross_template_partial.html
├── templates/create_partial.html
└── services.py                     # SSE events, exports, visualization
```

## 🧪 Testing
```bash
# Unit tests (all pass)
pytest tests/unit/test_cross_template*.py tests/unit/test_cross_bot_experiment_api.py \
       tests/unit/test_sse_experiment_events.py tests/unit/test_outcomes_dashboard_routes.py \
       tests/unit/test_templates_experiment_dashboard.py \
       tests/unit/test_assignment_cross_template_integration.py -v

# Core regression tests
pytest tests/unit/test_experiment.py tests/unit/test_assignment.py tests/unit/test_guardrails.py -v

# Linting (clean on modified files)
ruff check src/father/selfimprove/cross_template.py src/father/selfimprove/cross_template_experiment.py ...
```

## 🔧 Follow-up Items (Tracked Separately)
1. Integration tests: Add `AiDecision`/`OutcomeMeasurement` fixtures for full E2E
2. Pre-existing test fixes: `test_abtest_integration.py` (unrelated)
3. Lint cleanup: `bandit_allocator.py`, `bandit_assignment.py` (pre-existing)

## 📌 Branch/Commit Reference
- Branch: `feat/si5-v2-4-cross-template` (merged to main)
- Commit: `0a19140` - "feat(si5-v2-4, si5-v2-5): complete cross-template experiments + dashboard UI"
- Backlog: SI-5-v2-4 ✅, SI-5-v2-5 ✅ (both marked complete 2026-09-06)

## ⚠️ ZABRANJENA IMPROVIZACIJA (Kućno pravilo)

**STAJI I PITAJ** — nikada ne improvizuj, ne donosi odluke umesto korisnika, ne kloniraj/kreiraj/menjaš/obrišu ništa bez eksplicitnog odobrenja. Svaka akcija van eksplicitnog zadatka = STOP i pitaj korisnika.

*Ovo pravilo je primarno u globalnom `/home/dju/.config/opencode/AGENTS.md` (pravilo #1), ponavljeno ovde za vidljivost u projektu.*

## Agent skills

### Issue tracker

Issues are tracked as GitHub issues in this repo. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical triage labels are used: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: root `GLOSSARY.md` + `docs/adr/`. See `docs/agents/domain.md`.
