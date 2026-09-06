# SI-5 v2-4: Cross-Template Experiment Support — Design Specification

**Status**: Draft (for review)
**Date**: 2026-09-05
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3 (Proactive KB), SI-3-v2 (Quality Gates), SI-4 (Cross-Bot), SI-4-v2 (Cross-Template Bridges), SI-5 v1 (A/B Testing), SI-5 v2 (Multi-Armed Bandit), SI-5 v2-3 (Cohort Experiments)
**Base Specs**: 
- `docs/superpowers/specs/2026-08-30-si5-abtesting-design.md` (SI-5 v1)
- `docs/superpowers/specs/2026-09-02-si5-v2-multi-armed-bandit-design.md` (SI-5 v2)
- `docs/superpowers/specs/2026-09-04-si5-v2-3-cohort-experiments-design.md` (SI-5 v2-3)
- `docs/superpowers/specs/2026-08-31-si4-v2-crossbot-quality-design.md` (SI-4 v2)

---

## 0. Purpose & Scope

This document extends **SI-5 v1/v2/v2-3** (A/B Testing + Bandit + Cohort Experiments) with **SI-5 v2-4: Cross-Template Experiment Support**. The v1/v2 framework provides fixed/bandit allocation, sequential testing, and guardrails. v2-3 adds cohort-based assignment. v2-4 adds **cross-template experiment execution** via SI-4 v2 Cross-Template Bridges.

### v1/v2/v2-3 Recap (already implemented)

