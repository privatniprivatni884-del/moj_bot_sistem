# SI-4: Cross-Bot Pattern Mining Design Specification

**Status**: Draft → For Review
**Created**: 2026-08-29
**Related**: Backlog item SI-4 (Self-Improving Bot System)
**Prerequisites**: SI-1 (OutcomeTracker), SI-2 (Auto-approve), SI-3 (Proactive KB) — done

---

## 1. Overview & Goals

### Problem
Each bot learns independently from its own clients' questions. When 50 frizer bots all get asked "koliko kosta friziranje?", each one independently detects the gap, creates a proposal, and waits for owner approval. This is redundant — the answer ("friziranje kosa 1500 RSD, 30 min") is the same across all frizers.

### Goal
Implement **Cross-Bot Pattern Mining** — a system that learns patterns across all bots of the same template/industry, and shares validated knowledge (KB answers, missing services, schedule patterns) across bots of the same template/industry.

### Success Criteria
| Metric | Target |
|--------|---------|
| Knowledge reuse rate | ≥ 80% of KB answers reused across same-template bots |
| Missing service detection | Detect ≥ 5 missing services per template/month |
| Propagation latency | KB answer propagates to 90% of same-template bots within 24h |
| Conflict rate | < 2% of propagated answers require manual resolution |
| Opt-out adoption | ≥ 95% bots opted-in by default |

---

## 2. Scope

### In scope (MVP)
- **Template-based grouping** — bots grouped by `BotRegistry.template` (frizer, zubar, frizer, etc.)
- **Cross-bot KB propagation** — validated KB answers propagate to all same-template bots
- **Missing service detection** — detect services clients ask about but don't exist in any bot of that template
- **Conflict resolution (MVP)** — weighted by appointment volume; manual approval for conflicts
- **Opt-out flag** — `BotRegistry.cross_learning_enabled` (default `true`)
- **Template versioning** — KB entries tagged with template version

### Out of scope (v2+)
- Cross-template learning (frizer → barber)
- Automatic conflict resolution with ML
- Quality scoring / helpfulness ratings on KB answers
- Advanced analytics dashboard (cross-bot analytics)
- A/B testing of propagated answers (SI-5)
- Cross-bot schedule optimization

---

## 3. Architecture

### 3.1 Data Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        CROSS-BOT PATTERN MINING PIPELINE                    │
└─────────────────────────────────────────────────────────────────────────────┘

  ┌──────────────┐     ┌──────────────────┐     ┌────────────────────────┐
  │  QuestionLog │────▶│  Pattern Mining  │────▶│  CrossBotPattern table │
  │  (per bot)   │     │  (per template)  │     │  (aggregated patterns) │
  └──────────────┘     └──────────────────┘     └───────────┬────────────┘
                                                              │
                          ┌───────────────────────────────────┘
                          ▼
                 ┌────────────────────────┐
                 │  Pattern Evaluation    │
                 │  (confidence, volume,  │
                 │   conflict check)      │
                 └───────────┬────────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
      ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
      │ Missing     │ │ KB Answer   │ │ Schedule    │
      │ Service     │ │ Propagation │ │ Pattern     │
      │ Detection   │ │             │ │ Mining      │
      └─────────────┘ └─────────────┘ └─────────────┘
              │              │              │
              ▼              ▼              ▼
       ┌─────────────────────────────────────────┐
       │      Propagation Engine                 │
       │  - Opt-out check                        │
       │  - Template version check               │
       │  - Conflict resolution (weighted)       │
       │  - Upsert KB / MissingService / Schedule│
       └─────────────────────────────────────────┘
