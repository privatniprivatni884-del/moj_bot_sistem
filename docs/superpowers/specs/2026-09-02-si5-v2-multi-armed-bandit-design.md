# SI-5 v2: Multi-Armed Bandit Allocation — Design Spec

**Status**: Draft (for review)
**Date**: 2026-09-02
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3 (Proactive KB), SI-4 (Cross-Bot), SI-5 v1 (A/B Testing Framework — implemented 2026-08-30)
**Base Spec**: `docs/superpowers/specs/2026-08-30-si5-abtesting-design.md` (SI-5 v1)

---

## 0. Purpose & Scope

This document extends **SI-5 v1** (A/B Testing Framework — implemented 2026-08-30) with **v2 multi-armed bandit allocation**. The v1 framework provides fixed traffic allocation, sequential testing, and guardrails. v2 adds **adaptive allocation** that automatically shifts traffic toward better-performing variants using Thompson Sampling (for binary/continuous rewards) and UCB (for upper confidence bound exploration).

### v1 Recap (already implemented)
| Component | Status |
|-----------|--------|
| Experiment entity / variants / assignments / events / results | ✅ |
| Hybrid assignment (bot/user/template) | ✅ |
| Traffic ramp | ✅ |
| Sequential testing (Pocock/O'Brien-Fleming) | ✅ |
| Guardrails (cost/outcome) | ✅ |
| Cost tracking via `AiCostLog` | ✅ |
| Outcome integration (SI-1) | ✅ |

### v2 Goals (this spec)

| Goal | Success Criteria |
|------|------------------|
| **Thompson Sampling** | Beta-Bernoulli conjugate posterior for binary rewards (success/failure); Gaussian for continuous rewards (cost reduction, satisfaction score) |
| **UCB1/UCB-Tuned** | Upper confidence bound for exploration; auto-switch to exploitation after burn-in |
| **Contextual Bandits** | Linear Thompson Sampling with context features (intent, template, user segment) |
| **Automatic Exploration/Exploitation** | No manual traffic ramp; bandit dynamically balances based on observed rewards |
| **Safety Integration** | Existing v1 guardrails (cost/outcome) remain active; bandit pauses on guardrail trigger |
| **Backward Compatibility** | v1 fixed-allocation experiments still work; bandit is opt-in per experiment |

---

## 1. Architecture Extensions

### 1.1 Extended Data Flow (v2 additions in **bold**)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    A/B + BANDIT EXPERIMENT FLOW                         │
└─────────────────────────────────────────────────────────────────────────┘

v1 FLOW (unchanged):
  Experiment → Assignment Engine → Variant Execution → Outcome/Cost
       │               │                   │                  │
       ▼               ▼                   ▼                  ▼
  ┌─────────┐   ┌──────────────┐   ┌───────────────┐  ┌──────────────┐
  │ Variant │   │ Assignment   │   │ Execution     │  │ Outcome      │
  │ Config  │   │ Engine       │   │ (Prompt/WF/   │  │ Measurement  │
  │         │   │ (bot/user/   │   │  Model)        │  │ (SI-1)       │
  └─────────┘   └──────────────┘   └───────────────┘  └──────────────┘

v2 EXTENSIONS (new):
       │
       ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │                    BANDIT ALLOCATION ENGINE                      │
  │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐  │
  │  │ Thompson        │  │ UCB1/UCB-Tuned  │  │ Contextual      │  │
  │  │ Sampling        │  │                 │  │ Linear TS       │  │
  │  │ (Beta/Gamma)    │  │                 │  │ (LinUCB/LinTS)  │  │
  │  └────────┬────────┘  └────────┬────────┘  └────────┬────────┘  │
  │           │                   │                   │            │
  │           └───────────────────┼───────────────────┘            │
  │                               ▼                                │
  │            ┌─────────────────────────────────────────┐         │
  │            │       ALLOCATION POLICY                 │         │
  │            │  - Exploration schedule (burn-in)       │         │
  │            │  - Exploitation threshold               │         │
  │            │  - Guardrail integration (v1)           │         │
  │            └─────────────────────────────────────────┘         │
  └──────────────────────────────────────────────────────────────────┘
                               │
                               ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │              VARIANT EXECUTION (unchanged from v1)               │
  └──────────────────────────────────────────────────────────────────┘
                               │
                               ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │              OUTCOME MEASUREMENT + REWARD FEEDBACK               │
  │  - OutcomeMeasurement (SI-1) → binary/continuous reward          │
  │  - Cost via AiCostLog → negative reward (cost = -reward)         │
  │  - Bandit posterior update per variant                           │
  └──────────────────────────────────────────────────────────────────┘
```

### 1.2 New Components

| Component | File | Responsibility |
|-----------|------|----------------|
| **Bandit Allocator** | `src/father/selfimprove/bandit_allocator.py` | Thompson Sampling, UCB, Contextual Bandits |
| **Bandit State** | `src/father/selfimprove/bandit_state.py` | Persistent posterior parameters per variant |
| **Bandit Assignment** | `src/father/selfimprove/bandit_assignment.py` | Dynamic variant selection replacing fixed weights |
| **Bandit Cron** | `src/father/selfimprove/bandit_scheduler.py` | Periodic posterior updates, model persistence |

---

## 2. Data Model Extensions

### 2.1 New Tables (Father Schema)

#### `BanditState` — posterior parameters per variant
```sql
CREATE TABLE f_bandit_state (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    
    -- Thompson Sampling (Beta-Bernoulli for binary rewards)
    alpha FLOAT NOT NULL DEFAULT 1.0,    -- successes + 1
    beta FLOAT NOT NULL DEFAULT 1.0,     -- failures + 1
    
    -- Gaussian Thompson Sampling (for continuous rewards)
    mu FLOAT NOT NULL DEFAULT 0.0,       -- posterior mean
    sigma2 FLOAT NOT NULL DEFAULT 1.0,   -- posterior variance
    n_obs INT NOT NULL DEFAULT 0,        -- observation count
    
    -- UCB statistics
    ucb_sum_rewards FLOAT NOT NULL DEFAULT 0.0,
    ucb_n_pulls INT NOT NULL DEFAULT 0,
    
    -- Contextual bandit (LinTS) - stored as JSON
    contextual_A JSONB,                  -- d x d matrix (precision)
    contextual_b JSONB,                  -- d-vector
    
    -- Meta
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (experiment_id, variant_id)
);
```

#### `BanditAllocationLog` — allocation history for audit/debug
```sql
CREATE TABLE f_bandit_allocation_log (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    allocation_type VARCHAR(20) NOT NULL,   -- thompson / ucb / contextual
    sample_value FLOAT NOT NULL,             -- drawn sample / UCB value
    chosen BOOLEAN NOT NULL,                 -- was this variant selected?
    context JSONB,                           -- context features (for contextual)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_bandit_alloc_exp_var ON f_bandit_allocation_log(experiment_id, variant_id);
```

### 2.2 Existing Table Extensions

#### `Experiment` (additional columns)
```sql
ALTER TABLE f_experiments ADD COLUMN bandit_enabled BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE f_experiments ADD COLUMN bandit_type VARCHAR(20);           -- thompson / ucb / contextual
ALTER TABLE f_experiments ADD COLUMN bandit_config JSONB;             -- exploration params
ALTER TABLE f_experiments ADD COLUMN burn_in_pulls INT NOT NULL DEFAULT 20;
ALTER TABLE f_experiments ADD COLUMN exploitation_threshold FLOAT;    -- min posterior prob to exploit
```

#### `ExperimentVariant` (additional columns)
```sql
ALTER TABLE f_experiment_variants ADD COLUMN bandit_reward_type VARCHAR(20);  -- binary / continuous / cost
```

---

## 3. Core Algorithms

### 3.1 Thompson Sampling (Beta-Bernoulli)

For **binary rewards** (success/failure from `OutcomeMeasurement`):

```python
# Prior: Beta(1, 1) - uniform
# Posterior after (successes, failures): Beta(1 + successes, 1 + failures)

async def thompson_sample(variant_id: int, state: BanditState) -> float:
    """Draw sample from Beta(alpha, beta) posterior."""
    return np.random.beta(state.alpha, state.beta)

async def update_thompson(variant_id: int, reward: float) -> None:
    """Update Beta posterior with observed reward (0.0 or 1.0)."""
    # reward = 1.0 for success, 0.0 for failure
    await db.execute("""
        UPDATE f_bandit_state SET
            alpha = alpha + $1,
            beta  = beta + $2,
            updated_at = NOW()
        WHERE variant_id = $3
    """, reward, 1 - reward, variant_id)
```

### 3.2 Thompson Sampling (Gaussian) — Continuous Rewards

For **continuous rewards** (cost reduction, satisfaction score, token savings):

```python
# Prior: Normal(0, 1)
# Likelihood: Normal(mu, sigma2) where sigma2 = 1.0 (known variance)
# Posterior: Normal(mu_n, sigma2_n)
#   sigma2_n = 1 / (1/sigma2_0 + n/sigma2)
#   mu_n = (mu_0/sigma2_0 + sum(x_i)/sigma2) / (1/sigma2_0 + n/sigma2)

async def update_gaussian_ts(variant_id: int, reward: float) -> None:
    """Update Gaussian posterior with continuous reward."""
    # reward = cost reduction (positive = saved money), satisfaction score, etc.
    # Using conjugate prior with known variance = 1.0
    pass
```

### 3.3 UCB1 / UCB-Tuned

For **exploration without posterior sampling**:

```python
async def ucb1_score(variant_id: int, state: BanditState, total_pulls: int) -> float:
    """UCB1: mean + sqrt(2 * ln(total_pulls) / n_pulls)"""
    if state.ucb_n_pulls == 0:
        return float('inf')  # force exploration
    mean = state.ucb_sum_rewards / state.ucb_n_pulls
    return mean + math.sqrt(2 * math.log(total_pulls) / state.ucb_n_pulls)

async def ucb_tuned_score(variant_id: int, state: BanditState, total_pulls: int) -> float:
    """UCB-Tuned: uses empirical variance for tighter bounds"""
    if state.ucb_n_pulls == 0:
        return float('inf')
    mean = state.ucb_sum_rewards / state.ucb_n_pulls
    # empirical variance: min(1/4, sample_var + sqrt(2*ln(t)/n))
    # simplified for binary: var = p*(1-p)
    var = min(0.25, state.empirical_var + math.sqrt(2 * math.log(total_pulls) / state.ucb_n_pulls))
    return mean + math.sqrt(var * math.log(total_pulls) / state.ucb_n_pulls)
```

### 3.4 Contextual Bandits (Linear Thompson Sampling)

For **context-aware allocation** (intent, template, user segment):

```python
# Context: d-dimensional feature vector x
# Reward: x^T * theta + noise
# Prior: theta ~ N(0, lambda * I)
# Posterior: theta | D ~ N(A^{-1} b, lambda * A^{-1})
#   A = lambda * I + sum(x_t x_t^T)
#   b = sum(r_t x_t)

class ContextualLinTS:
    def __init__(self, d: int, lambda_: float = 1.0):
        self.A = lambda_ * np.eye(d)  # d x d
        self.b = np.zeros(d)
        self.lambda_ = lambda_
    
    def update(self, x: np.ndarray, reward: float):
        self.A += np.outer(x, x)
        self.b += reward * x
    
    def sample_theta(self) -> np.ndarray:
        # Sample from N(A^{-1} b, lambda * A^{-1})
        return np.random.multivariate_normal(
            np.linalg.solve(self.A, self.b),
            self.lambda_ * np.linalg.inv(self.A)
        )
    
    def predict(self, x: np.ndarray) -> float:
        theta = self.sample_theta()
        return x @ theta
```

### 3.5 Bandit Assignment Engine

Replaces v1 fixed-weight assignment:

```python
async def get_variant_for_request(
    bot_id: str, user_id: int | None, session_id: str | None,
    template: str, intent: str, context: dict
) -> Variant:
    experiments = await get_active_bandit_experiments(template)
    
    for exp in experiments:
        if not exp.bandit_enabled:
            continue  # fall through to v1 assignment
        
        # Holdout check (same as v1)
        if in_holdout(exp, ...):
            return exp.control_variant
        
        # Burn-in: force exploration for first N pulls per variant
        if any(v.state.ucb_n_pulls < exp.burn_in_pulls for v in exp.variants):
            return random.choice(exp.variants)
        
        # Get bandit samples
        if exp.bandit_type == "thompson_binary":
            samples = await thompson_sample_all(exp.variants)
        elif exp.bandit_type == "thompson_gaussian":
            samples = await thompson_gaussian_sample_all(exp.variants)
        elif exp.bandit_type == "ucb1":
            samples = await ucb1_score_all(exp.variants)
        elif exp.bandit_type == "contextual":
            # Build context vector
            ctx_vec = build_context_vector(context)
            samples = await contextual_sample_all(exp.variants, ctx_vec)
        else:
            samples = [0.5] * len(exp.variants)
        
        # Select variant with highest sample
        best_idx = np.argmax(samples)
        chosen = exp.variants[best_idx]
        
        # Log allocation for audit
        await log_allocation(exp.id, chosen.id, samples[best_idx], True, context)
        
        return chosen
    
    return None  # fall through to v1 fixed allocation
```

### 3.6 Reward Signal

Maps v1 outcomes to bandit rewards:

```python
async def compute_reward(outcome: OutcomeMeasurement, cost: AiCostLog) -> float:
    """Map outcome + cost to bandit reward.
    
    Reward components (weighted sum):
    - Binary success: 1.0 if outcome improved, 0.0 if worsened, 0.5 if no_change
    - Cost efficiency: -cost_usd * cost_weight (negative = cost is bad)
    - Satisfaction: satisfaction_score * sat_weight
    """
    binary_reward = {"improved": 1.0, "no_change": 0.5, "worsened": 0.0}.get(outcome.status, 0.5)
    cost_reward = -cost.cost_usd * COST_WEIGHT
    sat_reward = (outcome.satisfaction_score or 0.5) * SAT_WEIGHT
    
    return binary_reward * BINARY_WEIGHT + cost_reward + sat_reward
```

---

## 4. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `ABTEST_BANDIT_ENABLED` | `false` | Master bandit switch |
| `ABTEST_BANDIT_DEFAULT_TYPE` | `thompson_binary` | thompson_binary \| thompson_gaussian \| ucb1 \| ucb_tuned \| contextual |
| `ABTEST_BURN_IN_PULLS` | `20` | Min pulls per variant before exploitation |
| `ABTEST_EXPLOITATION_THRESHOLD` | `0.8` | Min posterior prob to fully exploit |
| `ABTEST_BANDIT_ALPHA` | `1.0` | Thompson Sampling prior alpha |
| `ABTEST_BANDIT_BETA` | `1.0` | Thompson Sampling prior beta |
| `ABTEST_UCB_C` | `2.0` | UCB exploration constant |
| `ABTEST_CONTEXTUAL_LAMBDA` | `1.0` | Contextual LinTS regularization |
| `ABTEST_CONTEXTUAL_DIM` | `8` | Context feature dimension |

---

## 5. Configuration Integration

### 5.1 Experiment Config JSON

```json
{
  "bandit_enabled": true,
  "bandit_type": "thompson_binary",
  "bandit_config": {
    "alpha": 1.0,
    "beta": 1.0,
    "burn_in_pulls": 20,
    "exploitation_threshold": 0.8
  },
  "bandit_reward_type": "binary",
  "guardrails": { ... }
}
```

### 5.2 Bandit Config Schema

```json
{
  "bandit_enabled": "boolean",
  "bandit_type": "enum[thompson_binary, thompson_gaussian, ucb1, ucb_tuned, contextual]",
  "bandit_config": {
    "alpha": "float",
    "beta": "float",
    "burn_in_pulls": "int",
    "exploitation_threshold": "float",
    "ucb_c": "float",
    "contextual_lambda": "float",
    "contextual_dim": "int"
  },
  "bandit_reward_type": "enum[binary, continuous, cost]",
  "burn_in_pulls": "int",
  "exploitation_threshold": "float"
}
```

---

## 6. Cron / Scheduler

| Cron | Time (UTC) | Function |
|------|------------|----------|
| `cron_bandit_persist` | Every 5 min | Persist bandit state to DB |
| `cron_bandit_cleanup` | Daily 03:00 | Trim allocation logs older than 30 days |

---

## 7. Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: Thompson Sampling | Beta-Bernoulli update; sample mean converges to true p |
| Unit: Gaussian TS | Posterior mean converges to true mean |
| Unit: UCB1/UCB-Tuned | Regret bound O(sqrt(T log T)) |
| Unit: Contextual LinTS | Parameter recovery on synthetic data |
| Unit: Burn-in enforcement | First N pulls per variant are uniform random |
| Unit: Guardrail integration | Bandit pauses when v1 guardrail triggers |
| Unit: Reward mapping | Outcome → reward mapping correctness |
| Integration: Bandit + v1 guardrails | Guardrail pauses bandit allocation |
| Integration: Full lifecycle | Create → start → assign → execute → update → conclude |
| Metrics: Regret | Cumulative regret vs oracle on synthetic data |

---

## 8. Rollout / Migration

### 8.1 Migrations (new)
1. `f_bandit_state`
2. `f_bandit_allocation_log`
3. `f_experiments` + `bandit_enabled`, `bandit_type`, `bandit_config`, `burn_in_pulls`, `exploitation_threshold`
4. `f_experiment_variants` + `bandit_reward_type`

### 8.2 Feature Flag
- `ABTEST_BANDIT_ENABLED` default `false` (safe rollout)

### 8.3 Rollout Order
1. Deploy migrations + models (no behavior change)
2. Enable `ABTEST_BANDIT_ENABLED` in staging
3. Create test experiment with `bandit_enabled=true`, `bandit_type=thompson_binary`
4. Validate Thompson Sampling converges to true best variant
5. Enable UCB1, UCB-Tuned, Contextual in staging
6. Production rollout with `ABTEST_BANDIT_ENABLED=false` default

---

## 9. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| Bandit exploits too early | Burn-in period (default 20 pulls) + minimum exploration probability |
| Bandit gets stuck in suboptimal variant | Thompson Sampling naturally re-explores; UCB forced exploration |
| Contextual bandit overfits | L2 regularization (lambda); feature selection |
| Guardrail bypass | Bandit checks v1 guardrails before every allocation; auto-pause |
| Posterior collapse | Prior regularization (alpha=beta=1); minimum variance floor |
| Cost explosion | Existing v1 cost guardrail applies to bandit experiments |

---

## 10. Mapping to v1 & v2 Items

| v2 Feature | Maps to v1 | New in v2 |
|------------|------------|-----------|
| Bandit allocation | Replaces fixed-weight assignment | ✅ New |
| Thompson Sampling | New allocation strategy | ✅ New |
| UCB1/UCB-Tuned | New allocation strategy | ✅ New |
| Contextual Bandits | New allocation strategy | ✅ New |
| Gaussian TS | Continuous rewards (cost, satisfaction) | ✅ New |
| Automatic ramp | Replaces manual traffic ramp | ✅ New |
| Guardrail integration | Reuses v1 guardrails | ✅ Reuses |
| Holdout group | Reuses v1 holdout | ✅ Reuses |
| Cost/outcome rewards | Reuses SI-1 + `AiCostLog` | ✅ Reuses |

---

## 11. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-09-02-si5-v2-multi-armed-bandit-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**

---

## Appendix: Context Feature Vector

For contextual bandits, the feature vector `x ∈ R^d` includes:

| Feature | Index | Type | Description |
|---------|-------|------|-------------|
| intent (one-hot) | 0-7 | binary | price, location, schedule, service, other, etc. |
| template (hash) | 8-15 | binary | Template family |
| time_of_day (hour) | 16 | continuous | Hour 0-23 normalized |
| day_of_week | 17 | binary | Weekend vs weekday |
| user_segment | 18-21 | binary | new/returning/vip/regular |
| template_volume | 22 | continuous | Log(template appointment count) |
| bot_volume | 23 | continuous | Log(bot appointment count) |
| cost_sensitivity | 24 | continuous | Avg cost per appointment |
| intent_confidence | 25 | continuous | NLP intent confidence |

Total: d = 26 (configurable via `ABTEST_CONTEXTUAL_DIM`)