| Component | Status |
|-----------|--------|
| Experiment entity / variants / assignments / events / results | ✅ |
| Hybrid assignment (bot/user/template) | ✅ |
| Traffic ramp | ✅ |
| Sequential testing (Pocock/O'Brien-Fleming) | ✅ |
| Guardrails (cost/outcome) | ✅ |
| Cost tracking via `AiCostLog` | ✅ |
| Outcome integration (SI-1) | ✅ |
| Lifecycle API | ✅ |
| Bandit allocation (Thompson/UCB/Contextual) | ✅ |
| Cohort experiments (registry, criteria, assignment, analysis) | ✅ |
| Cohort sequential testing + guardrails | ✅ |

### v2-4 Goals (this spec)

| Goal | Success Criteria |
|------|------------------|
| **Cross-template experiment execution** | Single experiment definition runs across multiple templates via CrossTemplateBridge |
| **Bridge-aware assignment** | Assignment engine routes requests through active bridges; canary % respected |
| **Automatic variant propagation** | Winning variants from source template propagate to target templates via bridges |
| **Canary-aware assignment** | Bridge canary % respected during variant selection |
| **Cross-template result aggregation** | Results aggregated per-template + cross-template view |
| **Canary promotion integration** | Bridge canary metrics feed experiment guardrails/analysis |
| **Backward compatibility** | Non-cross-template experiments unchanged; feature flag `CROSS_TEMPLATE_EXPERIMENTS` |

---

## 1. Architecture Extensions

### 1.1 Extended Data Flow (v2-4 additions in **bold**)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    CROSS-TEMPLATE EXPERIMENT FLOW                        │
└─────────────────────────────────────────────────────────────────────────┘

v1/v2/v2-3 FLOW (unchanged):
  Experiment → Assignment Engine → Variant Execution → Outcome/Cost
       │               │                   │                  │
       ▼               ▼                   ▼                  ▼
  ┌─────────┐   ┌──────────────┐   ┌───────────────┐  ┌──────────────┐
  │ Variant │   │ Assignment   │   │ Execution     │  │ Outcome      │
  │ Config  │   │ Engine       │   │ (Prompt/WF/   │  │ Measurement  │
  │         │   │ (bot/user/   │   │  Model)        │  │ (SI-1)       │
  └─────────┘   └──────────────┘   └───────────────┘  └──────────────┘

v2-4 EXTENSIONS (new):
       │
       ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │                    CROSS-TEMPLATE LAYER                           │
  │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐  │
  │  │ CrossTemplate   │  │ Bridge-Aware    │  │ Variant         │  │
  │  │ Bridges         │  │ Assignment      │  │ Propagation     │  │
  │  │ (SI-4 v2)       │  │ Engine          │  │ (Canary % +     │  │
  │  └────────┬────────┘  └────────┬────────┘  │  Version Sync)  │  │
  │           │                   │           └────────┬────────┘  │
  │           │                   ▼                     │           │
  │           │    ┌───────────────────────────────────┐   │
  │           │    │     CROSS-TEMPLATE ASSIGNMENT     │   │
  │           │    │  1. Resolve request template      │   │
  │           │    │  2. Find active bridge(s)         │   │
  │           │    │  3. Apply canary % (holdout)      │   │
  │           │    │  4. Route to target template      │   │
  │           │    │  4. Select variant (source/target)│   │
  │           │    └───────────────────────────────────┘   │
  │           └───────────────────────────────────────────┘   │
  └────────────────────────────────────────────────────────────┘
                              │
                              ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │              CROSS-TEMPLATE RESULT AGGREGATION                    │
  │  - Per-template ExperimentResult (existing)                      │
  │  - Cross-template aggregated view (new)                          │
  │  - Canary metrics from Bridge (rejection rate, latency)          │
  │  - Variant propagation tracking (source → target)                │
  └──────────────────────────────────────────────────────────────────┘
```

### 1.2 New Components

| Component | File | Responsibility |
|-----------|------|----------------|
| **CrossTemplateAssignment** | `src/father/selfimprove/cross_template_assignment.py` | Bridge-aware assignment logic; canary % routing; version sync |
| **CrossTemplateExperiment** | `src/father/selfimprove/cross_template_experiment.py` | Experiment lifecycle hooks for bridge activation/promotion |
| **CrossTemplateAnalysis** | `src/father/selfimprove/cross_template_analysis.py` | Cross-template result aggregation; canary metrics |
| **CrossTemplateScheduler** | `src/father/selfimprove/cross_template_scheduler.py` | Bridge promotion checks; version conflict re-checks |

---

## 2. Data Model Extensions

### 2.1 New Table: `f_cross_bot_experiment_entry`

Links SI-5 experiments to cross-bot KB entries during propagation (per SI-4 v2 §3.8).

```sql
CREATE TABLE f_cross_bot_experiment_entry (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES f_experiments(id),
    crossbot_kb_entry_id BIGINT NOT NULL REFERENCES f_cross_bot_kb_entries(id),
    variant_id BIGINT NOT NULL REFERENCES f_experiment_variants(id),
    bucket VARCHAR(50),           -- assignment bucket (hash-based)
    assignment_type VARCHAR(20),  -- propagated | local | canary
    propagated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome_status VARCHAR(20),   -- answered | unanswered | failed
    outcome_measured_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_cross_bot_exp_entry_exp ON f_cross_bot_experiment_entry(experiment_id);
CREATE INDEX ix_cross_bot_exp_entry_kb ON f_cross_bot_experiment_entry(crossbot_kb_entry_id);
```

### 2.2 Extended Tables (SI-4 v2 §2.2 already defined)

#### `f_cross_bot_experiment` (already exists in `models/father.py:766`)
```python
class CrossBotExperiment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_cross_bot_experiment"
    __table_args__ = (
        UniqueConstraint("template", "name", name="uq_cross_bot_experiment"),
        Index("ix_cross_bot_experiment_template", "template"),
        {"schema": FATHER_SCHEMA},
    )
    template: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    variant_config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    traffic_allocation: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

#### `f_cross_bot_experiment` needs extension for cross-template link:
```sql
ALTER TABLE f_cross_bot_experiment ADD COLUMN source_experiment_id BIGINT REFERENCES f_experiments(id);
ALTER TABLE f_cross_bot_experiment ADD COLUMN bridge_id BIGINT REFERENCES f_cross_template_bridge(id);
```

#### `CrossBotKBEntry` extensions (SI-4 v2 §2.2 Amendments #1, #5, #6):
```python
# Already has (from SI-4 v2):
# - experiment_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("f_cross_bot_experiment.id"))
# - source_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
# - target_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
# - cross_template_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
# - experiment_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("f_experiments.id"))
# - source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
# - source_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
# - propagation_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
```

### 2.3 Experiment Model Extensions (already in v2-3)

```python
# Already added in SI-5 v2-3:
# cohort_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
# cohort_allocation: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
# assignment_ttl_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
# cohort_consistency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

# NEW for v2-4:
cross_template_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)  # single source template
target_templates: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)  # list of target templates
bridge_strategy: Mapped[str | None] = mapped_column(String(20), nullable=True)  # "auto" | "manual" | "canary_only"
propagation_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)  # "immediate" | "canary" | "scheduled"
```

---

## 3. Core Algorithms

### 3.1 Bridge-Aware Assignment Engine

Extends `get_variant_for_request` (SI-5 v1/v2 `assignment.py`) with cross-template routing:

```python
async def get_variant_for_request_cross_template(
    sm: async_sessionmaker,
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg: DatabaseConfig,
) -> ExperimentVariant | None:
    """
    Cross-template aware variant selection.
    
    Flow:
    1. Resolve request template (from BotRegistry)
    2. Check active SI-5 experiments for this template
    4. For each experiment:
       a. If experiment.cross_template_enabled:
          - Find active CrossTemplateBridge(s) for this template
          b. Apply bridge canary % (holdout)
          c. Route to target template variant
       b. Else: use standard SI-5 assignment
    5. Return variant (source or target template variant)
    """
    
    # 1. Resolve bot's actual template
    resolved_template = await _resolve_template(sm, bot_id, template)
    
    # 2. Select relevant running experiments
    experiments = await _select_cross_template_experiments(sm, resolved_template, intent)
    if not experiments:
        return None
    
    for exp in experiments:
        # Check holdout (global + per-template)
        if exp.holdout_percentage > 0:
            if _hash_to_float(f"{exp.id}:holdout:{bot_id}:{user_id}:{session_id}") < exp.holdout_percentage:
                return None
        
        # Check ramp
        if exp.ramp_config and _check_ramp(exp, bot_id, user_id, session_id):
            return None
        
        # NEW: Cross-template assignment
        if exp.cross_template_enabled:
            variant = await _get_cross_template_variant(
                exp, resolved_template, bot_id, user_id, session_id, intent, db_cfg
            )
            if variant:
                return variant
        
        # Fallback to standard assignment (bot > template > user)
        standard_variant = await _standard_assignment(exp, bot_id, user_id, session_id, template, intent, db_cfg)
        if standard_variant:
            return standard_variant
    
    return None
```

### 3.2 Cross-Template Variant Selection

```python
async def _get_cross_template_variant(
    exp: Experiment,
    source_template: str,
    bot_id: str,
    user_id: str,
    session_id: str,
    intent: str,
    db_cfg: DatabaseConfig,
) -> ExperimentVariant | None:
    """
    Select variant for cross-template experiment.
    
    1. Find active bridges for source template
    2. Check if target template is in experiment's target_templates
    3. Apply canary % from bridge
    4. Select variant (source or target template variant)
    """
    if not exp.target_templates:
        return None
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get active bridges for source template
        from src.models.father import CrossTemplateBridge
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == source_template,
                CrossTemplateBridge.status.in_(["active", "canary"]),
                CrossTemplateBridge.target_template.in_(exp.target_templates),
            )
        )
        bridges = list(bridges.scalars().all())
        
        if not bridges:
            return None
        
        # Pick bridge with highest similarity (or first matching)
        bridge = max(bridges, key=lambda b: b.similarity_score or 0)
        
        # Check canary holdout
        if bridge.status == "canary" and bridge.canary_percentage > 0:
            canary_key = f"{exp.id}:bridge:{bridge.id}:{user_id}:{session_id}"
            if _hash_to_float(canary_key) < bridge.canary_percentage:
                return None  # in holdout
        
        # Determine target template
        target_template = bridge.target_template
        
        # Get variant for target template (or source if same)
        target_variant_name = exp.cohort_allocation.get(target_template, {}).get("variant")
        if not target_variant_name and target_template == source_template:
            target_variant_name = exp.traffic_allocation.get("control")
        
        if not target_variant_name:
            # Fallback: find variant by weight
            variants = await _get_variants_for_experiment(exp.id, session)
            if variants:
                # Select by weight
                pass
        
        if target_variant_name:
            variant = await session.scalar(
                select(ExperimentVariant).where(
                    ExperimentVariant.experiment_id == exp.id,
                    ExperimentVariant.name == target_variant_name,
                )
            )
            if variant:
                # Record cross-template assignment
                await _record_cross_template_assignment(exp.id, variant.id, bridge.id, db_cfg)
            return variant
    
    return None
```

### 3.3 Variant Propagation on Experiment Conclusion

When experiment concludes, winning variant propagates via bridges:

```python
async def propagate_winning_variant(
    db_cfg: DatabaseConfig,
    exp_id: int,
    winner_variant_id: int,
) -> None:
    """
    Called from conclude_experiment when winner determined.
    Propagates winning variant to target templates via active bridges.
    """
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        
        winner = await session.get(ExperimentVariant, winner_variant_id)
        if not winner:
            return
        
        # For each active bridge from source template
        from src.models.father import CrossTemplateBridge
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.status == "active",
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
            )
        )
        
        for bridge in bridges.scalars().all():
            # Create or update KB entry in target template with winning variant
            await _propagate_variant_to_target(
                db_cfg=db_cfg,
                bridge=bridge,
                variant_name=winner.name,
                variant_config=winner.config,
                source_template=exp.template,
            )
            
            # Update bridge last_propagated_at
            bridge.last_propagated_at = datetime.now(timezone.utc)
            session.add(bridge)
        
        await session.commit()
```

---

## 4. Cross-Template Result Aggregation

### 4.1 Extended Analysis Module

```python
async def aggregate_results_cross_template(
    exp_id: int,
    window_days: int = 7,
    db_cfg: DatabaseConfig | None = None
) -> dict:
    """
    Returns aggregated results across all templates in experiment.
    
    Returns:
    {
        "source_template": {...ExperimentResults...},
        "target_templates": {
            "template_a": ExperimentResults,
            "template_b": ExperimentResults,
        },
        "cross_template": {
            "variant_propagation": {...},
            "canary_metrics": {...},
            "bridge_health": {...},
        }
    }
    """
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)
    
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp:
            return {}
        
        results = {"source_template": None, "target_templates": {}, "cross_template": {}}
        
        # Source template results (standard aggregation)
        if not exp.cross_template_enabled:
            return await aggregate_results(exp_id, window_days, db_cfg)
        
        # Source template results
        source_results = await aggregate_results_by_template(exp.id, exp.template, window_days, db_cfg)
        results["source_template"] = source_results
        
        # Per-target-template results
        if exp.target_templates:
            for target in exp.target_templates:
                results["target_templates"][target] = await aggregate_results_by_template(
                    exp.id, target, window_days, db_cfg
                )
        
        # Cross-template metrics
        results["cross_template"] = await compute_cross_template_metrics(exp.id, window_days, db_cfg)
        
        return results


async def compute_cross_template_metrics(exp_id: int, window_days: int, db_cfg: DatabaseConfig) -> dict:
    """Compute cross-template specific metrics."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return {}
        
        from src.models.father import CrossBotExperimentEntry, CrossTemplateBridge
        
        # Get all experiment entries across templates
        entries = await session.execute(
            select(CrossBotExperimentEntry).where(
                CrossBotExperimentEntry.experiment_id == exp_id,
            )
        )
        entries = list(entries.scalars().all())
        
        # Canary metrics per bridge
        canary_metrics = {}
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.status.in_(["canary", "active"]),
            )
        )
        for bridge in bridges.scalars().all():
            canary_entries = [e for e in entries if e.assignment_type == "canary" and e.template == bridge.target_template]
            if canary_entries:
                canary_metrics[bridge.target_template] = {
                    "canary_percentage": bridge.canary_percentage,
                    "entries_count": len(canary_entries),
                    "answered": sum(1 for e in canary_entries if e.outcome_status == "answered"),
                    "unanswered": sum(1 for e in canary_entries if e.outcome_status == "unanswered"),
                }
        
        # Variant propagation tracking
        propagated_variants = {}
        for entry in entries:
            if entry.assignment_type == "propagated":
                propagated_variants.setdefault(entry.template, set()).add(entry.variant_id)
        
        return {
            "canary_metrics": canary_metrics,
            "propagated_variants": {k: list(v) for k, v in propagated_variants.items()},
            "total_propagated_entries": sum(len(v) for v in propagated_variants.values()),
        }
```

---

## 5. Bridge Lifecycle Integration with Experiments

### 5.1 Experiment Start → Bridge Canary Activation

```python
async def start_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Activate bridge canary when experiment starts."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        
        from src.models.father import CrossTemplateBridge
        from src.father.selfimprove.cross_template import activate_bridge_canary
        
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status == "paused",
            )
        )
        
        for bridge in bridges.scalars().all():
            # Activate canary with experiment's traffic allocation
            bridge.canary_percentage = exp.traffic_allocation.get("canary", bridge.canary_percentage)
            await activate_bridge_canary(db_cfg, bridge.id)
            
            # Link bridge to experiment
            bridge.ab_experiments_running += 1
            session.add(bridge)
        
        await session.commit()
```

### 5.2 Experiment Pause/Resume → Bridge Pause/Resume

```python
async def pause_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Pause bridge canary when experiment pauses."""
    from src.father.selfimprove.cross_template import activate_bridge_canary  # reuse with status=paused
    # Similar to start but sets bridge.status = "paused"
    pass

async def resume_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Resume bridge canary from saved state."""
    pass

async def conclude_experiment_with_bridges(db_cfg, exp_id: int, winner_variant_id: int) -> None:
    """Propagate winner and conclude bridges."""
    await propagate_winning_variant(db_cfg, exp_id, winner_variant_id)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        
        from src.models.father import CrossTemplateBridge
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
            )
        )
        
        for bridge in bridges.scalars().all():
            bridge.ab_experiments_running = max(0, bridge.ab_experiments_running - 1)
            if bridge.status == "canary":
                bridge.status = "paused"
            session.add(bridge)
        
        await session.commit()
```

---

## 6. API Extensions

### 6.1 Extended Experiment API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/abtest/experiments` | Create experiment with `cross_template_enabled`, `source_template`, `target_templates`, `bridge_strategy` |
| GET | `/abtest/experiments/{id}/results/cross-template` | Segmented results by template + cross-template metrics |
| GET | `/abtest/experiments/{id}/bridges` | List active bridges for experiment |
| POST | `/abtest/experiments/{id}/bridges/{bridge_id}/promote` | Promote bridge canary from experiment context |

### 6.2 Cross-Bot Experiment Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/abtest/cross-bot/experiments` | List cross-bot experiments |
| POST | `/abtest/cross-bot/experiments` | Create cross-bot experiment (links SI-5 experiment + bridges) |
| GET | `/abtest/cross-bot/experiments/{id}/entries` | List `f_cross_bot_experiment_entry` entries |
| GET | `/abtest/cross-bot/experiments/{id}/propagation` | View variant propagation status |

---

## 7. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `CROSS_TEMPLATE_EXPERIMENTS` | `false` | Master switch for cross-template experiments |
| `CROSS_TEMPLATE_CANARY_DEFAULT` | `0.1` | Default canary % for experiment bridges |
| `CROSS_TEMPLATE_PROPAGATION_MODE` | `canary` | `immediate` \| `canary` \| `scheduled` |
| `CROSS_TEMPLATE_VERSION_SYNC` | `true` | Auto-sync template versions on bridge creation |

---

## 8. Migration Order

1. `006_add_cross_bot_experiment_entry.py` — new table `f_cross_bot_experiment_entry`
2. `007_extend_cross_bot_experiment.py` — add `source_experiment_id`, `bridge_id` to `f_cross_bot_experiment`
3. `008_extend_experiment_cross_template.py` — add cross-template columns to `f_experiments`
4. `009_extend_crossbot_kb_entry_experiment.py` — add `source_template_version`, `target_template_version`, `experiment_id` columns to `f_cross_bot_kb_entries`

---

## 9. Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: bridge-aware assignment | Canary routing, version sync, target template routing |
| Unit: variant propagation | Winner propagation via bridges, version sync |
| Unit: cross-template aggregation | Per-template + cross-template metrics |
| Integration: full lifecycle | Create exp → start → assign → conclude → propagate |
| Integration: canary promotion | Bridge canary → experiment guardrail → promote/fail |
| Integration: cross-template consistency | Same user → same cohort across templates |
| Integration: version conflict | Template version mismatch → bridge pause |

---

## 10. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-09-05-si5-v2-4-cross-template-experiments-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**

---

## 11. Enhanced Safety Features (Added per Review)

### 11.1 Bridge Capacity & Rate Limiting

Add capacity limits to `CrossTemplateBridge` to prevent bridge starvation and isolate failures:

```python
# In CrossTemplateBridge model (add to model definition):
max_concurrent_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
max_rps: Mapped[int | None] = mapped_column(Integer, nullable=True)  # requests/sec, None = unlimited
current_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
current_rps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
last_rps_reset: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

**Assignment engine enforcement:**
```python
async def _check_bridge_capacity(bridge: CrossTemplateBridge) -> bool:
    """Check if bridge can accept another experiment/request."""
    # Check concurrent experiments
    if bridge.current_experiments >= bridge.max_concurrent_experiments:
        return False
    
    # Check RPS limit (reset counter per minute)
    now = datetime.now(timezone.utc)
    if bridge.last_rps_reset < datetime.now(timezone.utc).replace(second=0, microsecond=0):
        bridge.current_rps = 0
        bridge.last_rps_reset = now
    
    if bridge.max_rps and bridge.current_rps >= bridge.max_rps:
        return False
    
    bridge.current_rps += 1
    return True
```

**Per-bridge guardrails** (extend `check_guardrails`):
```python
async def check_bridge_guardrails(bridge_id: int) -> GuardrailResult:
    """Evaluate cost/outcome guardrails per bridge."""
    # Get bridge metrics from f_cross_bot_experiment_entry
    # Evaluate cost threshold: if variant cost > threshold * control_cost → pause bridge
    # Evaluate outcome: if outcome_status == "worsened" AND p < 0.1 → pause bridge
    # Return GuardrailResult with bridge_id
    pass
```

---

### 11.2 Experiment Pause → Bridge Pause with In-Flight Drain

When experiment pauses, bridge canary pauses **after in-flight requests complete**:

```python
async def pause_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Pause bridge canary when experiment pauses, with in-flight drain."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        
        from src.models.father import CrossTemplateBridge
        
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status == "canary",
            )
        )
        
        for bridge in bridges.scalars().all():
            # Signal bridge to stop accepting new requests
            bridge.status = "draining"
            session.add(bridge)
        
        await session.commit()
        
        # Wait for in-flight requests to complete (drain)
        # Track via f_cross_bot_experiment_entry: wait until no entries with 
        # assignment_type="canary" and propagated_at > pause_time
        await _drain_bridge_in_flight(bridge.id, db_cfg)
        
        # Now fully pause
        async with sm() as session:
            for bridge in bridges.scalars().all():
                bridge.status = "paused"
                session.add(bridge)
            await session.commit()


async def _drain_bridge_in_flight(bridge_id: int, db_cfg: DatabaseConfig, timeout_seconds: int = 30) -> None:
    """Wait for in-flight canary requests to complete."""
    sm = get_sessionmaker(db_cfg)
    start = time.time()
    
    while time.time() - start < timeout_seconds:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            from src.models.father import CrossBotExperimentEntry
            in_flight = await session.scalar(
                select(func.count(CrossBotExperimentEntry.id)).where(
                    CrossBotExperimentEntry.bridge_id == bridge_id,
                    CrossBotExperimentEntry.assignment_type == "canary",
                    CrossBotExperimentEntry.outcome_status.is_(None),  # not yet measured
                )
            )
            if in_flight == 0:
                return
        await asyncio.sleep(0.5)
    
    logger.warning(f"Bridge {bridge_id} drain timeout after {timeout_seconds}s")
```

**Resume** restores canary from drained state:
```python
async def resume_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Resume bridge canary from drained state."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status == "paused",
            )
        )
        
        for bridge in bridges.scalars().all():
            bridge.status = "canary"
            session.add(bridge)
        
        await session.commit()
