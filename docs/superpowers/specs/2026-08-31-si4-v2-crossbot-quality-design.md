# SI-4-v2: Cross-Bot Quality Gates, Approval Workflow & Analytics — Design Spec

**Status**: Draft (for review)
**Date**: 2026-08-31
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3/3-v2 (Proactive KB with quality gates), SI-4 (Cross-Bot Pattern Mining — done)
**Base Spec**: `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md` (SI-4 v1)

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
| **Privacy granular controls** | Per-bot opt-in/opt-out per data type (KB, schedule, missing services); per-template opt-out; audit log |
| **Quality/approval workflow** | Propagated KB answers go through confidence gate (reuse SI-3-v2 thresholds); Owner/Godfather review queue for low-confidence; auto-approve for high-confidence |
| **Weighted learning metrics** | Confidence score per propagated entry (0.0–1.0) combining: source confidence, appointment volume, cross-bot agreement, template stability |
| **Analytics dashboard** | Godfather UI: cross-bot KB health, propagation stats, conflict rate, missing service funnel, template comparison |
| **Cross-template learning** | Bridge templates within same `industry_category` (beauty → barber, medical → dental) with configurable similarity threshold |
| **ML conflict resolution** | Train classifier on resolved conflicts → predict resolution for new conflicts; fallback to weighted voting |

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
                                       │  - Daily digest (reuse SI-3-v2 infra)   │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      CROSS-TEMPLATE LEARNING            │
                                       │  - industry_category grouping           │
                                       │  - Similarity threshold (config)        │
                                       │  - Bridge KB entries across templates   │
                                       └─────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       ┌─────────────────────────────────────────┐
                                       │      ML CONFLICT RESOLUTION             │
                                       │  - Training data: resolved conflicts    │
                                       │  - Features: answer similarity, volume, │
                                       │    source confidence, template stability│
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
                                       └─────────────────────────────────────────┘
```

### 1.2 New Components

| Component | File | Responsibility |
|-----------|------|----------------|
| **Quality Gate** | `src/father/selfimprove/crossbot_quality.py` | Reuse SI-3-v2 thresholds; evaluate propagated KB confidence |
| **Approval Workflow** | `src/father/selfimprove/crossbot_review.py` | Review queue, Owner/Godfather actions, daily digest |
| **Cross-Template Bridge** | `src/father/selfimprove/cross_template.py` | industry_category grouping, similarity matching, KB bridging |
| **ML Conflict Resolver** | `src/father/selfimprove/ml_conflict_resolver.py` | Train/predict conflict resolution; fallback to weighted |
| **Analytics Aggregator** | `src/father/selfimprove/crossbot_analytics.py` | Daily metrics computation for dashboard |
| **Privacy Controls** | `src/father/selfimprove/privacy_controls.py` | Per-bot/per-template opt-in flags, audit logging |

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
    last_bridge_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'active',  -- active, paused, disabled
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
    owner_consent BOOLEAN NOT NULL DEFAULT FALSE,  -- explicit owner consent
    consented_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX uq_privacy_control ON f_privacy_control(bot_id, template, data_type);
```

### 2.3 Existing Table Extensions (v2 additions)

#### `BotRegistry` (additional columns)
```sql
ALTER TABLE bot_registry ADD COLUMN privacy_kb_propagation BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN privacy_schedule_mining BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN privacy_missing_service BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN cross_template_enabled BOOLEAN NOT NULL DEFAULT FALSE;
```

#### `CrossBotKBEntry` (additional columns)
```sql
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN quality_gate_status VARCHAR(20);  -- auto_propagate, review, failed
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN confidence_breakdown JSONB;
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN cross_template_source BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE f_cross_bot_kb_entries ADD COLUMN ml_resolution_predicted VARCHAR(50);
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

### 3.2 Approval Workflow (reuses SI-3-v2 infra)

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
    # Notify Owner (per bot) + Godfather (global) via SI-3-v2 daily digest
    await schedule_daily_digest_notification()
```

