# SI-1: OutcomeTracker Design Specification

**Status**: Draft → For Review  
**Created**: 2026-08-28  
**Related**: Backlog item SI-1 (Self-Improving Bot System)  
**Prerequisites**: F5-8 Onboarding, F6-8 Father Bot orchestration, existing `AiDecision`/`BotEvent` pipeline

---

## 1. Overview & Goals

### Problem
The system detects knowledge gaps (missing services, locations, schedules, KB answers) and creates proposals (`AiDecision`). Proposals are approved and applied, but **there is no measurement of whether the applied change actually solved the problem**.

Example: Bot detects missing "Haircut" service → proposal created → human approves → service added to DB. **But did client questions about "haircut price" actually decrease?** Currently unknown.

### Goal
Implement **OutcomeTracker** — a measurement layer that quantifies the effect of every applied proposal, enabling:
- **Evidence-based auto-approval** (SI-2): only auto-approve proposals with proven positive outcomes
- **Proactive KB enrichment** (SI-3): identify which KB entries actually reduce repeat questions
- **Cross-bot learning** (SI-4): share "what works" across bots in same industry

### Success Criteria
| Metric | Target |
|--------|---------|
| Measurement coverage | >80% of applied decisions measured within 30 days |
| Statistical significance | p < 0.05 for reported improvements |
| False positive rate | <10% (via manual validation sample) |
| Dashboard latency | <2s for 90-day view |
| Alert precision | >90% for negative outcome alerts |

---

## 2. Architecture & Data Model

### 2.1 Core Components
```
src/father/selfimprove/
├── outcome_tracker.py      # Core measurement logic + scheduled job
├── metrics.py              # Aggregation functions per gap type/bot/period
├── feedback.py             # Client feedback collection (booking + visit)
├── alerts.py               # Negative outcome alerts + auto-rollback
└── models.py               # SQLAlchemy models for new tables
```

### 2.2 Database Migrations (3 Alembic migrations)

#### Migration 1: `f_question_log` table
```sql
CREATE TABLE father.f_question_log (
    id BIGSERIAL PRIMARY KEY,
    bot_id VARCHAR(255) NOT NULL REFERENCES father.f_bot_registry(bot_id),
    event_key VARCHAR(64),                    -- links to father.bot_events
    question_text TEXT NOT NULL,
    detected_intent VARCHAR(50),              -- 'price', 'location', 'schedule', 'kb', 'other'
    language VARCHAR(10) DEFAULT 'sr',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_question_log_bot_intent ON father.f_question_log(bot_id, detected_intent);
CREATE INDEX idx_question_log_created ON father.f_question_log(created_at);
-- Optional: GIN index for full-text search
-- CREATE INDEX idx_question_log_fts ON father.f_question_log USING gin(to_tsvector('serbian', question_text));
```

#### Migration 2: `f_outcome_measurements` table
```sql
CREATE TABLE father.f_outcome_measurements (
    id BIGSERIAL PRIMARY KEY,
    decision_id INTEGER NOT NULL REFERENCES father.f_ai_decisions(id),
    bot_id VARCHAR(255) NOT NULL REFERENCES father.f_bot_registry(bot_id),
    metric_type VARCHAR(50) NOT NULL,              -- 'question_reduction', 'booking_rate', 'feedback_score'
    metric_value FLOAT NOT NULL,                   -- e.g., -0.35 = 35% reduction
    measurement_window_days INTEGER NOT NULL,      -- 1, 7, 30, 90
    sample_before INTEGER NOT NULL,                -- question count in before period
    sample_after INTEGER NOT NULL,                 -- question count in after period
    p_value FLOAT,                                 -- statistical significance
    outcome_status VARCHAR(20),                    -- 'improved', 'no_change', 'worsened', 'insufficient_data'
    measured_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    details JSONB DEFAULT '{}'                     -- extra context (e.g., {"baseline_count": 12, "after_count": 8})
);

CREATE INDEX idx_outcome_meas_decision ON father.f_outcome_measurements(decision_id);
CREATE INDEX idx_outcome_meas_bot ON father.f_outcome_measurements(bot_id);
CREATE INDEX idx_outcome_meas_status ON father.f_outcome_measurements(outcome_status);
```

#### Migration 3: Extend `f_ai_decisions` (add columns)
```sql
ALTER TABLE father.f_ai_decisions ADD COLUMN IF NOT EXISTS
    outcome_status VARCHAR(20) DEFAULT 'pending',        -- 'pending', 'improved', 'no_change', 'worsened', 'insufficient_data'
    first_measured_at TIMESTAMP WITH TIME ZONE,
    last_measured_at TIMESTAMP WITH TIME ZONE,
    outcome_summary JSONB DEFAULT '{}';                  -- latest measurement snapshot
```