```

---

### 11.3 Variant Rollback / Retraction Endpoint

**API Endpoint:**
```bash
POST /abtest/experiments/{id}/bridges/{bridge_id}/retract
```

**Implementation:**
```python
async def retract_propagated_variant(
    db_cfg: DatabaseConfig,
    exp_id: int,
    bridge_id: int,
    reason: str = "manual_retract",
) -> dict:
    """
    Retract propagated variant from target template.
    Used when propagated variant degrades metrics post-promotion.
    """
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get bridge
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        if not bridge:
            raise ValueError(f"Bridge {bridge_id} not found")
        
        # Get experiment
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            raise ValueError("Experiment not cross-template enabled")
        
        # Find propagated variant in target template
        from src.models.father import CrossBotKBEntry, CrossBotKBEntry
        target_template = bridge.target_template
        
        # Find propagated KB entries from this experiment via this bridge
        propagated = await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == target_template,
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
                CrossBotKBEntry.propagation_active.is_(True),
            )
        )
        
        retracted_count = 0
        for entry in propagated.scalars().all():
            # Mark as retracted
            entry.propagation_active = False
            entry.metadata = {
                **(entry.metadata or {}),
                "retracted_at": datetime.now(timezone.utc).isoformat(),
                "retraction_reason": reason,
                "retracted_by": "system",
            }
            retracted_count += 1
        
        # Also update bridge log
        session.add(CrossTemplateBridgeLog(
            bridge_id=bridge_id,
            action="variant_retracted",
            source_template=bridge.source_template,
            target_template=bridge.target_template,
            log_metadata={"reason": reason, "retracted_count": retracted_count},
            changed_by="system",
        ))
        
        await session.commit()
        
        # Trigger re-evaluation: target template will now fall back to local KB or next bridge
        return {
            "status": "retracted",
            "bridge_id": bridge_id,
            "target_template": target_template,
            "retracted_count": retracted_count,
        }


