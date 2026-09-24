# SI-5 v2-2: Statistical Power Analysis & Sample Size Calculator — Design Specification

**Status**: Draft → For Review (with amendments + agent enhancements)
**Date**: 2026-09-12
**Related**: Backlog item SI-5-v2-2
**Prerequisites**: SI-5 v1 (A/B Testing Framework), SI-5 v2-1 (Multi-armed Bandit Allocation)

---

## 1. Overview & Goals

### Problem
SI-5 v1/v2 implementira eksperimente sa bandit alokacijom, ali **nema matematičkog osnova za određivanje veličine uzorka** (sample size) niti za **procenu snage testa** (statistical power). Operatori ne znaju:
- Koliko klijenata/poseta treba za validan eksperiment
- Da li je trenutni eksperiment "underpowered" (premalen da detektuje efekat)
- Koliko dugo da pokreću eksperiment za željeni signifikantnost

### Goals
| Komponenta | Target |
|------------|--------|
| **Sample Size Calculator** | Datao MDE (minimum detectable effect), baseline rate, α, power → vraća required N per varijantu |
| **Power Analyzer** | Datao trenutni N, observed rates, α → vraća achieved power, confidence intervals |
| **Sequential Boundary** | Integracija sa postojećim Pocock/OBF sequential testing (SI-5 v1) |
| **API** | `/api/experiments/{id}/power-analysis` + `/api/experiments/sample-size` |
| **Agent Enhancements** | Power Monitoring Agent, Experiment Design Agent, Results Interpretation Agent |

---

## 2. Current Architecture

### 2.1 Existing Components (SI-5 v1/v2)

| Komponenta | Lokacija | Odgovornost |
|------------|----------|-------------|
| `Experiment` model | `src/models/father.py` | Eksperiment definicija, `sequential_config` |
| `sequential_test.py` | `src/father/selfimprove/sequential_test.py` | Pocock/OBF boundaries |
| `analysis.py` | `src/father/selfimprove/analysis.py` | Results aggregation |
| `bandit_assignment.py` | `src/father/selfimprove/bandit_assignment.py` | Thompson/UCB allocation |
| `abtest_api.py` | `src/father/routes/abtest_api.py` | REST API |

### 2.2 Sequential Testing (već implementirano)
```python
# src/father/selfimprove/sequential_test.py
def pocock_boundary(alpha: float, max_looks: int) -> float:
    # Returns critical z-value for Pocock sequential testing

def obf_boundary(alpha: float, look: int, max_looks: int) -> float:
    # O'Brien-Fleming boundary
```

---

## 3. Design Changes

### 3.1 Core Statistics Module (NEW)

**File:** `src/father/selfimprove/power_analysis.py`

#### 3.1.1 Sample Size Calculator (Two-proportion z-test)
```python
def sample_size_two_proportion(
    baseline_rate: float,      # p1 (control conversion rate)
    mde: float,                # Minimum Detectable Effect (absolute, e.g., 0.05 for 5pp)
    alpha: float = 0.05,       # Type I error (two-sided)
    power: float = 0.8,        # 1 - Type II error
    ratio: float = 1.0,        # n_treatment / n_control
    two_sided: bool = True,
) -> int:
    """
    Returns required sample size PER VARIANT (control i treatment).
    
    Formula: n = (Z_{1-α/2} + Z_{1-β})^2 * (p1(1-p1) + p2(1-p2)/ratio) / (p1 - p2)^2
    where p2 = p1 + mde
    """
```

#### 3.1.2 Sample Size for Continuous Outcomes (Cost/Revenue)
```python
def sample_size_continuous(
    baseline_mean: float,
    baseline_std: float,
    mde: float,                # Absolute difference to detect
    alpha: float = 0.05,
    power: float = 0.8,
    ratio: float = 1.0,
    two_sided: bool = True,
) -> int:
    """
    For continuous metrics (cost per interaction, revenue, satisfaction score).
    Uses Cohen's d = mde / baseline_std
    """
```

