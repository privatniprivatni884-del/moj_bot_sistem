from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"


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