# API endpoint
async def retract_propagated_variant_handler(request: web.Request) -> web.Response:
    try:
        exp_id = int(request.match_info["id"])
        bridge_id = int(request.match_info["bridge_id"])
        data = await request.json()
        reason = data.get("reason", "manual_retract")
        
        result = await retract_propagated_variant(
            request.app["db_cfg"], exp_id, bridge_id, reason
        )
        return web.json_response({"status": "ok", **result})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

**API Route Registration:**
```python
# In setup_routes():
app.router.add_post(
    "/abtest/experiments/{exp_id}/bridges/{bridge_id}/retract",
    retract_propagated_variant_handler
)
```

---

### 11.4 Bridge Capacity & Per-Bridge Guardrails (Extended)

```python
# Extended CrossTemplateBridge model (add to model definition):
class CrossTemplateBridge(Base, IdentifiedMixin, TimestampMixin):
    # ... existing fields ...
    
    # Capacity limits
    max_concurrent_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_rps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_rps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_rps_reset: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    
    # Per-bridge guardrail config
    guardrail_cost_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    guardrail_outcome_p_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.1)
    guardrail_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

# Per-bridge guardrail check (extends guardrails.py)
async def check_bridge_guardrails(bridge_id: int, db_cfg: DatabaseConfig) -> GuardrailResult:
    """Evaluate cost/outcome guardrails per bridge."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        if not bridge or not bridge.guardrail_enabled:
            return GuardrailResult(paused=False, reason=None, bridge_id=bridge_id)
        
        # Get bridge-specific config
        cost_multiplier = bridge.guardrail_cost_multiplier
        p_threshold = bridge.guardrail_outcome_p_threshold
        
        # Get bridge metrics from recent experiment entries
        cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
        from src.models.father import CrossBotExperimentEntry, AiCostLog
        
        # Cost check: bridge variant cost > multiplier * control cost
        cost_result = await session.execute(
            select(
                func.coalesce(func.sum(AiCostLog.cost), 0.0).label("total_cost"),
                func.count(AiCostLog.id).label("count"),
            ).join(CrossBotExperimentEntry, AiCostLog.crossbot_experiment_entry_id == CrossBotExperimentEntry.id)
            .where(
                CrossBotExperimentEntry.bridge_id == bridge_id,
                AiCostLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=1),
            )
        )
        total_cost, count = cost_result.one()
        
        # Outcome check: if any variant in bridge has outcome_status == "worsened" with p < threshold
        # ... similar logic ...
        
        if paused:
            return GuardrailResult(paused=True, reason=reason, bridge_id=bridge_id)
        
        return GuardrailResult(paused=False, bridge_id=bridge_id)
```