#### Migration 4: Extend `f_ai_decisions` with rollback info (optional)
```sql
ALTER TABLE father.f_ai_decisions ADD COLUMN IF NOT EXISTS
    rollback_info JSONB;  -- {"action": "disable_service", "target_id": 123, "reason": "outcome_worsened"}
```

### 2.3 New Models (`src/father/selfimprove/models.py`)
```python
class QuestionLog(Base):
    __tablename__ = "f_question_log"
    __table_args__ = {"schema": FATHER_SCHEMA}
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(255), ForeignKey("father.f_bot_registry.bot_id"))
    event_key: Mapped[str | None] = mapped_column(String(64))
    question_text: Mapped[str] = mapped_column(Text)
    detected_intent: Mapped[str | None] = mapped_column(String(50))
    language: Mapped[str] = mapped_column(String(10), default="sr")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: now_aware())

class OutcomeMeasurement(Base):
    __tablename__ = "f_outcome_measurements"
    __table_args__ = {"schema": FATHER_SCHEMA}
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    decision_id: Mapped[int] = mapped_column(Integer, ForeignKey("father.f_ai_decisions.id"))
    bot_id: Mapped[str] = mapped_column(String(255), ForeignKey("father.f_bot_registry.bot_id"))
    metric_type: Mapped[str] = mapped_column(String(50))      # 'question_reduction', 'booking_rate', 'feedback_score'
    metric_value: Mapped[float] = mapped_column(Float)
    measurement_window_days: Mapped[int] = mapped_column(Integer)
    sample_before: Mapped[int] = mapped_column(Integer)
    sample_after: Mapped[int] = mapped_column(Integer)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str] = mapped_column(String(20))    # 'improved', 'no_change', 'worsened', 'insufficient_data'
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: now_aware())
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
```

---

## 3. Measurement Logic

### 3.1 Primary Metrics (Per Gap Type)

| Gap Type | Primary Metric | Detection Logic |
|----------|---------------|-----------------|
| **service** | Question Reduction Rate | `(q_before - q_after) / q_before` where `q` = count of `question_log` with `detected_intent='price'` AND `question_text` mentions service name (fuzzy match) |
| **location** | Location Query Reduction | Same, `detected_intent='location'` |
| **schedule_override** | Schedule Query Reduction | `detected_intent='schedule'` |
| **kb_answer** | Repeat Question Elimination | Exact match count of `question_text` before vs after `executed_at` |

### 3.2 Measurement Windows
| Window | Purpose | Cron Schedule |
|--------|---------|---------------|
| **1 day** | Immediate breakage detection | Daily, 02:00 UTC |
| **7 days** | Immediate behavioral change | Daily, 02:00 UTC |
| **30 days** | Short-term adoption | Daily, 02:00 UTC |
| **90 days** | Long-term retention | Daily, 02:00 UTC |

### 3.3 Measurement Algorithm
```python
async def measure_outcome(decision_id: int, window_days: int) -> OutcomeMeasurement:
    decision = await get_decision(decision_id)
    if not decision.executed_at:
        return None  # not applied yet
    
    window = timedelta(days=window_days)
    before_start = decision.executed_at - timedelta(days=window_days)
    before_end = decision.executed_at
    after_start = decision.executed_at
    after_end = decision.executed_at + timedelta(days=window_days)
    
    # Skip if after period not yet complete
    if after_end > now_aware():
        return None
    
    # Get question counts from question_log
    before_count = await count_questions(decision, before_start, before_end)
    after_count = await count_questions(decision, after_start, after_end)
    
    if before_count < MIN_SAMPLE_SIZE (5):
        return OutcomeMeasurement(..., outcome_status="insufficient_data")
    
    reduction = (before_count - after_count) / before_count
    p_value = statistical_test(before_count, after_count)  # chi-squared or proportion z-test
    
    if p_value < 0.05 and reduction > 0.1:
        status = "improved"
    elif p_value < 0.05 and reduction < -0.1:
        status = "worsened"
    else:
        status = "no_change"
    
    return OutcomeMeasurement(
        decision_id=decision.id,
        metric_type="question_reduction",
        metric_value=reduction,
        measurement_window_days=window_days,
        sample_before=before_count,
        sample_after=after_count,
        p_value=p_value,
        outcome_status=status,
        details={"service_name": extract_service_name(decision), ...}
    )
```

