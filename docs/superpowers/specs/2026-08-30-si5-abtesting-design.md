# SI-5: Prompt/Workflow A/B Testing Design Specification

**Status**: Draft → For Review
**Created**: 2026-08-30
**Related**: Backlog item SI-5 (Self-Improving Bot System)
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3 (Proactive KB), SI-4 (Cross-Bot Pattern Mining) — done

---

## 1. Overview & Goals

### Problem
The system can auto-approve proposals, enrich KB proactively, and share patterns cross-bot. But we have no way to **experimentally compare** different prompts, workflows, or models to know which actually improves outcomes (client satisfaction, resolution rate, cost).

### Goal
Build a **generalized A/B testing framework** that can test:
- **Prompt variants** (different system prompts for LLM)
- **Workflow variants** (different code paths, auto-approve thresholds)
- **Model variants** (different LLMs, temperatures, parameters)

...with hybrid assignment (bot-level, user/session-level, template-level), safety guardrails, and integration with existing outcome measurement.

### Success Criteria
| Metric | Target |
|--------|---------|
| Experiment creation | < 5 min via API/CLI |
| Assignment latency | < 5ms per request |
| Safety guardrail trigger | < 1 min from metric breach |
| Metric coverage | Reuses SI-1 OutcomeMeasurement + SI-4 cross-bot + cost tracking |
| Statistical rigor | Sequential testing + holdout + configurable significance |

---

## 2. Scope