**Review Actions (same UI as SI-3-v2):**
- ✅ **Approve** → propagate to all target bots, mark `approved`
- ✏️ **Edit** → propagate edited answer, mark `edited`
- ❌ **Reject** → mark `rejected`, no propagation

### 3.3 Cross-Template Learning

```python
# In cross_template.py
SIMILARITY_THRESHOLD = 0.85  # configurable

async def build_template_bridges():
    # 1. Group templates by industry_category
    # 2. For each pair (A, B) in same category:
    #    - Compute KB similarity: Jaccard on normalized questions
    #    - Compute service overlap: Service.name similarity
    #    - If similarity >= threshold → create/update CrossTemplateBridge
    # 3. Bridge KB entries:
    #    - For each high-confidence KB in source template
    #    - Find similar question in target template (fuzzy match)
    #    - If no match → create MissingServiceCandidate in target
    #    - If match with low confidence → create CrossBotConflict for review
```

### 3.4 ML Conflict Resolution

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

async def train_conflict_model():
    training = await fetch_training_data()  # from f_conflict_resolution_training
    X = extract_features(training)
    y = training["resolution"]  # auto_weighted, manual
    model = RandomForestClassifier(n_estimators=100, class_weight="balanced")
    model.fit(X, y)
    joblib.dump(model, "models/conflict_resolver.pkl")

async def predict_conflict_resolution(conflict: CrossBotConflict) -> str:
    if not model_exists():
        return "auto_weighted"  # fallback
    features = extract_features(conflict)
    return model.predict_proba([features])  # returns probabilities
```

### 3.5 Analytics Aggregation (daily cron 05:00 UTC)

```python
# In crossbot_analytics.py
async def compute_daily_analytics(date: date):
    for template in get_active_templates():
        # Query propagation events, conflicts, missing services for date
        metrics = CrossBotAnalyticsDaily(
            date=date,
            template=template,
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
        )
        upsert_analytics(metrics)
```

---

## 4. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `CROSS_BOT_ENABLED` | `false` | Master switch (v1) |
| `CROSS_BOT_QUALITY_GATES` | `false` | Enable v2 quality gate on propagation |
| `CROSS_BOT_AUTO_THRESHOLD` | `0.7` | Auto-propagate confidence |
| `CROSS_BOT_REVIEW_THRESHOLD` | `0.4` | Review queue threshold |
| `CROSS_BOT_CROSS_TEMPLATE` | `false` | Enable cross-template learning |
| `CROSS_BOT_TEMPLATE_SIMILARITY` | `0.85` | Cross-template similarity threshold |
| `CROSS_BOT_ML_CONFLICTS` | `false` | Enable ML conflict resolution |
| `CROSS_BOT_ANALYTICS_CRON_HOUR` | `5` | Daily analytics cron hour (UTC) |
| `CROSS_BOT_REVIEW_TTL_DAYS` | `7` | Review item TTL |
| `CROSS_BOT_PRIVACY_DEFAULT` | `true` | Default privacy opt-in |

---

## 5. API / Telegram Endpoints (v2 additions)

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/api/crossbot/privacy/{bot_id}` | GET/PUT | `@require_auth` | Per-bot privacy controls |
| `/api/crossbot/template-bridge` | GET/POST | `@require_auth` (Godfather) | Manage cross-template bridges |
| `/api/crossbot/analytics` | GET | `@require_auth` (Godfather) | Dashboard metrics |
| `/api/crossbot/conflict-model` | POST | `@require_auth` (Godfather) | Retrain ML model |
| Telegram `/crossbot_review` | — | Session | Inline review (same UX as SI-3-v2 `/kb_review`) |
| Telegram `/crossbot_privacy` | — | Owner | Toggle privacy per data type |

---

## 6. Cron / Scheduler (v2 additions)

| Cron | Time (UTC) | Function |
|------|------------|----------|
| `cron_crossbot_quality` | 04:30 | Quality gate evaluation for pending propagations |
| `cron_crossbot_review_expiry` | 06:00 | Expire old review items (reuse SI-3-v2) |
| `cron_crossbot_cross_template` | 05:30 | Cross-template bridge KB entries |
| `cron_crossbot_analytics` | 05:00 | Daily analytics aggregation |
| `cron_crossbot_ml_retrain` | Weekly (Sun 03:00) | Retrain conflict resolution model |