### 3.4 Intent Detection for `question_log`
- **Regex first** (fast, deterministic): price patterns ("koliko košta", "cena"), location ("gde se", "adresa"), schedule ("radno vreme", "kada radite")
- **LLM fallback** for ambiguous cases (Groq, temperature=0.1)
- Cache intent in `question_log.detected_intent`

---

## 4. Feedback Collection

### 4.1 Two Separate Flows

| Trigger | Event | Question | Scale | Stored As |
|---------|-------|----------|-------|-----------|
| **After booking** | `appointment_booked` | "Da li vam je bot pomogao da nađete uslugu?" | 1-5 (★) | `metric_type='feedback_booking'` |
| **After visit** | `client_visit` | "Kako vam je usluga?" | 1-5 (★) + optional text | `metric_type='feedback_visit'` |

### 4.2 Implementation
- **Inline keyboard** with 1-5 buttons + "Preskoči"
- Store in `f_outcome_measurements` with `metric_type='feedback_score'`, `details={"feedback_type": "booking|visit"}`
- **No PII** — only bot_id, score, timestamp

---

## 5. Alerting & Safety

### 5.1 Negative Outcome Alerts
```python
async def check_negative_outcomes(db_cfg):
    measurements = await get_recent_measurements(status="worsened")
    for m in measurements:
        await send_alert(
            bot_id=m.bot_id,
            title="⚠️ Negativan ishod predloga",
            body=f"Decision {m.decision_id} ({m.metric_type}): {m.metric_value:.1%} change, p={m.p_value:.3f}",
            action_url=f"/decisions/{m.decision_id}"
        )
```

### 5.2 Auto-Rollback (Opt-In, Configurable)
```python
# In f_ai_decisions.rollback_info:
{
    "action": "disable_service",
    "target_id": 123,
    "reason": "outcome_worsened",
    "triggered_by": "outcome_tracker",
    "triggered_at": "2026-08-28T10:00:00Z"
}

# Only executed if:
# 1. outcome_status == "worsened" AND p_value < 0.01
# 2. AUTO_ROLLBACK_ENABLED=true (env var)
# 3. Human not already intervened
```

### 5.3 Retention & Privacy
- **question_log**: Auto-purge after **90 days** (GDPR)
- **outcome_measurements**: Keep **2 years** (analytics)
- **Purge job**: Daily via `pg_cron` or scheduled task

---

## 6. Integration Points

### 6.1 Weekly Review Extension (`weekly_review.py`)
```python
async def add_outcome_section(report, bot_id):
    outcomes = await get_recent_outcomes(bot_id, days=7)
    if outcomes:
        report.sections.append(Section(
            title="📊 Ishodi predloga (7 dana)",
            content=format_outcomes(outcomes)
        ))
```

### 6.2 Monthly Report Extension (`monthly_report.py`)
```python
async def add_outcome_summary(report, bot_id):
    summary = await get_outcome_summary(bot_id, days=30)
    # e.g., "5 predloga primljeno → 3 improved, 1 no_change, 1 worsened"
```

### 6.3 Father Bot Scheduled Job
```python
# In father/monitor.py or new scheduled task
async def daily_outcome_job():
    for window in [1, 7, 30, 90]:
        decisions = await get_decisions_ready_for_measurement(window)
        for d in decisions:
            await measure_outcome(d.id, window)
```

---

## 7. Failure Handling & Reliability

### 7.1 Idempotent Measurement Job
- **Unique constraint**: `(decision_id, measurement_window_days)` on `f_outcome_measurements`
- Job can run multiple times safely — upsert on conflict

### 7.2 Retry + Dead Letter
```python
# Celery/APScheduler retry policy
retry_policy = {
    "max_retries": 3,
    "interval_start": 60,    # 1 min
    "interval_step": 300,    # 5 min
    "interval_max": 3600,    # 1 hour
}
# On final failure → write to dead_letter table + alert
```

### 7.3 Backfill Strategy (Historical Decisions)
```bash
# One-time script for existing applied decisions
python -m father.selfimprove.outcome_tracker backfill --windows 7,30,90
```

---

## 8. API Contract