**Scheduler integration** (in `cohort_scheduler.py` or new `cross_template_scheduler.py`):
```python
async def cron_bridge_guardrails(app) -> None:
    """Check per-bridge guardrails every 5 minutes."""
    if not _env_bool("CROSS_TEMPLATE_EXPERIMENTS", False):
        return
    
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.guardrail_enabled.is_(True),
                CrossTemplateBridge.status.in_(["active", "canary"]),
            )
        )
        
        for bridge in bridges.scalars().all():
            result = await check_bridge_guardrails(bridge.id, db_cfg)
            if result.paused:
                # Pause bridge
                bridge.status = "paused"
                bridge.guardrail_paused_at = datetime.now(timezone.utc)
                bridge.guardrail_pause_reason = result.reason
                session.add(bridge)
                logger.warning(f"Bridge {bridge.id} paused by guardrail: {result.reason}")
        
        await session.commit()
```

**Register in `routes/__init__.py`:**
```python
if app.get("cohort_enabled", False):
    run_daily_at("03:30", lambda: cron_cohort_reeval(app))
    run_daily_at("04:00", lambda: cron_cohort_health(app))

if app.get("cross_template_enabled", False):
    run_every_minutes(5, lambda: cron_bridge_guardrails(app))  # every 5 min
    run_daily_at("03:30", lambda: cron_cohort_reeval(app))
    run_daily_at("04:00", lambda: cron_cohort_health(app))
```