---

## 7. Testing Strategy

| Test | Coverage |
|------|----------|
| Unit: `evaluate_propagation_candidate` | All confidence breakdown combinations; threshold boundaries |
| Unit: `build_template_bridges` | Same/different industry_category; similarity threshold |
| Unit: `predict_conflict_resolution` | Model exists/fallback; feature extraction |
| Unit: `compute_daily_analytics` | Metric correctness; template grouping |
| Integration: Quality gate → review → approve/propagate | Full v2 flow |
| Integration: Cross-template bridge | KB bridging between beauty/barber templates |
| Integration: ML conflict resolver | Training → prediction → fallback |
| Integration: Privacy controls | Per-bot opt-out blocks propagation |
| Metrics: Dashboard endpoint | Correct aggregation; filtering by template/date |

---

## 8. Rollout / Migration

### 8.1 Migrations (new)
1. `f_cross_bot_quality_gate`
2. `f_cross_bot_review_queue`
3. `f_cross_template_bridge`
4. `f_conflict_resolution_training`
5. `f_cross_bot_analytics_daily`
6. `f_privacy_control`
7. Extensions: `bot_registry` (+4 privacy columns + `cross_template_enabled`), `f_cross_bot_kb_entries` (+4 columns)

### 8.2 Feature Flags (all default `false` for safe rollout)
- `CROSS_BOT_QUALITY_GATES`
- `CROSS_BOT_CROSS_TEMPLATE`
- `CROSS_BOT_ML_CONFLICTS`
- `CROSS_BOT_ANALYTICS` (dashboard)

### 8.3 Rollout Order
1. Deploy migrations + privacy controls (no behavior change)
2. Enable `CROSS_BOT_QUALITY_GATES` in staging → validate review flow
3. Enable `CROSS_BOT_CROSS_TEMPLATE` for beauty→barber pilot
4. Enable `CROSS_BOT_ML_CONFLICTS` after 50+ resolved conflicts training data
5. Enable `CROSS_BOT_ANALYTICS` dashboard in Godfather UI

---

## 9. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| Cross-template bridges propagate wrong answers | Similarity threshold 0.85 + industry_category gating + review queue for bridged entries |
| ML model predicts wrong resolution | Fallback to weighted voting; human review for low-confidence predictions; continuous retraining |
| Privacy controls confusing for owners | Simple toggle UI; default ON; clear labels per data type; audit log |
| Analytics dashboard performance | Pre-aggregated daily table; indexes on (date, template); pagination |
| Review queue backlog | TTL 7 days → auto-expire to failed; daily digest prioritization |

---

## 10. Mapping to SI-4 v1 & SI-3-v2

| v2 Feature | Maps to v1 | Maps to SI-3-v2 |
|------------|------------|-----------------|
| Quality gate | Extends `propagation_engine.py` | Reuses `AUTO_THRESHOLD=0.7`, `REVIEW_THRESHOLD=0.4`, `QualityGateResult` |
| Approval workflow | New review queue table | Reuses `CrossBotReviewQueue` pattern, daily digest infra, Telegram inline UX |
| Weighted metrics | New `confidence_breakdown` on `CrossBotKBEntry` | Reuses `confidence` + `metadata` pattern from `AnswerResult` |
| Analytics dashboard | New daily aggregation table | New component; reuses Godfather web UI patterns |
| Cross-template learning | New `CrossTemplateBridge` table | Reuses `normalize_question` + fuzzy match from SI-3-v2 KB reuse |
| ML conflict resolution | New training table + model | New component; reuses conflict resolution pattern from v1 |
| Privacy controls | New `PrivacyControl` table + BotRegistry cols | Reuses per-bot config pattern from SI-1 `bot_id` scoping |

---

## 11. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-08-31-si4-v2-crossbot-quality-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**