### GET `/outcomes/{bot_id}`
```json
{
  "bot_id": "bot_123",
  "summary": {
    "total_decisions": 23,
    "measured": 18,
    "improved": 10,
    "no_change": 5,
    "worsened": 2,
    "insufficient_data": 3
  },
  "by_gap_type": {
    "service": {"improved": 6, "no_change": 2, "worsened": 1},
    "location": {"improved": 2, "no_change": 1},
    "kb_answer": {"improved": 2, "no_change": 2}
  },
  "recent_measurements": [
    {
      "decision_id": 456,
      "gap_type": "service",
      "summary": "Dodata usluga 'Haircut'",
      "window_days": 30,
      "metric_value": -0.42,
      "outcome_status": "improved",
      "measured_at": "2026-08-28T02:00:00Z"
    }
  ]
}
```

### GET `/outcomes/{bot_id}/decisions/{decision_id}`
```json
{
  "decision_id": 456,
  "measurements": [
    {"window_days": 1, "metric_value": -0.15, "status": "improved", "p_value": 0.12},
    {"window_days": 7, "metric_value": -0.38, "status": "improved", "p_value": 0.003},
    {"window_days": 30, "metric_value": -0.42, "status": "improved", "p_value": 0.001},
    {"window_days": 90, "metric_value": -0.35, "status": "improved", "p_value": 0.008}
  ],
  "feedback": [
    {"type": "booking", "score": 5, "created_at": "..."},
    {"type": "visit", "score": 4, "created_at": "..."}
  ]
}
```

---

## 9. Migration Strategy

### 9.1 Alembic Migrations (4 files)
1. `xxxx_add_question_log.py`
2. `xxxx_add_outcome_measurements.py`
3. `xxxx_extend_ai_decisions_outcome.py`
4. `xxxx_add_rollback_info.py`

### 9.2 Backfill Script
```bash
# Run after migrations
python -m father.selfimprove.outcome_tracker backfill \
  --windows 7,30,90 \
  --min-sample 5 \
  --dry-run  # first run
```

### 9.3 Rollback Plan
```bash
# If issues:
alembic downgrade -1  # per migration
# Data preserved in tables; columns nullable
```

---

## 10. Configuration

| Env Var | Default | Description |
|---------|---------|-------------|
| `OUTCOME_MIN_SAMPLE_SIZE` | 5 | Minimum questions in before period |
| `OUTCOME_WINDOWS_DAYS` | 1,7,30,90 | Measurement windows (comma-separated) |
| `OUTCOME_SIGNIFICANCE_THRESHOLD` | 0.05 | p-value threshold |
| `OUTCOME_IMPROVEMENT_THRESHOLD` | 0.10 | Minimum reduction for "improved" |
| `AUTO_ROLLBACK_ENABLED` | false | Enable auto-rollback on negative outcome |
| `QUESTION_LOG_RETENTION_DAYS` | 90 | Auto-purge after N days |
| `FEEDBACK_ENABLED` | true | Enable client feedback collection |

---

## 11. Testing Strategy

### Unit Tests
- `test_outcome_tracker.py`: `measure_outcome()` with mocked DB
- `test_metrics.py`: Aggregation functions per gap type
- `test_alerts.py`: Negative outcome → alert sent
- `test_feedback.py`: Booking/visit feedback stored correctly

### Integration Tests
- Full pipeline: decision → apply → measure → alert
- Backfill script on test DB with historical data

### Load Tests
- 1000 decisions × 4 windows = 4000 measurements/day
- Verify cron completes < 60s

---

## 12. Rollout Plan

| Phase | Duration | Deliverable |
|-------|----------|-------------|
| **1. Migrations + Models** | 2 days | 4 Alembic migrations, SQLAlchemy models |
| **2. Core Tracker** | 3 days | `outcome_tracker.py` + scheduled job |
| **3. Question Log + Intent** | 2 days | `question_log` table, intent detection |
| **4. Feedback Collection** | 2 days | Booking + visit feedback flows |
| **5. Alerts + Rollback** | 2 days | Negative outcome alerts, opt-in rollback |
| **6. Dashboard API** | 2 days | `/outcomes/{bot_id}` endpoints |
| **7. Integration + Tests** | 2 days | Weekly review, monthly report, backfill |
| **Total** | **~15 days** | |

---

## 13. Dependencies & Risks

| Dependency | Risk | Mitigation |
|------------|------|------------|
| `BotEvent` question text | Currently not stored | Add `question_log` table first (Migration 1) |
| Intent detection accuracy | LLM fallback may misclassify | Regex first, LLM fallback; manual review sample |
| Statistical validity | Small sample sizes | Min sample size = 5; "insufficient_data" status |
| GDPR on question_log | Personal data in questions | 90-day auto-purge; no PII in measurements |

---

## 13. Approval Gate

> **Spec written and committed to `docs/superpowers/specs/2026-08-28-outcome-tracker-design.md`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan.**