#### 3.1.3 Power Calculator (Post-hoc / Interim)
```python
def achieved_power_two_proportion(
    n_control: int,
    n_treatment: int,
    rate_control: float,
    rate_treatment: float,
    alpha: float = 0.05,
    two_sided: bool = True,
) -> float:
    """
    Returns achieved power (0-1) given observed data.
    Useful for interim analysis: "Da li imamo dovoljno podataka?"
    """

def confidence_interval_two_proportion(
    n_control: int,
    n_treatment: int,
    rate_control: float,
    rate_treatment: float,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """
    Returns (lower, upper) CI for difference in proportions.
    """
```

#### 3.1.4 Sequential Design Integration
```python
def sequential_sample_size(
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    power: float = 0.8,
    max_looks: int = 5,
    method: str = "pocock",    # "pocock" | "obf"
) -> dict:
    """
    Adjusts sample size for sequential testing (inflation factor).
    Uses `compute_inflation_factor` from `sequential_test.py`.
    Returns: {
        "per_variant": int,
        "total": int,
        "inflation_factor": float,
        "looks_schedule": list[int],  # cumulative N at each look
    }
"""
```

### 3.2 Sequential Test Enhancement (AMENDMENT)

**File:** `src/father/selfimprove/sequential_test.py` (add)

```python
def compute_inflation_factor(method: str, max_looks: int, alpha: float = 0.05) -> float:
    """
    Computes exact inflation factor for sequential design.
    Inflation = (boundary_z_at_final_look / fixed_sample_z)^2
    For Pocock: boundary_z is constant across looks.
    For OBF: boundary_z decreases with looks.
    """
```

#### 3.2.2 SciPy Fallback (AMENDMENT)
```python
# Use statistics.NormalDist (Python 3.8+) instead of math.erf
from statistics import NormalDist

def _norm_ppf(p: float) -> float:
    """Inverse CDF of standard normal."""
    return NormalDist().inv_cdf(p)
```

### 3.3 Experiment Model Extensions (OPTIONAL — config only)

Dodaj polja u `Experiment` model (JSON config):
```python
# u `Experiment` model, polje `power_config` (JSONB):
{
    "baseline_rate": 0.15,       # očekivana kontrolna konverzija
    "mde": 0.03,                 # minimalni efekat za detekciju (3pp)
    "alpha": 0.05,
    "power": 0.8,
    "ratio": 1.0,
    "outcome_type": "proportion", # "proportion" | "continuous"
    "baseline_mean": 100.0,      # za continuous
    "baseline_std": 25.0,        # za continuous
}
```

### 3.4 API Endpoints (NEW)

**File:** `src/father/routes/abtest_api.py` (extend)

| Endpoint | Method | Opis |
|----------|--------|------|
| `/api/experiments/sample-size` | POST | Kalkulator veličine uzorka (ne zahteva eksperiment ID) |
| `/api/experiments/{id}/power-analysis` | GET | Power analiza za postojeći eksperiment (interim/final) |
| `/api/experiments/{id}/sample-size` | GET | Preporučena veličina uzorka za eksperiment (iz `power_config`) |

#### Request/Response Examples

**POST /api/experiments/sample-size**
```json
// Request
{
  "baseline_rate": 0.15,
  "mde": 0.03,
  "alpha": 0.05,
  "power": 0.8,
  "ratio": 1.0,
  "outcome_type": "proportion"
}

// Response
{
  "per_variant": 1742,
  "total": 3484,
  "inflation_factor": 1.0,
  "looks_schedule": null
}
```

**GET /api/experiments/{id}/power-analysis**
```json
// Response
{
  "experiment_id": 42,
  "current_n_control": 500,
  "current_n_treatment": 520,
  "rate_control": 0.152,
  "rate_treatment": 0.178,
  "achieved_power": 0.72,
  "confidence_interval": [0.001, 0.051],
  "recommended_additional_n": 800,
  "is_underpowered": true
}
```

### 3.5 Phase 2: Agent Enhancements (NEW — post-core)

#### 3.5.1 Power Monitoring Agent
**File:** `src/father/selfimprove/power_agent.py`