---

### 11.5 Version Conflict → Auto-Pause Experiment

```python
async def cron_cross_template_version_check(app) -> None:
    """Check template version conflicts hourly; pause affected experiments."""
    if not _env_bool("CROSS_TEMPLATE_EXPERIMENTS", False):
        return
    
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return
    
    from src.father.selfimprove.cross_template import check_template_version_conflict
    from src.models.father import CrossTemplateBridge, Experiment
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.status.in_(["active", "canary"]),
            )
        )
        
        for bridge in bridges.scalars().all():
            conflicts = await check_template_version_conflict(db_cfg, bridge.id)
            if conflicts:
                # Pause affected experiments
                experiments = await session.execute(
                    select(Experiment).where(
                        Experiment.cross_template_enabled.is_(True),
                        Experiment.source_template == bridge.source_template,
                        Experiment.target_templates.contains([bridge.target_template]),
                        Experiment.status == "running",
                    )
                )
                
                for exp in experiments.scalars().all():
                    exp.status = "paused"
                    exp.pause_reason = f"template_version_conflict: {conflicts}"
                    session.add(exp)
                    
                    # Also pause bridge
                    bridge.status = "paused"
                    bridge.pause_reason = f"version_conflict: {conflicts}"
                    session.add(bridge)
                    
                    logger.warning(
                        f"Paused experiment {exp.id} and bridge {bridge.id} "
                        f"due to template version conflict: {conflicts}"
                    )
        
        await session.commit()
```

