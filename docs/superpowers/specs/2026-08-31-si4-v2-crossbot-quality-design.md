# SI-4-v2: Cross-Bot Quality Gates, Approval Workflow & Analytics — Design Spec

**Status**: Draft (v2 — improved, for review)
**Date**: 2026-08-31
**Prerequisites**: SI-1 (OutcomeTracker + Per-Bot Cost `2026-08-31-si1-perbot-cost-amendment-design.md`), SI-2 (Auto-approve `2026-08-28-si2-autoapprove-design.md`), SI-3/v2 (Proactive KB with quality gates `2026-08-31-si3-v2-proactive-kb-quality-design.md`), SI-4 (Cross-Bot Pattern Mining — done `2026-08-29-si4-crossbot-patternmining-design.md`), SI-5 (A/B Testing `2026-08-30-si5-abtesting-design.md`)
**Base Spec**: `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md` (SI-4 v1)
**Amendments to v1**: marked **[AMENDMENT]** where they change opened v1 decisions

---

## 0. Purpose & Scope

This document extends **SI-4 v1** (Cross-Bot Pattern Mining — implemented 2026-08-30, commits `f49a243..6a85473`) with **v2 quality gates, approval workflow, and analytics**.

### v1 Recap (already implemented)
| Component | Status | Key Tables |
|-----------|--------|------------|
| Pattern Mining | ✅ | `f_cross_bot_patterns` |
| Missing Service Detection | ✅ | `f_missing_service_candidates` |
| KB Propagation Engine | ✅ | `f_cross_bot_kb_entries` |
| Conflict Resolution (weighted) | ✅ | `f_cross_bot_conflicts` |
| Template Versioning | ✅ | `template_version` on KB |
| BotRegistry extensions | ✅ | `cross_learning_enabled`, `industry_category` |
| KnowledgeBase extensions | ✅ | `cross_bot_source`, `source_template`, `source_bot_id`, `template_version` |
| Cron job (04:00 UTC) | ✅ | `mine_patterns` + `propagate` |

### v2 Goals (this spec)

| Goal | Success Criteria |
|------|------------------|
| **Privacy granular controls** | Per-bot opt-in/opt-out per data type (KB, schedule, missing services); per-template opt-out; **explicit owner consent flow (opt-in, §3.11)**; audit log |
| **Quality/approval workflow** | Propagated KB answers go through confidence gate (reuse SI-3-v2 thresholds); Owner/Godfather review queue for low-confidence; auto-approve for high-confidence |
| **Weighted learning metrics** | Confidence score per propagated entry (0.0–1.0) combining: source confidence, appointment volume, cross-bot agreement, template stability |
| **Analytics dashboard** | Godfather UI: cross-bot KB health, propagation stats, conflict rate, missing service funnel, template comparison |
| **Cross-template learning** | Bridge templates within same `industry_category` (beauty → barber, medical → dental) with configurable similarity threshold; **canary rollout (§3.3); template-version conflict handling (§3.9)** |
| **ML conflict resolution** | Train classifier on resolved conflicts → predict resolution for new conflicts; fallback to weighted voting; **model versioning + feature store (§3.4)** |

### v2 Operational Diligence (added in this improvement pass)

The following operational concerns were raised during design review and are addressed in this spec (each with cross-references to where the dependency exists in prior work):

| # | Concern | Where addressed | Depends on (existing design) |
|---|---------|-----------------|------------------------------|
| 1 | Unified daily digest (SI-3 + SI-4 in one) | §3.2, §6 | SI-3-v2 §3.6 (06:00 digest) |
| 2 | Rollback / revocation of propagated KB answers | §3.6 | **NEW**; no prior design |
| 3 | Cost tracking for cross-bot LLM calls (per template) | §3.7 | SI-1 cost amendment §4 (AiCostLog.bot_id) |
| 4 | Canary rollout for cross-template bridges | §3.3 | **NEW**; extends v1 `CrossTemplateBridge` |
| 5 | A/B test integration (SI-5) for propagated answers | §3.8 | SI-5 abtesting design §2 (Experiment/Assignment) |
| 6 | ML model versioning & feature store | §3.4 | **NEW**; extends v1 conflict resolution |
| 7 | Template versioning conflict handling | §3.9 | v1 `template_version` on KB |
| 8 | Rate limiting / backpressure for propagation | §3.10 | **NEW**; operational |
| 9 | Privacy consent flow (opt-in) | §3.11 | **NEW**; regulatory (GDPR-style) |
| 10 | Operational runbooks | §12 | **NEW**; operational playbooks |
| 11 | Central audit log for all cross-bot actions | §3.12 | **NEW**; extends SI-3-v2 review audit |
| 12 | Explicit cross-references to existing designs | §10 | All |

---

## 1. Architecture Extensions

### 1.1 Extended Data Flow (v2 additions in **bold**)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    CROSS-BOT v2 PIPELINE (adds to v1 flow)                      │
└─────────────────────────────────────────────────────────────────────────────────┘

v1 FLOW (unchanged):
  QuestionLog → Pattern Mining → CrossBotPattern → Pattern Evaluation
                                                              │
                                              ┌───────────────┼───────────────┐
                                              ▼               ▼               ▼
                                       Missing Svc      KB Propagation    Schedule
                                       Detection        (v1)              Mining
                                              │               │               │
                                              ▼               ▼               ▼
                                       ┌─────────────────────────────────────────┐
                                       │         Propagation Engine (v1)         │
                                       │  - Opt-out check                        │
                                       │  - Template version check               │
                                       │  - Conflict resolution (weighted)       │
                                       │  - Upsert KB / MissingService / Schedule│
                                       └─────────────────────────────────────────┘

v2 EXTENSIONS (new):
                                       ┌─────────────────────────────────────────┐
                                       │      QUALITY GATE (SI-3-v2 reuse)       │
                                       │  - Confidence >= AUTO (0.7) → auto-prop │
                                       │  - REVIEW (0.4–0.7) → review queue      │
                                       │  - FAIL (<0.4) → dead_letter            │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      APPROVAL WORKFLOW                  │
                                       │  - Owner review (per bot)               │
                                       │  - Godfather review (global)            │
                                       │  - Telegram inline: ✅/✏️/❌            │
                                       │  - UNIFIED DAILY DIGEST (SI-3+SI-4)     │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      CROSS-TEMPLATE LEARNING            │
                                       │  - industry_category grouping           │
                                       │  - Similarity threshold (config)        │
                                       │  - CANARY rollout (% of target bots)    │
                                       │  - template-version conflict check      │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      ML CONFLICT RESOLUTION             │
                                       │  - Training data: resolved conflicts    │
                                       │  - Features: answer similarity, volume, │
                                       │    source confidence, template stability│
                                       │  - MODEL VERSIONING + feature store     │
                                       │  - Predict: auto_weighted / manual      │
                                       │  - Fallback: v1 weighted voting         │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      ANALYTICS DASHBOARD (Godfather)    │
                                       │  - Cross-bot KB health score            │
                                       │  - Propagation rate / latency           │
                                       │  - Conflict rate & resolution time      │
                                       │  - Missing service funnel               │
                                       │  - Template comparison matrix           │
                                       │  - COST PER TEMPLATE (SI-1)             │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      OPERATIONS (new)                   │
                                       │  - ROLLBACK propagate / revoke          │
                                       │  - AUDIT LOG (all cross-bot actions)    │
                                       │  - RATE LIMIT / backpressure            │
                                       │  - A/B experiment assignments (SI-5)    │
                                       └─────────────────────────────────────────┘