### In scope (MVP)
- **Experiment entity** — name, description, status (draft/running/paused/concluded/archived), variant definitions
- **Variant definition** — type (prompt/workflow/model), config JSON, traffic weight %
- **Hybrid assignment** — bot-level, user/session-level (via session cookie), template-level
- **Traffic ramp** — configurable % per variant, gradual rollout
- **Holdout group** — mandatory % excluded from all variants (control)
- **Sequential testing** — configurable alpha spending (Pocock/O'Brien-Fleming) for early stopping
- **Guardrails** — auto-pause on `outcome_status == "worsened"` or cost threshold breach
- **Cost tracking** — per-variant token/cost via existing `AiCostLog`
- **Outcome integration** — reuse `measure_outcome` from SI-1 for automated analysis
- **Lifecycle API** — create/start/pause/conclude/rollout/archieve
- **Results dashboard data** — aggregated metrics per variant (via existing `OutcomeMeasurement`)

### Out of scope (v2+)
- Multi-armed bandit (Thompson Sampling) — complex, later
- Power analysis / MDE calculator — nice to have
- Segmented analysis (new vs existing users, intent type, time-of-day)
- Visual dashboard UI (separate project)
- Cross-template experiments (requires SI-4-v2 cross-template learning)

---

## 3. Architecture

### 3.1 Data Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        A/B TESTING FRAMEWORK                            │
└─────────────────────────────────────────────────────────────────────────┘

  ┌──────────────┐     ┌──────────────────┐     ┌──────────────────────┐
  │ Experiment   │────▶│ Assignment       │────▶│ Variant Execution    │
  │ Definition   │     │ Engine           │     │ (Prompt/Workflow/    │
  │              │     │                  │     │  Model)              │
  └──────────────┘     └────────┬─────────┘     └──────────┬───────────┘
                                │                          │
                    ┌───────────┴───────────┐              │
                    │                       │              ▼
            ┌───────┴───────┐      ┌────────┴────────┐ ┌──────────────┐
            │ Bot-level     │      │ User/session    │ │ Template-    │
            │ (fixed per    │      │ (session cookie │ │ level        │
            │  bot)         │      │  + hash)        │ │ (all bots of │
            └───────────────┘      └─────────────────┘ │  template)   │
                                                     └────────────────┘
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
            ┌───────────────┐      ┌───────────────┐
            │ Traffic Ramp  │      │ Holdout Group │
            │ (gradual %)   │      │ (fixed % ctrl)│
            └───────────────┘      └───────────────┘
                    │                       │
                    └───────────┬───────────┘
                                ▼
                    ┌─────────────────────────┐
                    │ Variant Execution       │
                    │ - Prompt: different     │
                    │   system prompt for     │
                    │   LLM calls             │
                    │ - Workflow: different   │
                    │   code path / config    │
                    │ - Model: different LLM  │
                    │   endpoint / params     │
                    └───────────┬─────────────┘
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
            ┌───────────────┐      ┌───────────────┐
            │ Cost Tracking │      │ Outcome       │
            │ (AiCostLog)   │      │ Measurement   │
            └───────────────┘      │ (SI-1 reuse)  │
                                   └───────┬───────┘
                                           │
                    ┌──────────────────────┼──────────────────────┐
                    ▼                      ▼                      ▼
            ┌───────────────┐      ┌───────────────┐      ┌───────────────┐
            │ Guardrails    │      │ Sequential    │      │ Results       │
            │ (auto-pause)  │      │ Testing       │      │ Aggregation   │
            └───────────────┘      └───────────────┘      └───────────────┘
```

### 3.2 Component Responsibilities

#### `src/father/selfimprove/experiment.py` (core orchestrator)
- `create_experiment(name, description, variants, config) -> Experiment`
- `start_experiment(exp_id) -> None`
- `pause_experiment(exp_id) -> None`
- `conclude_experiment(exp_id, winner_variant_id?) -> ExperimentResult`
- `get_experiment(exp_id) -> Experiment`
- `list_experiments(status?) -> list[Experiment]`

#### `src/father/selfimprove/assignment.py` (assignment engine)
- `get_variant_for_request(bot_id, user_id, session_id, template, intent) -> Variant`
- `assign_user_to_variant(user_id, exp_id) -> Variant` (persistent via session hash)
- `get_bot_assignment(bot_id, exp_id) -> Variant`
- `get_template_assignment(template, exp_id) -> Variant`

#### `src/father/selfimprove/variant_executor.py` (execution adapters)
- `execute_prompt_variant(variant_config, context) -> LLMResponse`
- `execute_workflow_variant(variant_config, input) -> Any`
- `execute_model_variant(variant_config, messages) -> LLMResponse`

#### `src/father/selfimprove/guardrails.py` (safety)
- `check_guardrails(exp_id) -> GuardrailResult` (auto-pause logic)
- `evaluate_cost_guardrail(exp_id, cost_threshold) -> bool`
- `evaluate_outcome_guardrail(exp_id, worsened_threshold) -> bool`

#### `src/father/selfimprove/sequential_test.py` (statistics)
- `update_sequential_test(exp_id, variant_results) -> SequentialResult`
- `should_stop_early(exp_id) -> bool`

#### `src/father/selfimprove/analysis.py` (results)
- `aggregate_results(exp_id) -> ExperimentResults`
- `get_variant_metrics(exp_id, variant_id) -> VariantMetrics`

---

## 4. Data Models

### 4.1 New Tables (Father Schema)

#### `Experiment` — A/B experiment definition
```sql
CREATE TABLE f_experiments (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT DEFAULT '',
    status VARCHAR(20) NOT NULL DEFAULT 'draft',  -- draft/running/paused/concluded/archived
    variant_type VARCHAR(20) NOT NULL,            -- prompt/workflow/model
    traffic_allocation JSONB NOT NULL,            -- {"variant_a": 50, "variant_b": 50}
    holdout_percentage FLOAT NOT NULL DEFAULT 0.05,
    ramp_config JSONB,                            -- {"variant_a": [5,25,50,100], "schedule": "daily"}
    guardrail_config JSONB,                       -- {"cost_threshold": 100, "worsened_threshold": 0.1}
    sequential_config JSONB,                      -- {"method": "pocock", "alpha": 0.05}
    winner_variant_id BIGINT,
    concluded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `ExperimentVariant` — variant definitions
```sql
CREATE TABLE f_experiment_variants (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    name VARCHAR(100) NOT NULL,                   -- "control", "variant_a", etc.
    config JSONB NOT NULL,                        -- variant-specific config
    weight FLOAT NOT NULL DEFAULT 1.0,            -- relative weight
    is_control BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `ExperimentAssignment` — persistent user/bot/template assignments
```sql
CREATE TABLE f_experiment_assignments (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    assignment_type VARCHAR(20) NOT NULL,         -- bot/user/template
    assignment_key VARCHAR(255) NOT NULL,         -- bot_id / user_id / template
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(experiment_id, assignment_type, assignment_key)
);
```

#### `ExperimentEvent` — event log for analysis/debugging
```sql
CREATE TABLE f_experiment_events (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    event_type VARCHAR(50) NOT NULL,              -- assigned/executed/cost/outcome
    assignment_key VARCHAR(255),                  -- which bot/user/template
    payload JSONB,                                -- context (intent, cost, tokens, etc.)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `ExperimentResult` — aggregated results per variant
```sql
CREATE TABLE f_experiment_results (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    window_days INT NOT NULL,
    sample_size INT NOT NULL DEFAULT 0,
    question_reduction_rate FLOAT,                -- from OutcomeMeasurement
    p_value FLOAT,
    outcome_status VARCHAR(20),                   -- improved/worsened/no_change
    cost_per_interaction FLOAT,
    tokens_per_interaction FLOAT,
    success_rate FLOAT,                           -- custom success metric
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(experiment_id, variant_id, window_days)
);
```

### 4.2 Model Extensions

#### `AiDecision` extension
```python
experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

#### `AiCostLog` extension
```python
experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

---

## 5. Core Algorithms

### 5.1 Hybrid Assignment
```python
def get_variant_for_request(bot_id: str, user_id: int | None, session_id: str | None,
                           template: str, intent: str) -> Variant:
    # 1. Check active experiments for this bot/template
    experiments = get_active_experiments(bot_id, template)
    
    for exp in experiments:
        # Holdout check
        if in_holdout(exp, user_id, session_id, bot_id, template):
            return exp.control_variant
        
        # Assignment hierarchy: bot > template > user/session
        variant = get_bot_assignment(exp, bot_id)
        if variant: return variant
        
        variant = get_template_assignment(exp, template)
        if variant: return variant
        
        variant = get_user_assignment(exp, user_id, session_id)
        if variant: return variant
        
        # Fallback: weighted random
        return weighted_random(exp.variants)
    
    return None  # no active experiment
```

### 5.2 Traffic Ramp
```python
def get_current_weight(variant: Variant, exp: Experiment) -> float:
    if not exp.ramp_config:
        return variant.weight
    
    days_since_start = (now() - exp.started_at).days
    schedule = exp.ramp_config.get(variant.name, [100])
    idx = min(days_since_start, len(schedule) - 1)
    return schedule[idx]
```

### 5.3 Sequential Testing (Pocock)
```python
def update_sequential_test(exp_id: int, variant_results: dict) -> SequentialResult:
    # Pocock boundary: reject H0 if p < alpha / k at any interim (k = # looks)
    # Or O'Brien-Fleming: alpha * 2 / (1 + sqrt(k))
    # We use Pocock for simplicity (constant alpha spending)
    pass
```

### 5.4 Guardrails
```python
def check_guardrails(exp_id: int) -> GuardrailResult:
    # Cost guardrail: if variant cost > threshold * control_cost → pause
    # Outcome guardrail: if outcome_status == "worsened" AND p < 0.1 → pause
    # Ramp guardrail: if any variant weight > max_ramp_weight → cap
    pass
```

---

## 6. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `ABTEST_ENABLED` | `false` | Master switch |
| `ABTEST_HOLDOUT_DEFAULT` | `0.05` | Default holdout % |
| `ABTEST_RAMP_DEFAULT_DAYS` | `7` | Days to full traffic |
| `ABTEST_SEQUENTIAL_ALPHA` | `0.05` | Significance level |
| `ABTEST_SEQUENTIAL_METHOD` | `pocock` | `pocock` \| `obrien_fleming` |
| `ABTEST_GUARDRAIL_COST_MULTIPLIER` | `2.0` | Pause if cost > 2x control |
| `ABTEST_GUARDRAIL_OUTCOME_P_THRESHOLD` | `0.1` | Pause if worsened p < 0.1 |
| `ABTEST_ASSIGNMENT_TTL_DAYS` | `30` | TTL for user assignments |

---

## 7. Testing Strategy

### Unit Tests
- Assignment engine: bot/user/template assignment logic, holdout, ramp
- Variant executor: prompt/workflow/model execution paths
- Guardrails: cost/outcome threshold triggers
- Sequential testing: Pocock/O'Brien-Fleming boundaries
- Results aggregation: metric computation from OutcomeMeasurement

### Integration Tests
- Full experiment lifecycle: create → start → assign → execute → measure → conclude
- Holdout group respected across assignment levels
- Ramp-up follows schedule
- Guardrail triggers auto-pause
- Sequential test stops early when boundary crossed

### Test Data Fixtures
- 2 variants (control + variant_a) with different prompt configs
- Mock LLM responses per variant
- Pre-seeded OutcomeMeasurement data for analysis tests

---

## 8. Rollout / Migration

### Migrations
1. `f_experiments`, `f_experiment_variants`, `f_experiment_assignments`, `f_experiment_events`, `f_experiment_results`
2. `AiDecision.experiment_id`, `experiment_variant_id`
3. `AiCostLog.experiment_id`, `experiment_variant_id`

### Feature Flag
- `ABTEST_ENABLED=false` default → enable per experiment

---

## 9. Dependencies & Risks

| Dependency | Risk | Mitigation |
|------------|------|------------|
| SI-1 OutcomeMeasurement | Reuse for automated analysis | If SI-1 changes, adapter pattern |
| SI-4 CrossBot | Template-level assignment | Template grouping already exists |
| `AiCostLog` | Cost tracking per variant | Already exists, add experiment FK |
| LLM clients | Variant execution | Adapter pattern per provider |

---

## 10. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-08-30-si5-abtesting-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**