**Register in scheduler:**
```python
if app.get("cross_template_enabled", False):
    run_hourly(lambda: cron_cross_template_version_check(app))
```

---

### 11.6 Migration Updates

**Extended CrossTemplateBridge migration (add to `005_add_cohort_extensions.py` or new migration):**

```python
def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    
    # Add capacity columns
    with op.batch_alter_table("f_cross_template_bridge", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("max_concurrent_experiments", sa.Integer(), nullable=False, server_default="3"))
        batch_op.add_column(sa.Column("max_rps", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("current_experiments", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("current_rps", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("last_rps_reset", sa.DateTime(timezone=True), server_default=sa.func.now()))
        
        # Guardrail config
        batch_op.add_column(sa.Column("guardrail_cost_multiplier", sa.Float(), nullable=False, server_default="2.0"))
        batch_op.add_column(sa.Column("guardrail_outcome_p_threshold", sa.Float(), nullable=False, server_default="0.1"))
        batch_op.add_column(sa.Column("guardrail_enabled", sa.Boolean(), nullable=False, server_default="true"))
        batch_op.add_column(sa.Column("guardrail_paused_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("guardrail_pause_reason", sa.String(200), nullable=True))
```

**New migration for bridge logs (variant retracted):**
```python
# In 006_add_cross_bot_experiment_entry.py or new migration
def upgrade():
    # Add "variant_retracted" action to f_cross_template_bridge_log check constraint
    pass
```

