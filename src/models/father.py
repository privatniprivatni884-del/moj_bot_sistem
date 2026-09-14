from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(JSON(), "sqlite")


class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_questions"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(20), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answered: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_text: Mapped[str] = mapped_column(Text, default="")


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_answers"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)


class BotRegistry(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_registry"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    token_encrypted: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    template: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    last_report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    cross_learning_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    industry_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    language_preference: Mapped[str | None] = mapped_column(String(10), nullable=True)
    privacy_kb_propagation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    privacy_schedule_mining: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    privacy_missing_service: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cross_template_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    experiment_bucket: Mapped[str | None] = mapped_column(String(20), nullable=True)


class DailyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "daily_reports"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    report_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    revenue: Mapped[float] = mapped_column(Float, default=0.0)
    no_shows: Mapped[int] = mapped_column(Integer, default=0)
    insights: Mapped[str] = mapped_column(Text, default="")


class AnalyticsAggregate(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "analytics_aggregates"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    unique_clients: Mapped[int] = mapped_column(Integer, default=0)


class ExtensionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "extension_logs"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")


class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    returning_clients: Mapped[int] = mapped_column(Integer, default=0)

    questions_total: Mapped[int] = mapped_column(Integer, default=0)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_bookings: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_cancellations: Mapped[int] = mapped_column(Integer, default=0)
    cancellation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    visited_not_booked: Mapped[int] = mapped_column(Integer, default=0)


class BotDeployment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_deployments"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="deployed")
    log: Mapped[str] = mapped_column(Text, default="")


class FeatureRequest(Base, IdentifiedMixin):
    __tablename__ = "feature_requests_father"
    __table_args__ = {}

    child_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    request_type: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    times_requested: Mapped[int] = mapped_column(Integer, default=1)
    first_requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    is_sent_to_godfather: Mapped[bool] = mapped_column(Boolean, default=False)


class AiInsight(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_ai_insights"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    insight_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info")
    title: Mapped[str] = mapped_column(String(255), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    action_required: Mapped[bool] = mapped_column(Boolean, default=False)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiDecision(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_ai_decisions"
    __table_args__ = (
        Index(
            "uq_f_ai_decisions_gap_key_pending",
            "gap_key",
            unique=True,
            sqlite_where=text("status = 'pending'"),
            postgresql_where=text("status = 'pending'"),
        ),
        {"schema": FATHER_SCHEMA},
    )

    decision_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[str] = mapped_column(Text, default="{}")
    solution: Mapped[str] = mapped_column(Text, default="{}")
    reviewed_by: Mapped[str] = mapped_column(String(50), default="father")
    escalated_to: Mapped[str | None] = mapped_column(String(50), nullable=True)
    human_override: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_level: Mapped[str] = mapped_column(String(20), default="info")
    gap_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome_status: Mapped[str] = mapped_column(String(20), server_default="pending")
    first_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome_summary: Mapped[str] = mapped_column(Text, server_default="{}")
    rollback_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AiCostLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_cost_log"
    __table_args__ = {}

    agent_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experiment_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)


class AiDecisionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_decision_log"
    __table_args__ = {}

    decision_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(50), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class BotEvent(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_events"
    __table_args__ = (
        UniqueConstraint("bot_id", "event_key", name="uq_bot_events_bot_id_event_key"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    event_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)


class SupervisorReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "supervisor_reports"
    __table_args__ = {}

    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_bots: Mapped[int] = mapped_column(Integer, default=0)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_insights: Mapped[int] = mapped_column(Integer, default=0)
    total_escalations: Mapped[int] = mapped_column(Integer, default=0)
    silent_bots: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")


class QuestionLog(Base, IdentifiedMixin):
    __tablename__ = "f_question_log"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    detected_intent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    language: Mapped[str] = mapped_column(String(10), server_default="sr")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OutcomeMeasurement(Base, IdentifiedMixin):
    __tablename__ = "f_outcome_measurements"
    __table_args__ = {}

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    question_reduction_rate: Mapped[float] = mapped_column(Float, nullable=False)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cost_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_per_interaction: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Legacy fields for backward compatibility
    decision_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    metric_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    metric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    measurement_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)



class Experiment(Base, IdentifiedMixin, TimestampMixin):
    """A/B experiment definition."""
    __tablename__ = "f_experiments"
    __table_args__ = {}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    template: Mapped[str] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    variant_type: Mapped[str] = mapped_column(String(20), nullable=False)
    traffic_allocation: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    holdout_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    ramp_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    guardrail_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    sequential_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    power_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    winner_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bandit_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bandit_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bandit_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    bandit_reward_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Cohort extensions (SI-5 v2-3)
    cohort_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cohort_allocation: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    assignment_ttl_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cohort_consistency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Cross-template extensions (SI-5 v2-4)
    cross_template_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_templates: Mapped[list[str] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    bridge_strategy: Mapped[str | None] = mapped_column(String(20), nullable=True)
    propagation_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    burn_in_pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    exploitation_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.95)
    # Power analysis summary (SI-5 v2-2)
    summary: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    # Audit trail columns (SI-5 v2-5)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    concluded_by: Mapped[str | None] = mapped_column(String(50), nullable=True)


class ExperimentVariant(Base, IdentifiedMixin, TimestampMixin):
    """Variant definition within an experiment."""
    __tablename__ = "f_experiment_variants"
    __table_args__ = (
        UniqueConstraint("experiment_id", "name", name="uq_exp_variant_name"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_control: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bandit_reward_type: Mapped[str | None] = mapped_column(String(50), nullable=True)


class ExperimentAssignment(Base, IdentifiedMixin, TimestampMixin):
    """Persistent assignment of entities to experiment variants."""
    __tablename__ = "f_experiment_assignments"
    __table_args__ = (
        UniqueConstraint("experiment_id", "assignment_type", "assignment_key", name="uq_exp_assignment"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    assignment_type: Mapped[str] = mapped_column(String(20), nullable=False)
    assignment_key: Mapped[str] = mapped_column(String(255), nullable=False)


class ExperimentEvent(Base, IdentifiedMixin, TimestampMixin):
    """Event log for experiment analysis/debugging."""
    __tablename__ = "f_experiment_events"
    __table_args__ = {}

    experiment_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    assignment_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class ExperimentResult(Base, IdentifiedMixin, TimestampMixin):
    """Aggregated results per variant per window."""
    __tablename__ = "f_experiment_results"
    __table_args__ = (
        UniqueConstraint("experiment_id", "variant_id", "window_days", name="uq_exp_result"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    variant_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question_reduction_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cost_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)


class BanditState(Base, IdentifiedMixin, TimestampMixin):
    """Posterior parameters per variant for Thompson Sampling bandit."""
    __tablename__ = "f_bandit_state"
    __table_args__ = (
        UniqueConstraint("experiment_id", "variant_id", name="uq_bandit_state_exp_var"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    alpha: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    beta: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rewards: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # Gaussian Thompson Sampling
    mu: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sigma2: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    n_obs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # UCB
    ucb_sum_rewards: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ucb_n_pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Contextual bandits (LinTS)
    contextual_A: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    contextual_b: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class BanditAllocationLog(Base, IdentifiedMixin, TimestampMixin):
    """Allocation history for bandit experiments."""
    __tablename__ = "f_bandit_allocation_log"
    __table_args__ = (
        Index("ix_bandit_alloc_log_exp", "experiment_id"),
        Index("ix_bandit_alloc_log_exp_created", "experiment_id", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    allocation_probability: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(50), nullable=False)
    context: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class QuestionCounter(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_question_counter"
    __table_args__ = (
        UniqueConstraint("bot_id", "language", "intent", "normalized_question", name="uq_question_counter"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProactiveKBQueue(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_proactive_kb_queue"
    __table_args__ = (
        CheckConstraint("confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)", name="ck_proactive_kb_confidence_range"),
        UniqueConstraint("bot_id", "normalized_question", "intent", "language", name="uq_proactive_kb_queue"),
        Index("ix_proactive_kb_queue_status_retry", "status", "next_retry_at"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    template: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)


class ProactiveKBConfig(Base, IdentifiedMixin, TimestampMixin):
    """Per-bot proactive KB config override (env var fallback otherwise)."""
    __tablename__ = "f_proactive_kb_config"
    __table_args__ = (
        Index("ix_proactive_kb_config_bot", "bot_id"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True, unique=True)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CrossBotPattern(Base, IdentifiedMixin, TimestampMixin):
    """Aggregated question patterns across bots of one template."""
    __tablename__ = "f_cross_bot_patterns"
    __table_args__ = (
        UniqueConstraint("template", "normalized_question", name="uq_cross_bot_pattern"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unique_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_appointments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MissingServiceCandidate(Base, IdentifiedMixin, TimestampMixin):
    """Services clients ask about but no bot in the template offers."""
    __tablename__ = "f_missing_service_candidates"
    __table_args__ = (
        UniqueConstraint("template", "normalized_name", name="uq_missing_service"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_name: Mapped[str] = mapped_column(String(255), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unique_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="candidate")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotKBEntry(Base, IdentifiedMixin, TimestampMixin):
    """Validated KB answers propagated across same-template bots."""
    __tablename__ = "f_cross_bot_kb_entries"
    __table_args__ = (
        UniqueConstraint("template", "question_hash", name="uq_cross_bot_kb"),
        Index("ix_cross_bot_kb_status", "status"),
        Index("ix_cross_bot_kb_experiment", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    conflict_resolution: Mapped[str | None] = mapped_column(String(50), nullable=True)
    propagated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_bot_appointments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    quality_gate_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    confidence_breakdown: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    cross_template_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ml_resolution_predicted: Mapped[str | None] = mapped_column(String(50), nullable=True)
    propagation_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    experiment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)


class CrossBotExperimentEntry(Base, IdentifiedMixin, TimestampMixin):
    """Links SI-5 experiments to cross-bot KB entries during propagation."""
    __tablename__ = "f_cross_bot_experiment_entry"
    __table_args__ = (
        Index("ix_cross_bot_exp_entry_exp", "experiment_id"),
        Index("ix_cross_bot_exp_entry_kb", "crossbot_kb_entry_id"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    crossbot_kb_entry_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    variant_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bucket: Mapped[str | None] = mapped_column(String(50), nullable=True)
    assignment_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bridge_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    propagated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    outcome_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossBotConflict(Base, IdentifiedMixin, TimestampMixin):
    """Conflicting answers across bots pending/auto/manual resolution."""
    __tablename__ = "f_cross_bot_conflicts"
    __table_args__ = {}

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False, default="other")
    conflicting_answers: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    resolution: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    resolved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossBotQualityGate(Base, IdentifiedMixin, TimestampMixin):
    """Quality gate evaluations for cross-bot KB entries."""
    __tablename__ = "f_cross_bot_quality_gate"
    __table_args__ = (
        UniqueConstraint("kb_entry_id", "gate_name", name="uq_quality_gate_entry"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    kb_entry_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gate_name: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotReviewQueue(Base, IdentifiedMixin, TimestampMixin):
    """Review queue for cross-bot KB entries needing human/auto review."""
    __tablename__ = "f_cross_bot_review_queue"
    __table_args__ = (
        Index("ix_cross_bot_review_queue_status", "status"),
        Index("ix_cross_bot_review_queue_template", "template"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_breakdown: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)
    edited_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_bots: Mapped[list[str] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossTemplateBridge(Base, IdentifiedMixin, TimestampMixin):
    """Bridges between templates for cross-template KB sharing."""
    __tablename__ = "f_cross_template_bridge"
    __table_args__ = (
        UniqueConstraint("source_template", "target_template", name="uq_cross_template_bridge"),
        Index("ix_cross_template_bridge_source", "source_template"),
        Index("ix_cross_template_bridge_target", "target_template"),
        Index("ix_cross_template_bridge_category", "industry_category"),
        {"schema": FATHER_SCHEMA},
    )

    source_template: Mapped[str] = mapped_column(String(255), nullable=False)
    target_template: Mapped[str] = mapped_column(String(255), nullable=False)
    industry_category: Mapped[str] = mapped_column(String(100), nullable=False)
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    kb_entries_bridged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    canary_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    canary_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="paused")  # paused, canary, active, disabled
    last_bridge_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Capacity & rate limiting (SI-5 v2-4 §11.1)
    max_concurrent_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_rps: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = unlimited
    current_experiments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_rps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_rps_reset: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=sa.func.now())

    # Per-bridge guardrail config (SI-5 v2-4 §11.4)
    guardrail_cost_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    guardrail_outcome_p_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.1)
    guardrail_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    guardrail_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    guardrail_pause_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    guardrail_pause_metadata: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)

    # Experiment coupling (SI-5 v2-4 §5.1/5.2, §3.3)
    ab_experiments_running: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_propagated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConflictResolutionTraining(Base, IdentifiedMixin, TimestampMixin):
    """Training data for ML conflict resolution models."""
    __tablename__ = "f_conflict_resolution_training"
    __table_args__ = (
        Index("ix_conflict_training_template", "template"),
        Index("ix_conflict_training_conflict", "question_hash"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    features: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    resolution: Mapped[str] = mapped_column(String(50), nullable=False)
    resolved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_training_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    model_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotAnalyticsDaily(Base, IdentifiedMixin, TimestampMixin):
    """Daily aggregated analytics for cross-bot KB propagation."""
    __tablename__ = "f_cross_bot_analytics_daily"
    __table_args__ = (
        UniqueConstraint("template", "date", name="uq_cross_bot_analytics_daily"),
        Index("ix_cross_bot_analytics_date", "date"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    total_kb_entries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    propagated_entries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conflicts_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conflicts_resolved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    cross_template_bridges: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    privacy_denied_propagations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PrivacyControl(Base, IdentifiedMixin, TimestampMixin):
    """Per-bot/per-template privacy controls for KB propagation, schedule mining, missing services."""
    __tablename__ = "f_privacy_control"
    __table_args__ = (
        UniqueConstraint("bot_id", "template", "data_type", name="uq_privacy_control"),
        Index("ix_privacy_control_bot", "bot_id"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True)  # NULL = template-level
    template: Mapped[str] = mapped_column(String(255), nullable=False)
    data_type: Mapped[str] = mapped_column(String(50), nullable=False)  # kb_propagation, schedule_mining, missing_service_detection
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    owner_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_source: Mapped[str | None] = mapped_column(String(50), nullable=True)  # telegram_command, web_ui, migration
    consent_changed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    audit_ref: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class CrossBotPropagationLog(Base, IdentifiedMixin, TimestampMixin):
    """Log of KB entry propagation attempts between bots (for rollback/audit)."""
    __tablename__ = "f_cross_bot_propagation_log"
    __table_args__ = (
        Index("ix_cross_bot_propagation_log_entry", "crossbot_kb_entry_id"),
        Index("ix_cross_bot_propagation_log_status", "status"),
        {"schema": FATHER_SCHEMA},
    )

    crossbot_kb_entry_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    target_bot_ids: Mapped[list[str]] = mapped_column(JSONB_VARIANT, nullable=False)
    source_bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active, revoked
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class CrossTemplateBridgeLog(Base, IdentifiedMixin, TimestampMixin):
    """Log of cross-template bridge operations."""
    __tablename__ = "f_cross_template_bridge_log"
    __table_args__ = (
        Index("ix_bridge_log_bridge", "bridge_id"),
        Index("ix_bridge_log_templates", "source_template", "target_template"),
        {"schema": FATHER_SCHEMA},
    )

    bridge_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)  # created, canary_started, canary_full, paused, disabled, version_conflict
    source_template: Mapped[str] = mapped_column(String(255), nullable=False)
    target_template: Mapped[str] = mapped_column(String(255), nullable=False)
    source_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    log_metadata: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    changed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotExperiment(Base, IdentifiedMixin, TimestampMixin):
    """A/B experiment definitions for cross-bot KB propagation."""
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
    source_experiment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bridge_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrossBotRateLimitState(Base, IdentifiedMixin, TimestampMixin):
    """Rate limiting state for cross-bot operations per bot per template."""
    __tablename__ = "f_cross_bot_rate_limit_state"
    __table_args__ = (
        UniqueConstraint("bot_id", "template", "window_start", name="uq_rate_limit_state"),
        Index("ix_rate_limit_bot_template", "bot_id", "template"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    template: Mapped[str] = mapped_column(String(255), nullable=False)
    operations_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dead_letter_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_operation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ConflictModelRegistry(Base, IdentifiedMixin, TimestampMixin):
    """Registry of trained ML models for conflict resolution."""
    __tablename__ = "f_conflict_model_registry"
    __table_args__ = (
        UniqueConstraint("template", "model_name", "model_version", name="uq_conflict_model_registry"),
        Index("ix_conflict_model_template", "template"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    model_type: Mapped[str] = mapped_column(String(30), nullable=False)
    model_artifact: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="trained")
    trained_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossBotAuditLog(Base, IdentifiedMixin, TimestampMixin):
    """Audit log for cross-bot KB operations."""
    __tablename__ = "f_cross_bot_audit_log"
    __table_args__ = (
        Index("ix_audit_log_template", "template"),
        Index("ix_audit_log_actor", "actor_type", "actor_id"),
        Index("ix_audit_log_entity", "entity_type", "entity_id"),
        Index("ix_audit_log_created", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PromptVersion(Base, IdentifiedMixin, TimestampMixin):
    """Immutable prompt version (SI-6/SI-7)."""
    __tablename__ = "f_prompt_versions"
    __table_args__ = {}

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    change_proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class OptimizerConfig(Base, IdentifiedMixin, TimestampMixin):
    """Runtime-tunable optimizer configuration (SI-6 §10)."""
    __tablename__ = "f_optimizer_config"
    __table_args__ = {}

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    scope: Mapped[str] = mapped_column(String(50), nullable=False, default="global")
    scope_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)


class OptimizerChangeProposal(Base, IdentifiedMixin, TimestampMixin):
    """SI-7 change proposal (prompt/heuristic/model)."""
    __tablename__ = "f_optimizer_change_proposals"
    __table_args__ = {}

    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    change_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target: Mapped[str] = mapped_column(String(150), nullable=False)
    current_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_value: Mapped[str] = mapped_column(Text, nullable=False)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_impact: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)


class ModelRegistryRow(Base, IdentifiedMixin, TimestampMixin):
    """Model registry entry (SI-6 §3)."""
    __tablename__ = "f_model_registry"
    __table_args__ = {}

    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cost_per_1k_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_per_1k_output: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capabilities: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    latency_tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CohortDefinition(Base, IdentifiedMixin, TimestampMixin):
    """Cohort definition with criteria-driven assignment."""
    __tablename__ = "f_cohort_definition"
    __table_args__ = {"schema": FATHER_SCHEMA}

    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    criteria: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    reeval_cron: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reeval_trigger: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    assignment_ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)




class UserCohort(Base, IdentifiedMixin):
    """Global user cohort registry."""
    __tablename__ = "f_user_cohort"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_cohort_user"),
        {"schema": FATHER_SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    cohort_metadata: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={}, name="metadata")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # No auto timestamps - IdentifiedMixin only gives id

class UserCohortHistory(Base, IdentifiedMixin):
    """Audit trail for user cohort changes."""
    __tablename__ = "f_user_cohort_history"
    __table_args__ = ({"schema": FATHER_SCHEMA},)

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    old_cohort: Mapped[str | None] = mapped_column(String(50), nullable=True)
    new_cohort: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str] = mapped_column(String(100), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(50), nullable=False, default="system")
    cohort_history_metadata: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={}, name="metadata")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CohortHealth(Base, IdentifiedMixin):
    """Cohort health metrics snapshot."""
    __tablename__ = "f_cohort_health"
    __table_args__ = (
        UniqueConstraint("cohort_name", "measured_at", name="uq_cohort_health_cohort_time"),
        {"schema": FATHER_SCHEMA},
    )

    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    total_users: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_users: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_users_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    churned_users_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assignment_stability_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    drift_rate_24h: Mapped[float | None] = mapped_column(Float, nullable=True)
    reeval_triggered_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    drift_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    size_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class CohortAssignmentTTL(Base):
    """Per-experiment cohort assignment TTL configuration."""
    __tablename__ = "f_cohort_assignment_ttl"
    __table_args__ = (
        sa.PrimaryKeyConstraint("experiment_id", "cohort_name"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(
        BigInteger, sa.ForeignKey("f_experiments.id"), nullable=False, primary_key=True
    )
    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False, primary_key=True)
    ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    reeval_on_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

_bound_schema = FATHER_SCHEMA
_father_tables: list = []


def rebind_father_schema(schema: str) -> str:
    """Mutira Table.schema svih father tabela na datu šemu.

    Pozvati JEDNOM pri startu father procesa pre ijednog upita — SQL se
    kompajlira lazy pa svi kasniji upiti idu u novu šemu. Idempotentan;
    baca ValueError za neispravno ime ili nekonzistentno stanje metapodataka.
    """
    global _bound_schema, _father_tables
    if (
        not schema
        or not schema.isascii()
        or not all(c.isalnum() or c == "_" for c in schema)
        or schema[0].isdigit()
    ):
        raise ValueError(f"neispravno ime šeme: {schema!r}")
    if schema == _bound_schema:
        return schema
    if not _father_tables:
        _father_tables = [
            t for t in Base.metadata.tables.values() if t.schema == _bound_schema
        ]
        if not _father_tables:
            raise ValueError(
                f"nijedna father tabela nije na šemi {_bound_schema!r}"
            )
    inconsistent = sorted(t.name for t in _father_tables if t.schema != _bound_schema)
    if inconsistent:
        raise ValueError(f"nekonzistentno stanje tabela: {inconsistent}")
    for table in _father_tables:
        table.schema = schema
    _bound_schema = schema
    return schema