```

### 1.2 New Components

| Component | File | Responsibility | Depends on |
|-----------|------|----------------|------------|
| **Quality Gate** | `src/father/selfimprove/crossbot_quality.py` | Reuse SI-3-v2 thresholds; evaluate propagated KB confidence | SI-3-v2 §3.1 |
| **Approval Workflow** | `src/father/selfimprove/crossbot_review.py` | Review queue, Owner/Godfather actions, **unified daily digest** | SI-3-v2 §3.6, §3.2 |
| **Cross-Template Bridge** | `src/father/selfimprove/cross_template.py` | industry_category grouping, similarity matching, KB bridging, **canary**, **version conflict** | v1 §3 + NEW |
| **ML Conflict Resolver** | `src/father/selfimprove/ml_conflict_resolver.py` | Train/predict conflict resolution; fallback to weighted; **model versioning** | v1 §3 + NEW |
| **Analytics Aggregator** | `src/father/selfimprove/crossbot_analytics.py` | Daily metrics computation for dashboard; **cost per template** | SI-1 §4 |
| **Privacy Controls** | `src/father/selfimprove/privacy_controls.py` | Per-bot/per-template opt-in flags, **consent flow**, audit logging | SI-1 per-bot scoping |
| **Rollback / Revocation** | `src/father/selfimprove/crossbot_rollback.py` | Revoke propagated KB entries; audit trail | NEW |
| **Audit Log** | `src/father/selfimprove/crossbot_audit.py` | Central audit for all cross-bot actions | NEW |
| **Rate Limiter** | `src/father/selfimprove/crossbot_rate_limit.py` | Per-bot/per-template propagation throttling, backoff, dead-letter | NEW |

---

## 2. Data Model Extensions

### 2.1 Existing v1 Tables (reference only — already migrated)

- `f_cross_bot_patterns`
- `f_missing_service_candidates`
- `f_cross_bot_kb_entries`
- `f_cross_bot_conflicts`
- `bot_registry` (+ `cross_learning_enabled`, `industry_category`)
- `knowledge_base` (+ `cross_bot_source`, `source_template`, `source_bot_id`, `template_version`)

### 2.2 v2 New Tables (Father Schema)

#### `CrossBotQualityGate` — quality evaluation per propagation candidate
```sql
CREATE TABLE f_cross_bot_quality_gate (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    candidate_id BIGINT NOT NULL,              -- references f_cross_bot_kb_entries.id
    confidence FLOAT NOT NULL,                 -- combined confidence 0.0–1.0
    confidence_breakdown JSONB NOT NULL,       -- {source_conf: 0.8, volume_weight: 0.15, agreement: 0.05, template_stability: 0.0}
    gate_status VARCHAR(20) NOT NULL,          -- auto_propagate, review, failed
    auto_threshold FLOAT NOT NULL DEFAULT 0.7,
    review_threshold FLOAT NOT NULL DEFAULT 0.4,
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (template, question_hash)
);
```

#### `CrossBotReviewQueue` — review items for propagated KB
```sql
CREATE TABLE f_cross_bot_review_queue (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    question_text TEXT NOT NULL,
    answer_text TEXT NOT NULL,
    intent VARCHAR(50) NOT NULL,
    source_bot_id VARCHAR(255) NOT NULL,
    confidence FLOAT NOT NULL,
    confidence_breakdown JSONB,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- pending, processing, approved, rejected, edited, expired
    reviewed_by VARCHAR(50),                -- owner, godfather
    reviewed_at TIMESTAMPTZ,
    edited_answer TEXT,
    review_notes TEXT,
    target_bots JSONB,                      -- bot_ids this applies to
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '7 days')
);
CREATE INDEX ix_cross_bot_review_queue_status ON f_cross_bot_review_queue(status);
CREATE INDEX ix_cross_bot_review_queue_template ON f_cross_bot_review_queue(template);
```

#### `CrossTemplateBridge` — cross-template KB sharing
```sql
CREATE TABLE f_cross_template_bridge (
    id BIGSERIAL PRIMARY KEY,
    source_template VARCHAR(255) NOT NULL,
    target_template VARCHAR(255) NOT NULL,
    industry_category VARCHAR(100) NOT NULL,
    similarity_score FLOAT NOT NULL,          -- 0.0–1.0 (config threshold default 0.85)
    kb_entries_bridged INT NOT NULL DEFAULT 0,
    -- [IMPROVEMENT #7] Template version at bridge time; conflict if source version differs now
    source_template_version VARCHAR(50),  -- [AMENDMENT #6] VARCHAR(50) matches knowledge_base.template_version
    target_template_version VARCHAR(50),  -- [AMENDMENT #6]
    canary_percentage FLOAT NOT NULL DEFAULT 0.0,   -- [IMPROVEMENT #4] 0.0–1.0
    canary_active_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'paused',   -- active, paused, disabled, canary
    last_bridge_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_template, target_template)
);
```

#### `ConflictResolutionTraining` — ML training data
```sql
CREATE TABLE f_conflict_resolution_training (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    features JSONB NOT NULL,                  -- {answer_similarity: 0.92, volume_ratio: 0.3, source_conf: 0.8, template_stability: 0.95}
    resolution VARCHAR(50) NOT NULL,          -- auto_weighted, manual, auto_first
    resolved_answer TEXT,
    resolved_by VARCHAR(50),                  -- auto, owner_id, godfather
    is_training_data BOOLEAN NOT NULL DEFAULT TRUE,
    -- [IMPROVEMENT #6] Model lineage
    model_version VARCHAR(50),                -- which model trained on this row
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `CrossBotAnalyticsDaily` — pre-aggregated daily metrics
```sql
CREATE TABLE f_cross_bot_analytics_daily (
    id BIGSERIAL PRIMARY KEY,
    date DATE NOT NULL,
    template VARCHAR(255) NOT NULL,
    industry_category VARCHAR(100),
    patterns_mined INT NOT NULL DEFAULT 0,
    kb_propagated INT NOT NULL DEFAULT 0,
    kb_auto_propagated INT NOT NULL DEFAULT 0,
    kb_reviewed INT NOT NULL DEFAULT 0,
    kb_approved INT NOT NULL DEFAULT 0,
    kb_rejected INT NOT NULL DEFAULT 0,
    conflicts_detected INT NOT NULL DEFAULT 0,
    conflicts_auto_resolved INT NOT NULL DEFAULT 0,
    conflicts_manual INT NOT NULL DEFAULT 0,
    missing_services_detected INT NOT NULL DEFAULT 0,
    missing_services_propagated INT NOT NULL DEFAULT 0,
    avg_propagation_latency_hours FLOAT,
    avg_confidence FLOAT,
    cross_template_bridges INT NOT NULL DEFAULT 0,
    -- [IMPROVEMENT #3] Cost tracking (SI-1)
    cost_llm_tokens INT NOT NULL DEFAULT 0,          -- cross-bot system aggregate
    cost_llm_usd FLOAT NOT NULL DEFAULT 0.0,
    cost_auto_llm_tokens INT NOT NULL DEFAULT 0,     -- [AMENDMENT #8] definition below
    cost_auto_llm_usd FLOAT NOT NULL DEFAULT 0.0,
    -- [IMPROVEMENT #5] A/B experiment linkage
    ab_experiments_running INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (date, template)
);
```

#### `PrivacyControl` — per-bot/per-template opt-in
```sql
CREATE TABLE f_privacy_control (
    id BIGSERIAL PRIMARY KEY,
    bot_id VARCHAR(255),                      -- NULL = template-level
    template VARCHAR(255) NOT NULL,
    data_type VARCHAR(50) NOT NULL,           -- kb_propagation, schedule_mining, missing_service_detection
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    -- [IMPROVEMENT #9] Explicit consent model (opt-in)
    owner_consent BOOLEAN NOT NULL DEFAULT FALSE,  -- explicit owner consent REQUIRED before enabled can be TRUE
    consent_source VARCHAR(50),               -- telegram_command, web_ui, migration
    consent_changed_by VARCHAR(255),          -- user handle / bot id
    consented_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    audit_ref BIGINT                          -- FK to f_cross_bot_audit_log.id (last change)
);
CREATE UNIQUE INDEX uq_privacy_control ON f_privacy_control(bot_id, template, data_type);
```

#### `CrossBotPropagationLog` — [IMPROVEMENT #2] full propagation ledger for rollback
```sql
CREATE TABLE f_cross_bot_propagation_log (
    id BIGSERIAL PRIMARY KEY,
    crossbot_kb_entry_id BIGINT NOT NULL REFERENCES f_cross_bot_kb_entries(id),
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    target_bot_ids JSONB NOT NULL,            -- all bots this propagation reached
    propagation_type VARCHAR(20) NOT NULL,    -- same_template, cross_template, canary
    source_bot_id VARCHAR(255),
    answer_text TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',  -- active, revoked
    revoked_at TIMESTAMPTZ,
    revoked_by VARCHAR(50),                   -- owner, godfather, auto
    revoke_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_cross_bot_propagation_log_entry ON f_cross_bot_propagation_log(crossbot_kb_entry_id);
CREATE INDEX ix_cross_bot_propagation_log_status ON f_cross_bot_propagation_log(status);
```

#### `CrossTemplateBridgeLog` — [IMPROVEMENT #4] canary/interaction history
```sql
CREATE TABLE f_cross_template_bridge_log (
    id BIGSERIAL PRIMARY KEY,
    bridge_id BIGINT NOT NULL REFERENCES f_cross_template_bridge(id),
    action VARCHAR(20) NOT NULL,              -- created, canary_started, canary_full, paused, disabled, version_conflict
    source_template VARCHAR(255) NOT NULL,
    target_template VARCHAR(255) NOT NULL,
    source_template_version VARCHAR(50),  -- [AMENDMENT #6]
    target_template_version VARCHAR(50),  -- [AMENDMENT #6]
    metadata JSONB,
    changed_by VARCHAR(50),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `AIExperimentSQLBridge` — [IMPROVEMENT #5] A/B experiment↔propagation bridge (SI-5)
```sql
CREATE TABLE f_cross_bot_experiment (
    id BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL,            -- FK to SI-5 f_experiments(id)
    crossbot_kb_entry_id BIGINT NOT NULL REFERENCES f_cross_bot_kb_entries(id),
    variant_id BIGINT,                        -- FK to SI-5 f_experiment_variants(id)
    template VARCHAR(255) NOT NULL,
    bucket VARCHAR(20) NOT NULL,              -- propagated, local
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (experiment_id, crossbot_kb_entry_id)
);
```

#### `ConflictModelRegistry` — [IMPROVEMENT #6] model versioning
```sql
CREATE TABLE f_conflict_model_registry (
    id BIGSERIAL PRIMARY KEY,
    model_version VARCHAR(50) NOT NULL UNIQUE,   -- v1.2.3 / sha256 hash
    trained_at TIMESTAMPTZ NOT NULL,
    training_rows INT NOT NULL,
    model_path VARCHAR(255) NOT NULL,            -- models/conflict_resolver_vX.pkl
    feature_version VARCHAR(50),                 -- feature-store version
    status VARCHAR(20) NOT NULL DEFAULT 'candidate',  -- candidate, champion, challenger, archived
    accuracy FLOAT,
    champion_from TIMESTAMPTZ,
    metrics JSONB,                               -- {precision, recall, f1, confusion_matrix}
    -- [IMPROVEMENT #7] param linkage
    cross_template_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `CrossBotRateLimitState` — [IMPROVEMENT #8] per-bot rate-limit state
```sql
CREATE TABLE f_cross_bot_rate_limit_state (
    id BIGSERIAL PRIMARY KEY,
    bot_id VARCHAR(255) NOT NULL,
    template VARCHAR(255) NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    operations_count INT NOT NULL DEFAULT 0,     -- propagations in window
    bytes_in INT NOT NULL DEFAULT 0,
    last_operation_at TIMESTAMPTZ,
    dead_letter_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (bot_id, template, window_start)
);
```

#### `CrossBotAuditLog` — [IMPROVEMENT #11] central audit
```sql
CREATE TABLE f_cross_bot_audit_log (
    id BIGSERIAL PRIMARY KEY,
    actor_type VARCHAR(20) NOT NULL,          -- auto, owner, godfather, system
    actor_id VARCHAR(255),
    action VARCHAR(50) NOT NULL,              -- bridge_created, bridge_disabled, privacy_changed,
                                              -- propagation_revoked, conflict_manual_resolved, model_deployed, ...
    entity_type VARCHAR(50) NOT NULL,         -- cross_template_bridge, privacy_control, crossbot_kb_entry, ...
    entity_id BIGINT,
    before JSONB,                             -- state before (for toggles)
    after JSONB,                              -- state after
    reason TEXT,
    bot_id VARCHAR(255),
    template VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_cross_bot_audit_entity ON f_cross_bot_audit_log(entity_type, entity_id);
CREATE INDEX ix_cross_bot_audit_actor ON f_cross_bot_audit_log(actor_type, actor_id);
CREATE INDEX ix_cross_bot_audit_template ON f_cross_bot_audit_log(template);
```

### 2.3 Existing Table Extensions (v2 additions)

#### `BotRegistry` (additional columns)
```sql
ALTER TABLE bot_registry ADD COLUMN privacy_kb_propagation BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN privacy_schedule_mining BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN privacy_missing_service BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN cross_template_enabled BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE bot_registry ADD COLUMN experiment_bucket VARCHAR(20);  -- [IMPROVEMENT #5] static default
```

#### `CrossBotKBEntry` (additional columns)
**[AMENDMENT #1]** — the SI-4-v2 quality-gate formula (§3.1) reads `confidence`, `source_bot_appointments`, `unique_bots`; none of these existed on the v1 model (`src/models/father.py` `CrossBotKBEntry` has only `template, question_hash, question_text, answer_text, intent, language, source_bot_id, template_version, conflict_resolution, propagated_at`). These columns are now declared here so the migration list (§8.1) is complete.
**[AMENDMENT #5]** — `status` column added (incl. `dead_letter`) so rate-limit backpressure (§3.10) has a declared target; previously §3.10 referenced `f_cross_bot_kb_entries.status` with no such column.
```sql
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN confidence FLOAT;               -- [AMENDMENT #1] combined confidence 0.0–1.0
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN source_bot_appointments INT;    -- [AMENDMENT #1] source bot volume at eval time
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN unique_bots INT;                -- [AMENDMENT #1] distinct bots w/ this pattern
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'active';  -- [AMENDMENT #5] active, dead_letter, revoked, superseded
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN quality_gate_status VARCHAR(20);  -- auto_propagate, review, failed
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN confidence_breakdown JSONB;
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN cross_template_source BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN ml_resolution_predicted VARCHAR(50);
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN propagation_active BOOLEAN NOT NULL DEFAULT TRUE;  -- [IMPROVEMENT #2] rollback flag
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN experiment_id BIGINT;          -- [IMPROVEMENT #5] FK to SI-5 f_experiments
-- [IMPROVEMENT #7] track source/target template version at bridge time
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN source_template_version VARCHAR(50);  -- [AMENDMENT #6]
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN target_template_version VARCHAR(50);  -- [AMENDMENT #6]
```

---

## 3. Core Algorithms (v2)

### 3.1 Quality Gate for Propagation (reuses SI-3-v2)

```python
# In crossbot_quality.py — mirrors SI-3-v2 logic
AUTO_THRESHOLD = 0.7
REVIEW_THRESHOLD = 0.4

async def evaluate_propagation_candidate(candidate: CrossBotKBEntry) -> QualityGateResult:
    """
    [AMENDMENT #1] input columns (`confidence`, `source_bot_appointments`,
    `unique_bots`) are on CrossBotKBEntry per §2.3/A1; `source_confidence`
    is populated from the source bot's KnowledgeBase.confidence (SI-3-v2) at
    propagation-record time; volume/agreement snapshot at same time.

    Combined confidence = weighted sum of:
    - source_confidence (0.5): original KB entry confidence
    - volume_weight (0.2): log(1 + source_bot_appointments) / max_log_volume
    - cross_bot_agreement (0.2): unique_bots / total_bots_in_template
    - template_stability (0.1): 1.0 - (template_changes_last_30d / max_changes)
    """
    breakdown = {
        "source_conf": candidate.confidence * 0.5,
        "volume_weight": min(candidate.source_bot_appointments / 1000, 1.0) * 0.2,
        "agreement": candidate.unique_bots / max(get_template_bot_count(candidate.template), 1) * 0.2,
        "template_stability": get_template_stability(candidate.template) * 0.1,
    }
    combined = sum(breakdown.values())

    if combined >= AUTO_THRESHOLD:
        return QualityGateResult(status="auto_propagate", confidence=combined, breakdown=breakdown)
    elif combined >= REVIEW_THRESHOLD:
        return QualityGateResult(status="review", confidence=combined, breakdown=breakdown)
    else:
        return QualityGateResult(status="failed", confidence=combined, breakdown=breakdown)
```

### 3.2 Approval Workflow (reuses SI-3-v2 infra) + [IMPROVEMENT #1] Unified Digest

```python
# In crossbot_review.py
async def enqueue_for_review(candidate: CrossBotKBEntry, quality_result: QualityGateResult):
    # Create review item with all target bots
    item = CrossBotReviewQueue(
        template=candidate.template,
        question_hash=candidate.question_hash,
        question_text=candidate.question_text,
        answer_text=candidate.answer_text,
        intent=candidate.intent,
        source_bot_id=candidate.source_bot_id,
        confidence=quality_result.confidence,
        confidence_breakdown=quality_result.breakdown,
        target_bots=[b.bot_id for b in get_template_bots(candidate.template) if b.cross_learning_enabled],
    )
    # [IMPROVEMENT #1] UNIFIED digest: SI-3 review + SI-4 review in ONE payload
    await schedule_unified_daily_digest()
```

**Review Actions (same UI as SI-3-v2):**
- ✅ **Approve** → propagate to all target bots, mark `approved`, write PropagationLog, audit
- ✏️ **Edit** → propagate edited answer, mark `edited`, write PropagationLog, audit
- ❌ **Reject** → mark `rejected`, no propagation, audit

**[IMPROVEMENT #1] Unified Daily Digest (06:00 cron — replaces SI-3-v2 §3.6 as single channel):**

Same schedule, same recipients, but now with a `cross_bot` section appended:

```json
{
  "date": "2026-08-31",
  "review_queue_si3": [ ... ],          // existing SI-3-v2 items (unchanged shape)
  "cross_bot_review_queue": [           // NEW SI-4-v2 section
    {
      "item_id": 5001,
      "template": "frizer",
      "source_bot": "frizer-001",
      "question": "koliko kosta bojenje",
      "intent": "price",
      "confidence": 0.62,
      "proposal": "Propagate answer across 12 bots in template frizer",
      "target_bot_count": 12
    }
  ],
  "cost_attribution": [{ "template": "frizer", "llm_usd": 0.42, "llm_tokens": 18000 }]  // [IMPROVEMENT #3]
}
```

**Digest dedup rule:** one message per recipient (Owner per their bots; Godfather global). SI-3 and SI-4 items sorted in priority order (higher confidence impact first). Cron: single `cron_unified_digest` at 06:00 (replaces SI-3-v2 separate scheduler — [AMENDMENT] to SI-3-v2 §6, same payload superset, backward-compatible).

**Inline action buttons** (SI-3-v2 Telegram UX reused):
- `✅ Approve` → `crossbot:approve:<item_id>`
- `✏️ Edit` → `crossbot:edit:<item_id>`
- `❌ Reject` → `crossbot:reject:<item_id>`

**[AMENDMENT #7] inbound Telegram UX is NOT yet in the codebase and is now in-scope.** Design-gap review found SI-3-v2 review is HTTP-only today: `/api/kb-review/*` (`src/father/routes/kb_review.py`) and cron digest (`src/father/routes/__init__.py` `cron_kb_digest`) return JSON; there is no father-side inbound `CallbackQueryHandler` for `kb:approve:*`/`crossbot:*` and delivery is a bare `send_telegram(token, owner, text)` primitive (`src/services/telegram_sender.py`), not inline-keyboard messages. This SI-4-v2 adds, in scope: a father Telegram application with `CallbackQueryHandler` for `crossbot:approve|edit|reject:<item_id>` (plus the reuse of SI-3-v2 `kb:*` callbacks it supersedes), inline-keyboard rendering in the unified digest sender, and mapping of button presses to `crossbot_review.review_approve/review_reject`/§3.6. The existing HTTP API endpoints remain (Godfather web UI uses them); Telegram buttons are an additional delivery channel. Scope is explicit here so the plan's task list includes these handlers (they are NOT assumed to already exist).

### 3.3 Cross-Template Learning + [IMPROVEMENT #4] Canary + [IMPROVEMENT #7] Version Conflict

```python
# In cross_template.py
SIMILARITY_THRESHOLD = 0.85  # configurable
CANARY_TEMPLATE_DEFAULT = 0.1   # [IMPROVEMENT #4] 10% of target bots first

async def build_template_bridges():
    # 1. Group templates by industry_category
    # 2. For each pair (A, B) in same category:
    #    - Compute KB similarity: Jaccard on normalized questions
    #    - Compute service overlap: Service.name similarity
    #    - If similarity >= threshold → create bridge with status='paused', canary_percentage=CANARY
    # 3. Bridge KB entries:
    #    - For each high-confidence KB in source template
    #    - Find similar question in target template (fuzzy match)
    #    - If no match → create MissingServiceCandidate in target
    #    - If match with low confidence → create CrossBotConflict for review

async def activate_bridge_canary(bridge: CrossTemplateBridge):
    """[IMPROVEMENT #4] Canary rollout.
    Phase 1: bridge.status='canary'; only canary_percentage of target bots get bridged entries.
    Phase 2: after `CROSS_BOT_CANARY_MIN_DAYS` (default 7) with no rejection spike (rejected > 20%),
             promote to status='active' → full rollout. Log to CrossTemplateBridgeLog.
    """

async def check_template_version_conflict(bridge, source_kb, target_template):
    """[IMPROVEMENT #7] Version mismatch.
    If source_kb.source_template_version != current source template version
    OR target template current version != bridge.target_template_version that entry was bridged under:
    → do NOT apply; mark conflict in CrossBotConflict; log to CrossTemplateBridgeLog(action='version_conflict').
    """
```

**Canary config:**
| Env | Default | Meaning |
|-----|---------|---------|
| `CROSS_BOT_CANARY_MIN_DAYS` | `7` | Min days in canary before full rollout |
| `CROSS_BOT_CANARY_REJECTION_MAX` | `0.2` | Max rejection rate during canary to allow promotion |
| `CROSS_BOT_CANARY_PROMOTE_AUTOMATIC` | `false` | Auto-promote when criteria met (else manual Godfather action) |

**Rollback of canary:** if rejection spike / watchdog alert → Godfather (or auto) sets `status='paused'`; all bridged entries for that bridge are revoked via §3.6.

### 3.4 ML Conflict Resolution + [IMPROVEMENT #6] Model Versioning + Feature Store

```python
# In ml_conflict_resolver.py
from sklearn.ensemble import RandomForestClassifier
import joblib

FEATURES = [
    "answer_similarity",      # cosine similarity of answer embeddings
    "volume_ratio",           # min/max appointment volume
    "source_conf_avg",        # average source confidence
    "source_conf_diff",       # |conf1 - conf2|
    "template_stability",     # template change frequency
    "unique_bots",            # number of bots with this pattern
    "intent",                 # one-hot encoded
]

async def train_conflict_model(version_tag: str | None = None):
    """[IMPROVEMENT #6] versioned training.
    - Reads training rows from f_conflict_resolution_training (incl. model_version lineage)
    - Assigns new model_version (time-based + git sha, e.g. '2026-08-31T1200-a1b2c3d')
    - Computes offline metrics; writes candidate row to f_conflict_model_registry
    - Does NOT auto-promote unless CROSS_BOT_ML_AUTO_PROMOTE=true
    """

async def persist_resolution_outcome(conflict: CrossBotConflict, resolution: str, answer: str | None):
    """[AMENDMENT #2] — REQUIRED data source. v1 `propagate_kb_answer`
    (`src/father/selfimprove/propagation_engine.py:133-143`) writes a `CrossBotConflict`
    row ONLY when `resolve_answers()` returns `pending`; when it returns `auto`,
    the winning answer is propagated but the outcome is NEVER persisted. As designed,
    `f_conflict_resolution_training` would be empty at rollout (the "50+ resolved
    conflicts" gate could never be reached). This function must be called on EVERY
    resolution path:
    - `auto` → update `CrossBotConflict.resolution='auto'`, set `resolved_answer=answer`
      AND insert a feature-bearing row into `f_conflict_resolution_training`.
    - backfill: on migration, scan historical propagations where one answer won by
      threshold → synthesize training rows marked `is_training_data=TRUE` (counted
      toward the 50-row gate).
    """

async def predict_conflict_resolution(conflict: CrossBotConflict) -> str:
    """Uses only the CURRENT champion model (from f_conflict_model_registry).
    - Fallback to v1 weighted voting when: no champion, champion accuracy below floor,
      feature extraction fails, or predict_proba max < ML_MIN_CONFIDENCE (default 0.6).
    - Logs prediction + features as training data for next cycle.
    """

async def promote_champion(model_version: str, accuracy: float):
    """Continuous retraining: weekly cron evaluates challenger vs champion on holdout;
    promotes challenger if accuracy exceeds champion by >= 0.01 and both above floor.
    """
```

**[IMPROVEMENT #6] Feature store:** extracted features for every prediction are persisted in `f_conflict_resolution_training.features` so that:
- Training data is reproducible (a row's features are whatever was used to predict)
- Champion/challenger comparison runs against identical feature layout
- `FEATURE_VERSION` recorded on model registry row for rollback safety

**A/B/champion–challenger:** weekly retrain produces `challenger`; `promote_champion` uses `f_conflict_model_registry` champion status; manual Godfather override via `/api/crossbot/conflict-model/promote`.

### 3.5 Analytics Aggregation (daily cron — updated for cost + A/B columns)

```python
# In crossbot_analytics.py
async def compute_daily_analytics(date: date):
    for template in get_active_templates():
        # Query propagation events, conflicts, missing services for date
        metrics = CrossBotAnalyticsDaily(
            date=date, template=template,
            industry_category=get_industry_category(template),
            patterns_mined=count_patterns_mined(template, date),
            kb_propagated=count_propagated(template, date),
            kb_auto_propagated=count_auto_propagated(template, date),
            kb_reviewed=count_reviewed(template, date),
            kb_approved=count_approved(template, date),
            kb_rejected=count_rejected(template, date),
            conflicts_detected=count_conflicts(template, date),
            conflicts_auto_resolved=count_auto_resolved(template, date),
            conflicts_manual=count_manual(template, date),
            missing_services_detected=count_missing_detected(template, date),
            missing_services_propagated=count_missing_propagated(template, date),
            avg_propagation_latency_hours=calc_avg_latency(template, date),
            avg_confidence=calc_avg_confidence(template, date),
            cross_template_bridges=count_bridges(template, date),
            # [IMPROVEMENT #3] cost aggregation from AiCostLog (SI-1)
            cost_llm_tokens=sum_llm_tokens(template, date, system="crossbot"),
            cost_llm_usd=sum_llm_usd(template, date, system="crossbot"),
            cost_auto_llm_tokens=sum_llm_tokens(template, date, system="crossbot", attributable=True),
            cost_auto_llm_usd=sum_llm_usd(template, date, system="crossbot", attributable=True),
            # [IMPROVEMENT #5] active experiments touching this template
            ab_experiments_running=count_running_experiments(template, date),
        )
        upsert_analytics(metrics)
```

### 3.6 [IMPROVEMENT #2] Rollback / Revocation of Propagated KB

```python
# In crossbot_rollback.py
async def revoke_propagation(crossbot_kb_entry_id: int, revoked_by: str, reason: str | None = None):
    """Safety valve. Sets propagation_active=False on CrossBotKBEntry;
    for each target bot in PropagationLog, sets that bot's KnowledgeBase row
    `answered=False` (the only resolver gate in `fallback._query_knowledge_base`).
    Writes audit log entry. Triggered by:
    - Godfather manual action (`/api/crossbot/rollback/{entry_id}`)
    - Owner manual action via Telegram (`/crossbot_rollback <entry_id>`)
    - Auto: watchdog detects propagated answer answered a question it shouldn't have
    - Auto: price-change invalidation reused from SI-3-v2 §3.5 (kb_staleness)
    """
```

**Trigger sources:**
| Trigger | How |
|---------|-----|
| Godfather manual | `POST /api/crossbot/rollback/{entry_id}` |
| Owner manual | Telegram `/crossbot_rollback <entry_id>` |
| Auto (watchdog) | Scheduled `cron_crossbot_rollback_watchdog` scans `PropagationLog.status='active'` where source KB was superseded/rejected after propagation |
| Auto (staleness) | SI-3-v2 `kb_staleness_check` extended: if propagated source entry `valid_until` or `price` changes → propagate revocation to targets |
| Auto (canary fail) | §3.3 canary rejection spike → revoke bridge-scoped entries |

**Revocation semantics:** set `propagation_active=False`; each target bot's `KnowledgeBase` row is **revoked by setting `answered=False`** (the child-bot resolver `src/father/routes/fallback.py` `_query_knowledge_base` filters strictly on `answered.is_(True)`), NOT via a new `invalidated_after` column — **[AMENDMENT #3]** `invalidated_after` does not exist on `KnowledgeBase` (`src/models/child.py`), and v1 propagation writes directly to `KnowledgeBase.answered=True` per target bot, so `answered=False` is the only reliable gate the resolver honors. Optionally also set `valid_until=NOW()` (existing SI-3-v2 column) so staleness checks re-queue the question. A new propagation may later re-activate if a better candidate appears (distinct `PropagationLog` row per activation).
**Note (starter bug):** SI-3-v2 `kb_staleness_check` (`src/father/selfimprove/kb_staleness.py:35-44`) re-queues stale KBs but does NOT set `answered=False`, so stale propagated answers still resolve. SI-4-v2 rollback must flip `answered=False` explicitly (the staleness non-invalidation is tracked as a separate backlog follow-up).

### 3.7 [IMPROVEMENT #3] Cost Tracking per Cross-Bot Operation (SI-1)

All cross-bot LLM calls (quality-gate evaluation, ML conflict prediction, cross-template similarity, digest generation, rollback reason summarization) go through the existing `CostTracker.log_call(...)` from **SI-1 cost amendment** with `bot_id="crossbot:<template>"`:

**[AMENDMENT #4]** — `AiCostLog` and `CostTracker.log_call` (`src/crews/godfather/cost_tracker.py:16`) have `bot_id` (SI-1) but **no `scope` parameter/column**, and §8.1 does not declare an `AiCostLog.scope` addition. Resolution: **drop `scope` entirely**; system-vs-bot separation is expressed purely by the `crossbot:` prefix on `bot_id` (system-wide calls keep `bot_id=None` per SI-1 §4, so the cross-bot aggregate = `AiCostLog.bot_id LIKE 'crossbot:%'`).

```python
# In crossbot_quality.py / ml_conflict_resolver.py / cross_template.py
await CostTracker.log_call(
    model=model, tokens_in=ti, tokens_out=to, cost_usd=cost,
    bot_id=f"crossbot:{template}",               # SI-1: bot_id scoping; NO scope param
)
```

Non-attributable hall-of-system calls keep `bot_id=None` exactly as SI-1 §4 (system cost isolated). Dashboard per-bot tab shows `crossbot:<template>` as a pseudo-bot row; analytics aggregator rolls these into `f_cross_bot_analytics_daily.cost_*`.

**[AMENDMENT #8] `cost_auto_*` semantics.** The `cost_auto_llm_tokens`/`cost_auto_llm_usd` columns are the subset of `cost_*` that went through the **quality gate / ML prediction** pipeline (i.e. LLM calls that directly produced a propagated answer), while the full `cost_*` total includes all cross-bot activity (mining, digest, rollback summarization, cross-template similarity). Concretely: `cost_auto_*` aggregates `AiCostLog` rows whose `agent_role` is in `{crossbot_quality_gate, crossbot_ml_conflict}` AND `bot_id LIKE 'crossbot:%'`; everything else cross-bot lands only in `cost_*`. Update `CrossBotAnalyticsDaily` field comments accordingly.

### 3.8 [IMPROVEMENT #5] A/B Test Integration (SI-5)

Propagated (cross-bot) answers vs. locally-generated (SI-3-v2 `AnswerResult`) answers for the SAME question are natural experiment arms:

```python
# In crossbot_qa or answer dispatch layer
async def maybe_assign_experiment(bot_id, template, answer_source: str):
    """[IMPROVEMENT #5]
    - If an active SI-5 experiment targets this template (BotRegistry.experiment_bucket or ExperimentAssignment),
      route answer_source = 'propagated' (from f_cross_bot_kb_entries) vs 'local' (SI-3-v2 generator)
      and record f_cross_bot_experiment(experiment_id, crossbot_kb_entry_id, variant_id, bucket).
    - If NO active experiment → default behavior (propagated wins when confidence >= AUTO).
    """
```

**Deterministic bucketing:** use same hash-based bucketing as SI-5 `Assignment` (assignment_type=`template`, assignment_key=`template`). No double-booking: an entry already in an active experiment is excluded from default auto-propagation weights (it becomes experimental arm only).

**Conclusion flow:** `conclude_experiment` (SI-5 §2) aggregates `f_cross_bot_experiment` events into `ExperimentResult`; outcome = answered/clicked/flag-confirmed vs unanswered.

### 3.9 [IMPROVEMENT #7] Template Versioning Conflict Handling (extends v1)

**[AMENDMENT #6] version-type reconciliation.** v1 stores `template_version` on `integration.knowledge_base` (`src/models/child.py:325`) as `String(50)` — a "template family" slug — and `is_compatible()` (`src/father/selfimprove/template_versioning.py:20`) is lenient: `None` → compatible, and compares family slugs, NOT numeric versions. §2.2/§2.3 of this spec declared sql `INT` columns (`source_template_version INT`, `target_template_version INT`) with no writer. Reconciliation: cross-bot version columns track the **numeric/opaque template version token** emitted by the delatnost-template-system bump; §3.9's comparison uses exact token equality (string compare), and the `INT` declarations in §2.2 (§2.2 `CrossTemplateBridge`/`BridgeLog`) and §2.3 are corrected to `VARCHAR(50)` to match the `knowledge_base.template_version` type and `is_compatible` string semantics. The bridge won't add a new version scheme.

v1 ships answers only when compatible (via `is_compatible`). v2 makes the version relationship explicit and conflict-aware:

```python
# In cross_template.py / propagation re-check
async def ensure_template_compat(source_kb, target_template, bridge=None):
    """[IMPROVEMENT #7]
    1. Current source template version == source_kb.source_template_version?
       NO → entry is stale → do not propagate (Superseded), invalidate, audit.
    2. If bridge: current target template version == bridge.target_template_version recorded at bridge time?
       NO → version conflict → log CrossTemplateBridgeLog(action='version_conflict'),
            pause bridge for that target (one per target version lineage).
    3. When template is published with new version (delatnost-template-system):
       - entries whose ONLY bridge-compat is the old version → soft-fail in review queue
         with reason `template_version_mismatch`.
    """
```

**Template edit policy:** changing a template (services/prices/categories) bumps `template_version`; a background check (`cron_crossbot_version_check`) flags all cross-bot entries bridged under the old version for re-review; they are NOT auto-revoked (answers may still be factually fine) — they go to review queue with `reason='version_bump'`.

### 3.10 [IMPROVEMENT #8] Rate Limiting / Backpressure

```python
# In crossbot_rate_limit.py
# Windows: per-bot per template per day; plus template-global burst guard.
RATE_LIMIT_PER_BOT_PER_DAY   = 50     # config CROSS_BOT_RATE_PER_BOT_DAY
RATE_LIMIT_TEMPLATE_DAILY    = 200    # config CROSS_BOT_RATE_TEMPLATE_DAY
RATE_LIMIT_RETRY_BACKOFF_SEC = 300    # config CROSS_BOT_RATE_BACKOFF_SEC

async def acquire_slot(bot_id, template) -> bool:
    """Check f_cross_bot_rate_limit_state; if window full → return False
       → caller skips propagation AND writes dead-letter:
       [AMENDMENT #5] f_cross_bot_kb_entries.status='dead_letter' — the `status`
       column now exists per §2.3/A5 (was referenced but undeclared). retry_wait
       tracked in f_cross_bot_rate_limit_state.dead_letter_count.
    Retry queue: `cron_crossbot_retry_dead_letter` (every 30 min) re-examines dead-letter.
    """

async def notify_throttle(bot_id, template):
    """Telegram owner alert when a bot's propagations hit 80% of daily budget
       (prevent silent starvation + inform owner)."""
```

**Backpressure response:** if a whole template's daily budget saturates, propagations are queued (not dropped) — they enter review queue (since delayed > TTL is risky) or dead-letter with reason `rate_limited`. Ensures no bot is flooded by cross-bot learns, which keeps owners in control (ties into §3.11 consent).

### 3.11 [IMPROVEMENT #9] Privacy Consent Flow (opt-in)

**Consent model change from v1:** v1 `owner_consent` defaulted to `FALSE` in table but §2.2 set `enabled` default TRUE. Requirement (GDPR-aligned): **any bot that will SHARE its data out must explicitly opt-in**, and any bot that will RECEIVE cross-bot data may opt-out.

```python
# In privacy_controls.py
async def grant_consent(bot_id, data_type, changed_by, source="telegram_command"):
    """Required before enabled can be TRUE for that (bot_id, template, data_type).
    If consent absent: propagation engine treats bot as opt-out for that data_type
    (source of data), and blocks incoming cross-bot KB (as target) until consent.

async def revoke_consent(bot_id, data_type, changed_by):
    """Immediately: enabled=FALSE, owner_consent=FALSE;
    revoke any propagated outbound entries (§3.6);
    stop future sharing. Audit log entry with before/after.
```

**Consent surfaces:**
| Surface | Action |
|---------|--------|
| Telegram `/crossbot_consent` | Owner toggles per bot: data types (kb_propagation, schedule_mining, missing_service_detection); flow uses SI-3-v2 `/kb_review`-style inline keyboard |
| Web UI (Godfather) | `GET/PUT /api/crossbot/privacy/{bot_id}` |
| Migration | Existing production bots get `owner_consent=TRUE` ONLY if they currently have `cross_learning_enabled=TRUE` (records `consent_source='migration'`) — otherwise FALSE |

**Default policy:** new bots → `cross_learning_enabled=FALSE` until owner explicitly grants consent. This is **[AMENDMENT]** to SI-4 v1 (which default-enabled cross-bot sharing). Required because v1 shipped with no consent gate.

### 3.12 [IMPROVEMENT #11] Central Audit Log

Every state-changing cross-bot action writes `f_cross_bot_audit_log`. Non-exhaustive action list:

| Action | actor_type | entity_type |
|--------|-----------|-------------|
| bridge_created / bridge_paused / bridge_disabled / bridge_canary_promoted | godfather / system | cross_template_bridge |
| privacy_changed (consent granted/revoked, data_type toggled) | owner / godfather | privacy_control |
| propagation_revoked (manual §3.6) | godfather / owner / auto | crossbot_kb_entry |
| conflict_manual_resolved (v1 review action) | godfather / owner | cross_bot_conflict |
| model_deployed / model_promoted / model_archived | system / godfather | conflict_model_registry |
| rate_limit_dead_letter / rate_limit_restore | auto | cross_bot_rate_limit_state |
| experiment_created / experiment_concluded | godfather / system | cross_bot_experiment |

`actor_id` = Telegram user id for owner/godfather, bot id for auto/system. `before/after` JSONB captures prior/next state for toggled booleans. Exposed via `GET /api/crossbot/audit?entity_type=&date=` (Godfather auth only).

---

## 4. Configuration (Env Vars)

| Env Var | Default | Description | Related design |
|---------|---------|-------------|----------------|
| `CROSS_BOT_ENABLED` | `false` | Master switch (v1) | v1 |
| `CROSS_BOT_QUALITY_GATES` | `false` | Enable v2 quality gate on propagation | SI-3-v2 §4 |
| `CROSS_BOT_AUTO_THRESHOLD` | `0.7` | Auto-propagate confidence | SI-3-v2 §4 |
| `CROSS_BOT_REVIEW_THRESHOLD` | `0.4` | Review queue threshold | SI-3-v2 §4 |
| `CROSS_BOT_CROSS_TEMPLATE` | `false` | Enable cross-template learning | v1 |
| `CROSS_BOT_TEMPLATE_SIMILARITY` | `0.85` | Cross-template similarity threshold | v1 |
| `CROSS_BOT_ML_CONFLICTS` | `false` | Enable ML conflict resolution | v1 + §3.4 |
| `CROSS_BOT_ANALYTICS_CRON_HOUR` | `5` | Daily analytics cron hour (UTC) | — |
| `CROSS_BOT_REVIEW_TTL_DAYS` | `7` | Review item TTL | SI-3-v2 |
| `CROSS_BOT_PRIVACY_DEFAULT` | `false` | **NEW**: default opt-in for new bots (was `true` in v1) | §3.11 |
| `CROSS_BOT_CANARY_MIN_DAYS` | `7` | Min days in canary before promotion | §3.3 |
| `CROSS_BOT_CANARY_REJECTION_MAX` | `0.2` | Max rejection rate during canary | §3.3 |
| `CROSS_BOT_CANARY_PROMOTE_AUTOMATIC` | `false` | Auto-promote canary to active | §3.3 |
| `CROSS_BOT_ML_AUTO_PROMOTE` | `false` | Auto-promote challenger model | §3.4 |
| `CROSS_BOT_ML_MIN_CONFIDENCE` | `0.6` | Min predict_proba to trust model | §3.4 |
| `CROSS_BOT_RATE_PER_BOT_DAY` | `50` | Per-bot daily propagation budget | §3.10 |
| `CROSS_BOT_RATE_TEMPLATE_DAY` | `200` | Per-template daily propagation budget | §3.10 |
| `CROSS_BOT_RATE_BACKOFF_SEC` | `300` | Retry backoff after rate-limit | §3.10 |
| `CROSS_BOT_ROLLBACK_WATCHDOG` | `false` | Enable auto rollback watchdog | §3.6 |
| `CROSS_BOT_AUDIT_RETENTION_DAYS` | `365` | Audit log retention before archive | §3.12 |
| `CROSS_BOT_ANALYTICS` | `false` | **[AMENDMENT #9]** Enable analytics dashboard + aggregation cron | §3.5 |
| `CROSS_BOT_AUDIT_ENABLED` | `false` | **[AMENDMENT #9]** Enable central audit-log writes | §3.12 |

---

## 5. API / Telegram Endpoints (v2 additions)

| Endpoint | Method | Auth | Description | Related |
|----------|--------|------|-------------|---------|
| `/api/crossbot/privacy/{bot_id}` | GET/PUT | `@require_auth` | Per-bot privacy controls | §3.11 |
| `/api/crossbot/template-bridge` | GET/POST | `@require_auth` (Godfather) | Manage bridges (create/pause/disable/canary) | §3.3 |
| `/api/crossbot/template-bridge/{id}/promote` | POST | `@require_auth` (Godfather) | Promote canary → active | §3.3 |
| `/api/crossbot/analytics` | GET | `@require_auth` (Godfather) | Dashboard metrics (+cost tab) | §3.5 |
| `/api/crossbot/conflict-model` | POST | `@require_auth` (Godfather) | Retrain ML model | §3.4 |
| `/api/crossbot/conflict-model/promote` | POST | `@require_auth` (Godfather) | Promote challenger → champion | §3.4 |
| `/api/crossbot/rollback/{entry_id}` | POST | `@require_auth` (Godfather) | Revoke a propagated KB entry | §3.6 |
| `/api/crossbot/audit` | GET | `@require_auth` (Godfather) | Audit log queries | §3.12 |
| Telegram `/crossbot_review` | — | Session | Inline review (SI-3-v2 `/kb_review` UX) | §3.2 |
| Telegram `/crossbot_privacy` | — | Owner | Toggle privacy per data type | §3.11 |
| Telegram `/crossbot_consent` | — | Owner | Explicit opt-in consent flow | §3.11 |
| Telegram `/crossbot_rollback <id>` | — | Owner | Owner-triggered revocation | §3.6 |

---

## 6. Cron / Scheduler (v2 additions)

| Cron | Time (UTC) | Function | Related |
|------|------------|----------|---------|
| `cron_crossbot_quality` | 04:30 | Quality gate evaluation for pending propagations | §3.1 |
| `cron_crossbot_review_expiry` | 06:00 | Expire old review items (reuse SI-3-v2) | §3.2 |
| `cron_crossbot_cross_template` | 05:30 | Cross-template bridge KB entries | §3.3 |
| `cron_crossbot_analytics` | 05:00 | Daily analytics aggregation (+cost, +A/B) | §3.5 |
| `cron_crossbot_ml_retrain` | Weekly (Sun 03:00) | Retrain conflict model → challenger | §3.4 |
| `cron_crossbot_version_check` | 06:30 | Flag template-version-mismatch entries for re-review | §3.9 |
| `cron_crossbot_retry_dead_letter` | Every 30 min | Re-examine rate-limited dead letters | §3.10 |
| `cron_crossbot_rollback_watchdog` | Hourly | Auto-revoke stale/superseded propagations | §3.6 |
| `cron_unified_digest` | 06:00 | **[AMENDMENT]** replaces SI-3-v2 `cron_kb_daily_digest` → one digest (SI-3 + SI-4) | §3.2 |

---

## 7. Testing Strategy

| Test | Coverage | Related |
|------|----------|---------|
| Unit: `evaluate_propagation_candidate` | All confidence breakdown combinations; threshold boundaries | §3.1 |
| Unit: `build_template_bridges` | Same/different industry_category; similarity threshold | §3.3 |
| Unit: `activate_bridge_canary` / promotion criteria | Rejection spike blocks promotion; auto-promote config | §3.3 |
| Unit: `check_template_version_conflict` | Old/new version entries rejected; bridge paused | §3.9 |
| Unit: `predict_conflict_resolution` | Model exists/fallback; feature extraction; champion lookup; min-confidence guard | §3.4 |
| Unit: `promote_champion` | Challenger better/worse; accuracy floor | §3.4 |
| Unit: `revoke_propagation` | Entry flagged; target bots invalidated; audit written | §3.6 |
| Unit: `grant_consent`/`revoke_consent` | No consent → opt-out blocks out/in; revoke cascades to §3.6 | §3.11 |
| Unit: `acquire_slot`/rate limit | Window full → dead-letter + backoff; 80% notify | §3.10 |
| Unit: `compute_daily_analytics` | Metric correctness; template grouping; cost aggregation | §3.5 |
| Unit: audit log writes | Every §3.12 action writes before/after row | §3.12 |
| Integration: Quality gate → review → approve/propagate | Full v2 flow | §3.1–3.2 |
| Integration: Cross-template bridge canary | beauty/barber; canary% honored; promotion path | §3.3 |
| Integration: ML conflict resolver | Training → champion → prediction → fallback | §3.4 |
| Integration: Privacy controls | Per-bot opt-out blocks propagation; revoke hits targets | §3.11 |
| Integration: Rollback | Manual revoke removes answer from target bot resolver | §3.6 |
| Integration: A/B assignment | Active experiment routes bucket `propagated` vs `local` | §3.8 |
| Metrics: Dashboard endpoint | Correct aggregation; filtering by template/date; cost tab | §3.5 |

---

## 8. Rollout / Migration

### 8.1 Migrations (new)

1. `f_cross_bot_quality_gate`
2. `f_cross_bot_review_queue`
3. `f_cross_template_bridge`
4. `f_conflict_resolution_training`
5. `f_cross_bot_analytics_daily`
6. `f_privacy_control`
7. `f_cross_bot_propagation_log` (rollback ledger)
8. `f_cross_template_bridge_log` (canary/version history)
9. `f_cross_bot_experiment` (A/B bridge)
10. `f_cross_bot_rate_limit_state`
11. `f_conflict_model_registry`
12. `f_cross_bot_audit_log`
13. Extensions: `bot_registry` (+4 privacy + `cross_template_enabled` + `experiment_bucket`), `f_cross_bot_kb_entries` (+12 columns: `confidence`, `source_bot_appointments`, `unique_bots` [AMENDMENT #1], `status` [AMENDMENT #5], `quality_gate_status`, `confidence_breakdown`, `cross_template_source`, `ml_resolution_predicted`, `propagation_active`, `experiment_id`, `source_template_version VARCHAR(50)` [AMENDMENT #6], `target_template_version VARCHAR(50)` [AMENDMENT #6])

### 8.2 Feature Flags (all default `false` for safe rollout)

- `CROSS_BOT_QUALITY_GATES`
- `CROSS_BOT_CROSS_TEMPLATE`
- `CROSS_BOT_ML_CONFLICTS`
- `CROSS_BOT_ANALYTICS` (dashboard)
- `CROSS_BOT_ROLLBACK_WATCHDOG`
- `CROSS_BOT_CANARY_PROMOTE_AUTOMATIC`
- `CROSS_BOT_ML_AUTO_PROMOTE`
- `CROSS_BOT_AUDIT_ENABLED` (`false` until rollout step 6)

### 8.3 Rollout Order

1. Deploy migrations + privacy controls (**consent migration**: existing `cross_learning_enabled=TRUE` bots → `owner_consent=TRUE`; all others `FALSE`) + audit log (no behavior change)
2. Enable `CROSS_BOT_AUDIT_ENABLED` → start recording all cross-bot actions (backfill not required; forward-only audit)
3. Enable `CROSS_BOT_QUALITY_GATES` in staging → validate review flow + unified digest dedup
4. Enable `CROSS_BOT_CROSS_TEMPLATE` for beauty→barber pilot (canary 10% → 7d → full on approval)
5. Enable `CROSS_BOT_ML_CONFLICTS` after 50+ resolved conflicts training data; challenger evaluation ≥ 2 weekly cycles before champion promotion
6. Enable `CROSS_BOT_ANALYTICS` dashboard + cost tab (SI-1 integration pre-requisite: AiCostLog.bot_id shipped)
7. Enable `CROSS_BOT_ROLLBACK_WATCHDOG` last (auto-revoke is the most destructive lever)

---

## 9. Risks & Mitigations

| Risk | Mitigation | New section |
|------|------------|-------------|
| Cross-template bridges propagate wrong answers | Similarity threshold 0.85 + industry_category gating + review queue + **canary** | §3.3 |
| ML model predicts wrong resolution | Fallback to weighted voting; human review for low-confidence; continuous retraining; **champion/challenger** | §3.4 |
| Privacy controls confusing / regulatory (GDPR) non-compliance | **Explicit opt-in consent flow**; simple toggle UI; clear labels; audit trail; default OFF for new bots | §3.11 |
| Analytics dashboard performance | Pre-aggregated daily table; indexes on (date, template); pagination | §3.5 |
| Review queue backlog | TTL 7 days → auto-expire to failed; **unified digest prioritization** | §3.2 |
| **Propagated answer later found wrong (no undo)** | **PropagationLog + rollback/revocation** §3.6 | §3.6 |
| **Cross-bot LLM cost invisible** | **Per-template cost in analytics (SI-1)** | §3.7 |
| **Bot flooded by cross-bot learns** | **Per-bot/per-template rate limits + owner alert** | §3.10 |
| **Template edit breaks bridged answers** | **Version-mismatch check + re-review queue** | §3.9 |
| **Cross-bot learn lacks evidence of improvement** | **A/B experiment integration (SI-5)** | §3.8 |
| **Audit gaps / no accountability** | **Central audit log on every state change** | §3.12 |

---

## 10. Mapping to Existing Designs (explicit cross-references)

| v2 Feature | Maps to v1 | Maps to SI-3-v2 | Maps to other |
|------------|------------|-----------------|---------------|
| Quality gate | Extends `propagation_engine.py` | Reuses `AUTO_THRESHOLD=0.7`, `REVIEW_THRESHOLD=0.4`, `QualityGateResult` (§3.1) | — |
| Approval workflow | New review queue table | Reuses `CrossBotReviewQueue` pattern, daily digest infra, Telegram inline UX (§3.6) | — |
| Weighted metrics | New `confidence_breakdown` on `CrossBotKBEntry` | Reuses `confidence` + `metadata` from `AnswerResult` | — |
| Unified digest (§3.2) | — | **[AMENDMENT]** supersedes SI-3-v2 `cron_kb_daily_digest`; same payload superset | — |
| Rollback / revocation (§3.6) | — | Reuses SI-3-v2 staleness/price invalidation (`kb_staleness.py`) as auto-trigger | — |
| Cost tracking (§3.7) | — | Reuses SI-3-v2 LLM call sites | **SI-1 cost amendment §4** `AiCostLog.bot_id` + `CostTracker.log_call` |
| Cross-template learning | New `CrossTemplateBridge` table | Reuses SI-3-v2 `normalize_question` + fuzzy match (`find_similar_kb`) | `delatnost-template-system-design` (`template_version` bump hooks) |
| Canary rollout (§3.3) | Extends v1 bridge lifecycle | — | — |
| Template-version conflict (§3.9) | Extends v1 `template_version` check | — | `delatnost-template-system-design` (version publishing) |
| ML conflict resolution | New training table + model | Reuses conflict resolution pattern from v1 | — |
| Model versioning (§3.4) | — | — | — |
| A/B integration (§3.8) | — | Reuses `AnswerResult` local arm | **SI-5 abtesting design §2** (`Experiment`, `Assignment`, `ExperimentResult`) |
| Privacy controls / consent (§3.11) | New `PrivacyControl` table + BotRegistry cols | Reuses per-bot config pattern | **SI-1 per-bot scoping**; **[AMENDMENT]** to v1 default `cross_learning_enabled` |
| Rate limiting (§3.10) | — | — | — |
| Audit log (§3.12) | — | Extends SI-3-v2 `reviewed_by/at` audit | — |
| Analytics dashboard | New daily aggregation table | Reuses Godfather web UI patterns (f6-7 cross-father analytics `2026-08-21-f6-7-cross-father-analytics-design.md`, f5-11 live dashboard `2026-08-25-f5-11-live-dashboard-design.md`) | — |

---

## 11. Operational Runbooks (**NEW** — §12 in file layout)

**[IMPROVEMENT #10] Operational playbooks — runbook-first design:**

### 11.1 "Conflict rate spiked to >10%"
1. Check `f_cross_bot_analytics_daily` conflicts_detected trend + `f_cross_bot_conflicts` (`WHERE detected_at > NOW() - INTERVAL '1 day'`)
2. Identify template & source template: `GROUP BY template`
3. If a single template → check `CrossTemplateBridge` for that template; likely template-version bump (§3.9) or rate-limit stress (§3.10)
4. Response: pause bridge (`POST /api/crossbot/template-bridge/{id}` set paused) OR disable ML and fall back to v1 weighted (§3.4) — Godfather action
5. Re-enable after 2 clean daily cycles; document in audit log

### 11.2 "Cross-template bridge propagated a wrong answer to N bots"
1. `GET /api/crossbot/audit?entity_type=crossbot_kb_entry&template=` find entry + PropagationLog
2. `POST /api/crossbot/rollback/{entry_id}` → all targets invalidated (§3.6)
3. Add rejection signal: `POST /api/crossbot/review/{item_id}/reject` with `reason='wrong_answer'`
4. Adam gate: identify which template/bridge caused it → promotion criteria may auto-pause canary (§3.3)
5. Document: `docs/superpowers/backlog.md` follow-up

### 11.3 "ML model predicting `manual` for everything (no auto-resolution)"
1. Check `f_conflict_model_registry` champion metrics: precision/recall on holdout
2. Likely data drift in features (feature store repro) OR champion stale
3. Response: promote challenger (§3.4) OR set `CROSS_BOT_ML_CONFLICTS=false` (fallback to weighted voting)
4. Root-cause: check `f_conflict_resolution_training` distribution (new resolved conflicts added? bias?)

### 11.4 "Rate-limited bot flooding — owner confused"
1. `f_cross_bot_rate_limit_state` shows full window / dead_letter_count spike
2. Owner alert already sent at 80% (§3.10); verify with `GET /api/crossbot/analytics?template=`
3. If legitimate need → Godfather raises `CROSS_BOT_RATE_PER_BOT_DAY` for that template; if abuse → revoke consent (§3.11)

### 11.5 "Privacy revocation — bot already shared data"
1. Owner revokes consent (§3.11) → auto-cascade: all outbound entries from that bot get `propagation_active=False` (§3.6)
2. Confirm via audit log (`actor_type=owner, action=privacy_changed`)
3. If entries already landed on other bots → those entries now invalid; rollback watchdog picks them up next hour (§3.6)
4. Billing/cost: revoked bot's `crossbot:<template>` cost rows aged out on next analytics recompute (§3.7)

---

## 12. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-08-31-si4-v2-crossbot-quality-design.md`. Review before implementation plan.**

**Key amendment(s) to earlier designs introduced here:**
- **[AMENDMENT] v1 `cross_learning_enabled` default OFF for new bots** (§3.11, §4 `CROSS_BOT_PRIVACY_DEFAULT`) — v1 shipped share-by-default; consent-first requires this flip.
- **[AMENDMENT] Unified daily digest replaces SI-3-v2 standalone digest** (§3.2) — one 06:00 message with SI-3 + SI-4 sections.
- SI-1 dependency required in step 6 rollout (AiCostLog.bot_id) — already shipped in SI-1.