---

### 11.7 Updated API Routes

```python
# In src/father/routes/cohort_api.py (or new cross_template_api.py)

# Bridge capacity check in assignment
# (handled in assignment engine, not API)

# Variant rollback endpoint
app.router.add_post(
    "/abtest/experiments/{exp_id}/bridges/{bridge_id}/retract",
    retract_propagated_variant_handler
)

# Bridge guardrails manual check
app.router.add_post(
    "/abtest/bridges/{bridge_id}/guardrails/check",
    check_bridge_guardrails_handler
)

# Bridge capacity status
app.router.add_get(
    "/abtest/bridges/{bridge_id}/capacity",
    get_bridge_capacity_handler
)
```

---

## 12. Updated Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: bridge capacity enforcement | Max concurrent experiments, RPS limit, drain behavior |
| Unit: bridge guardrails | Cost/outcome threshold triggers pause |
| Unit: version conflict auto-pause | Experiment + bridge paused on version mismatch |
| Unit: variant rollback | Propagated variant retracted, KB updated |
| Integration: pause with drain | In-flight requests complete before pause |
| Integration: guardrail auto-pause | Bridge paused when cost/outcome threshold breached |
| Integration: version conflict cascade | Version mismatch → experiment + bridge paused |
| Integration: variant retraction | Propagated variant removed, target template falls back |

---

## 13. Updated Migration Order

1. `006_add_cross_bot_experiment_entry.py` — new table `f_cross_bot_experiment_entry`
2. `007_extend_cross_bot_experiment.py` — add `source_experiment_id`, `bridge_id` to `f_cross_bot_experiment`
3. `008_extend_experiment_cross_template.py` — add cross-template columns to `f_experiments`
4. `009_extend_crossbot_kb_entry_experiment.py` — add version columns to `f_cross_bot_kb_entries`
5. `010_extend_cross_template_bridge.py` — add capacity/guardrail columns to `f_cross_template_bridge`

---

## 14. Approval Gate

> **Spec updated with safety enhancements. Please review the additions (Sections 11.1-11.7) and let me know if you want any changes before we proceed to the implementation plan.**
