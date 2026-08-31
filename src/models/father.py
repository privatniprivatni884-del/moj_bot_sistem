from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    JSON,
    BigInteger,
    Boolean,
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
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(20), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answered: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_text: Mapped[str] = mapped_column(Text, default="")


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_answers"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)


class BotRegistry(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_registry"
    __table_args__ = {"schema": FATHER_SCHEMA}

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


class DailyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "daily_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    unique_clients: Mapped[int] = mapped_column(Integer, default=0)


class ExtensionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "extension_logs"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")


class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="deployed")
    log: Mapped[str] = mapped_column(Text, default="")


class FeatureRequest(Base, IdentifiedMixin):
    __tablename__ = "feature_requests_father"
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
    __table_args__ = {"schema": FATHER_SCHEMA}

    decision_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    metric_type: Mapped[str] = mapped_column(String(50), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    measurement_window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_before: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_after: Mapped[int] = mapped_column(Integer, nullable=False)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    details: Mapped[str] = mapped_column(Text, server_default="{}")



class Experiment(Base, IdentifiedMixin, TimestampMixin):
    """A/B experiment definition."""
    __tablename__ = "f_experiments"
    __table_args__ = {"schema": FATHER_SCHEMA}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    variant_type: Mapped[str] = mapped_column(String(20), nullable=False)
    traffic_allocation: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    holdout_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    ramp_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    guardrail_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    sequential_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    winner_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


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
    __table_args__ = {"schema": FATHER_SCHEMA}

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
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    template: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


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
        {"schema": FATHER_SCHEMA},
    )

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    conflict_resolution: Mapped[str | None] = mapped_column(String(50), nullable=True)
    propagated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrossBotConflict(Base, IdentifiedMixin, TimestampMixin):
    """Conflicting answers across bots pending/auto/manual resolution."""
    __tablename__ = "f_cross_bot_conflicts"
    __table_args__ = {"schema": FATHER_SCHEMA}

    template: Mapped[str] = mapped_column(String(255), nullable=False)
    question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    conflicting_answers: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    resolution: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    resolved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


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