```python
async def run_power_monitor_once(db_cfg) -> list[Alert]:
    """
    Runs every 6h (configurable via env POWER_MONITOR_INTERVAL_HOURS).
    For each running experiment with power_config:
    1. Fetch current metrics (n, rates) via analysis.py
    2. Compute achieved_power via power_analysis.py
    3. If power < 0.5 at >50% planned N → Alert
    4. If power > 0.95 → suggest early conclude
    Returns list of alerts for notification.
    """

async def suggest_experiment_design(db_cfg, template: str, intent: str) -> dict:
    """
    Called before experiment creation (from create_experiment).
    1. Query historical metrics for template/intent (baseline_rate, traffic/day, cost)
    2. Compute recommended params for desired power (default 0.8)
    3. Return {
        "baseline_rate": 0.15,
        "mde": 0.03,
        "power": 0.8,
        "duration_days": 35,
        "feasibility_note": "Achievable in 5 weeks at 50 visits/day"
      }
    """

async def interpret_experiment_result(db_cfg, experiment_id: int) -> str:
    """
    Called from conclude_experiment.
    1. Fetch ExperimentResult + power_analysis
    2. Generate markdown summary:
       "## Experiment #42 Result
       **Winner**: Variant B (prompt_tweak v2)
       **Confidence**: 95% (p=0.023)
       **Achieved Power**: 87%
       **Recommendation**: Rollout to 100% traffic.
       ⚠️ Note: Control variant had 45% power — consider replication."
    3. Returns markdown string for Experiment.summary
    """
```

**Scheduler Integration** (`src/father/selfimprove/experiment_scheduler.py`):
```python
from src.father.selfimprove.power_agent import run_power_monitor_once

async def power_monitor_cron(app):
    db_cfg = app["db_cfg"]
    alerts = await run_power_monitor_once(db_cfg)
    for alert in alerts:
        await notify_owner(alert)  # existing notification infra
```

**Integration Points:**
- `create_experiment` → calls `suggest_experiment_design` (pre-save, returns suggested config)
- `conclude_experiment` → calls `interpret_experiment_result` (writes to `Experiment.summary`)
- Scheduler → `power_monitor_cron` runs every 6h

---

## 4. Implementation Plan

### Phase 1: Core (Tasks 1-4)

### Task 1: Core Statistics Module + Tests
**Files:**
- Create: `src/father/selfimprove/power_analysis.py`
- Modify: `src/father/selfimprove/sequential_test.py` (add `compute_inflation_factor`, `NormalDist` fallback)
- Create: `tests/unit/test_power_analysis.py`

**Steps (TDD):**
1. Write failing tests: `sample_size_two_proportion`, `achieved_power`, `confidence_interval`, `sequential_sample_size`, `compute_inflation_factor`
2. Implement all functions with `statistics.NormalDist` (Python 3.8+) — fallback via `math.erf` if unavailable
3. Edge cases: `mde=0`, `baseline_rate=0/1`, `power=0.95`, `ratio!=1`
4. Ruff + commit

### Task 2: API Endpoints
**Files:**
- Modify: `src/father/routes/abtest_api.py`
- Test: `tests/unit/test_abtest_api.py` (extend)

**Steps:**
1. Add 3 endpoints (sample-size, power-analysis, experiment-sample-size)
2. Input validation (rate ∈ [0,1], mde > 0, alpha ∈ (0,1), power ∈ (0,1))
3. Error handling (400 za invalid input, 404 za eksperiment)
4. Commit

### Task 3: Experiment Config Integration
**Files:**
- Modify: `src/father/selfimprove/experiment.py` (read `power_config`, call `suggest_experiment_design` in `create_experiment`)
- Modify: `src/father/routes/abtest_api.py` (endpoint `/experiments/{id}/sample-size`)
- Modify: `src/father/selfimprove/experiment.py` (call `interpret_experiment_result` in `conclude_experiment`)

### Task 4: Regression + Documentation
- Run full abtest suite
- Update README/runbook sa primerima

---

### Phase 2: Agent Enhancements (Tasks 5-7)

### Task 5: Power Agent Module
**Files:**
- Create: `src/father/selfimprove/power_agent.py`
- Test: `tests/unit/test_power_agent.py`