```

### 3.2 Component Responsibilities

#### `src/father/selfimprove/crossbot_mining.py` (core orchestrator)
- `mine_patterns(template, window_days) -> CrossBotPatterns` — aggregate QuestionLog per template
- `evaluate_patterns(patterns) -> EvaluatedPatterns` — confidence, conflict detection
- `propagate_knowledge(evaluated) -> PropagationResult` — upsert KB, MissingService, Schedule

#### `src/father/selfimprove/missing_service_detector.py`
- `detect_missing_services(template, window_days) -> List[MissingServiceCandidate]`
- Compares QuestionLog intents vs existing services per template

#### `src/father/selfimprove/schedule_pattern_miner.py`
- `mine_schedule_patterns(template) -> SchedulePattern`
- Detects common working hours, peak hours per template

#### `src/father/selfimprove/propagation_engine.py`
- `propagate_kb_answer(template, question, answer, source_bot) -> PropagationResult`
- `propagate_missing_service(template, service_name, details) -> PropagationResult`
- `resolve_conflict(existing_answers, new_answer) -> ResolvedAnswer` — weighted by appointment volume

#### `src/father/selfimprove/template_versioning.py`
- `get_template_version(template) -> str`
- `is_compatible(template_version, kb_entry_version) -> bool`

---

## 4. Data Models

### 4.1 New Tables (Father Schema)

#### `CrossBotPattern` — aggregated patterns per template
```sql
CREATE TABLE f_cross_bot_patterns (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    intent VARCHAR(50) NOT NULL,           -- price, location, schedule, other
    normalized_question TEXT NOT NULL,
    question_hash VARCHAR(64) NOT NULL,    -- hash for dedup
    occurrence_count INT NOT NULL DEFAULT 1,
    unique_bots INT NOT NULL DEFAULT 1,    -- how many bots asked
    total_appointments BIGINT NOT NULL DEFAULT 0,  -- weighted volume
    intent_distribution JSONB,             -- {price: 80, location: 20}
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (template, question_hash)
);
```

#### `MissingServiceCandidate` — detected missing services
```sql
CREATE TABLE f_missing_service_candidates (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    service_name VARCHAR(255) NOT NULL,
    intent VARCHAR(50) NOT NULL,           -- usually "price"
    request_count INT NOT NULL DEFAULT 1,
    unique_bots INT NOT NULL DEFAULT 1,
    suggested_price INT,                   -- if detectable from context
    suggested_duration INT,                -- if detectable
    status VARCHAR(20) NOT NULL DEFAULT 'candidate',  -- candidate/validated/rejected/propagated
    validated_by_owner BOOLEAN DEFAULT FALSE,
    validated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (template, service_name)
);
```

#### `CrossBotKBEntry` — propagated KB entries
```sql
CREATE TABLE f_cross_bot_kb_entries (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    question_text TEXT NOT NULL,
    answer_text TEXT NOT NULL,
    intent VARCHAR(50) NOT NULL,
    source_bot_id VARCHAR(255) NOT NULL,
    template_version VARCHAR(50),          -- template version at creation
    confidence FLOAT NOT NULL DEFAULT 1.0, -- 0.0-1.0
    conflict_resolution VARCHAR(50),       -- auto_weighted, manual, auto_first
    source_bot_appointments BIGINT,        -- for weighting
    target_bots JSONB,                     -- list of bot_ids propagated to
    propagated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (template, question_hash)
);
```

#### `CrossBotConflict` — conflict tracking
```sql
CREATE TABLE f_cross_bot_conflicts (
    id BIGSERIAL PRIMARY KEY,
    template VARCHAR(255) NOT NULL,
    question_hash VARCHAR(64) NOT NULL,
    conflicting_answers JSONB NOT NULL,    -- {bot_id: {answer, appointments}}
    resolution VARCHAR(50),                -- auto_weighted, manual, pending
    resolved_answer TEXT,
    resolved_by VARCHAR(50),               -- auto, owner_id, admin
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### BotRegistry extension
```sql
ALTER TABLE bot_registry ADD COLUMN cross_learning_enabled BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE bot_registry ADD COLUMN industry_category VARCHAR(100);  -- beauty, medical, fitness, etc.
```

#### KnowledgeBase extension (Child Schema)
```sql
ALTER TABLE knowledge_base ADD COLUMN cross_bot_source BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE knowledge_base ADD COLUMN source_template VARCHAR(255);
ALTER TABLE knowledge_base ADD COLUMN source_bot_id VARCHAR(255);
ALTER TABLE knowledge_base ADD COLUMN template_version VARCHAR(50);
```

### 4.2 Model Updates (SQLAlchemy)
- `BotRegistry`: add `cross_learning_enabled`, `industry_category`
- `KnowledgeBase`: add `cross_bot_source`, `source_template`, `source_bot_id`, `template_version`
- New models: `CrossBotPattern`, `MissingServiceCandidate`, `CrossBotKBEntry`, `CrossBotConflict`

---

## 5. Core Algorithms

### 5.1 Pattern Mining (per template, daily)
```python
async def mine_patterns(template: str, window_days: int = 7) -> List[CrossBotPattern]:
    # 1. Get QuestionLog entries for template in window
    # 2. Normalize questions (diacritics, punctuation, case, language)
    # 3. Group by normalized_question + intent
    # 4. Count: occurrences, unique bots, total appointments (weight)
    # 4. Filter: min_occurrences >= 3, min_unique_bots >= 2
    # 5. Upsert into CrossBotPattern
```

### 5.2 Missing Service Detection
```python
async def detect_missing_services(template: str, window_days: int = 30) -> List[MissingServiceCandidate]:
    # 1. Get price-intent questions for template in window
    # 2. Extract service names from questions
    # 3. Check if service exists in ANY bot of this template (Service table)
    # 4. If NOT found in ANY bot → candidate
    # 5. Aggregate by service_name, count requests, unique bots
    # 6. Filter: min_requests >= 5, min_unique_bots >= 2
```

### 5.3 Conflict Resolution (Weighted Voting)
```python
def resolve_conflict(conflicting_answers: List[AnswerWithWeight]) -> ResolvedAnswer:
    # Each answer has: answer_text, bot_id, appointment_volume
    # Weight = log(1 + appointment_volume) * confidence
    # If one answer > 60% total weight → auto_resolve
    # Else if top 2 within 10% → manual review (create CrossBotConflict)
    # Else → auto_pick highest weight
```

### 5.3 Propagation Rules
- Only propagate to bots with `cross_learning_enabled = TRUE`
- Only same `template` (or same `industry_category` if configured)
- Check `template_version` compatibility
- Skip if target bot already has similar KB entry (fuzzy match > 85%)
- Max propagation batch: 50 bots per run

---

## 6. Configuration (Env Vars)

| Env Var | Default | Description |
|---------|---------|-------------|
| `CROSS_BOT_ENABLED` | `false` | Master switch |
| `CROSS_BOT_MIN_OCCURRENCES` | `3` | Min occurrences to mine pattern |
| `CROSS_BOT_MIN_BOTS` | `2` | Min unique bots for pattern |
| `CROSS_BOT_MIN_REQUESTS_MISSING` | `5` | Min requests for missing service |
| `CROSS_BOT_CONFLICT_THRESHOLD` | `0.6` | Auto-resolve if weight > 60% |
| `CROSS_BOT_BATCH_LIMIT` | `50` | Max bots per propagation run |
| `CROSS_BOT_CRON_HOUR` | `4` | UTC hour for daily mining |
| `CROSS_BOT_WINDOW_DAYS` | `7` | Mining window for patterns |

---

## 7. Testing Strategy

### Unit Tests
- Pattern mining: normalization, grouping, filtering
- Missing service detection: false positive/negative rates
- Conflict resolution: weighted voting, tie-breaking
- Propagation: opt-out, version check, duplicate skip

### Integration Tests
- Full pipeline: QuestionLog → Pattern → KB propagation
- Opt-out bot skipped
- Template version mismatch skipped
- Conflict creates CrossBotConflict record

### Test Data Fixtures
- 3 frizer bots with overlapping questions
- 2 zubar bots with different schedules
- 1 opted-out bot

---

## 8. Rollout / Migration

### Migrations
1. `f_cross_bot_patterns` table
2. `f_missing_service_candidates` table
3. `f_cross_bot_kb_entries` table
4. `f_cross_bot_conflicts` table
4. `BotRegistry.cross_learning_enabled`, `industry_category`
5. `KnowledgeBase` extensions (cross_bot_source, source_template, source_bot_id, template_version)

### Feature Flag
- `CROSS_BOT_ENABLED=false` default → enable per template/owner after validation

### Backfill
- Optional: backfill patterns from existing QuestionLog (last 90 days)

---

## 9. Dependencies & Risks

| Dependency | Risk | Mitigation |
|------------|------|------------|
| `QuestionLog` quality | Low intent detection accuracy → bad patterns | High-confidence intent only; human review for low confidence |
| Template consistency | Inconsistent template names | Normalize template names on BotRegistry create |
| Data volume | QuestionLog grows large | Partition by date; TTL 90 days |
| Conflict spam | Too many conflicts → manual overload | High threshold (60%); batch review UI (v2) |

---

## 9. Approval Gate

> **Spec written to `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**