**Steps (TDD):**
1. Write failing tests for `run_power_monitor_once`, `suggest_experiment_design`, `interpret_experiment_result`
2. Implement all three functions
3. Mock `power_analysis.py` and `analysis.py` calls
4. Ruff + commit

### Task 6: Scheduler Integration
**Files:**
- Modify: `src/father/selfimprove/experiment_scheduler.py` (add `power_monitor_cron`)
- Modify: `src/father/selfimprove/experiment.py` (call agents in `create_experiment` / `conclude_experiment`)

### Task 7: Notification Integration + Tests
**Files:**
- Test: `tests/integration/test_power_agent_e2e.py`
- Verify alerts flow to existing notification infra

---

## 5. Acceptance Criteria

### Phase 1 (Core)
| Kriterijum | Verifikacija |
|------------|--------------|
| `sample_size_two_proportion(0.15, 0.03, 0.05, 0.8)` → ~1742 per variant | Test assertions |
| `achieved_power` za n=500, rates 0.15/0.18 → ~0.72 | Test assertions |
| `confidence_interval` vraća validan CI | Test assertions |
| `sequential_sample_size` vraća inflation factor > 1.0 za Pocock | Test assertions |
| `compute_inflation_factor("pocock", 5)` → ~1.3 | Test assertions |
| `_norm_ppf` koristi `NormalDist.inv_cdf` (fallback `math.erf`) | Code review |
| API `/sample-size` vraća JSON sa `per_variant` | Manual + test |
| API `/power-analysis` vraća `achieved_power`, `ci`, `recommended_additional_n` | Test assertions |
| Ruff clean na svim novim fajlovima | `ruff check` |
| Testovi (TDD) | Testovi PRVO, pa implementacija |

### Phase 2 (Agents)
| Kriterijum | Verifikacija |
|------------|--------------|
| `suggest_experiment_design` vraća feasible config za template/intent | Test assertions |
| `run_power_monitor_once` generiše alert za underpowered eksperimente | Test assertions |
| `interpret_experiment_result` vraća markdown sa confidence/power/preporuka | Test assertions |
| Scheduler pokreće `power_monitor_cron` svakih 6h | Integration test |
| `create_experiment` poziva `suggest_experiment_design` | Integration test |
| `conclude_experiment` upisuje `interpret_experiment_result` u `Experiment.summary` | Integration test |
| Ruff clean na `power_agent.py` | `ruff check` |

---

## 6. Risks & Mitigations

| Rizik | Mitigacija |
|-------|------------|
| `scipy` nije dostupan u runtime | Fallback: `statistics.NormalDist` (Python 3.8+) → `math.erf` |
| Mali uzorci (n < 30) — normal approximation nevaže | Wilson score interval za CI; `use_t_distribution` flag |
| Sequential inflation factor za OBF/Pocock | `compute_inflation_factor` iz `sequential_test.py` (exact) |
| Continuous outcome — nepoznata σ | `estimate_baseline_std(experiment_id, db_cfg)` helper u `analysis.py` (follow-up) |
| Agent pozivi u `create_experiment`/`conclude_experiment` — latency | Async, non-blocking; timeout + fallback to defaults |

---

## 7. Future Extensions (Out of Scope)

| Stavka | Opis |
|--------|------|
| Bayesian power analysis | Posterior probability of superiority |
| Multi-variant (A/B/C/D) | Dunnett's correction za multiple comparisons |
| Covariate adjustment (CUPED) | Variance reduction via pre-experiment covariates |
| UI dashboard | Grafana/Metabase panel za power tracking |

---

## 8. Approval Gate

> **Design written to `docs/superpowers/specs/2026-09-12-si5-v2-2-power-analysis.md` with amendments + agent enhancements. Please review before implementation.**

---

## Appendix: Formula References

- **Two-proportion z-test sample size**: Chow et al. "Sample Size Calculations in Clinical Research"
- **Sequential inflation factors**: Pocock (1977), O'Brien & Fleming (1979)
- **Power for two proportions**: `statsmodels.stats.proportion.power_proportions_2indep`
