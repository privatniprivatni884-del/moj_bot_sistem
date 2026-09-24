from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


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
        Index("ix_proactive_kb_queue_quality_gate", "quality_gate_result"),
        Index("ix_proactive_kb_queue_review_assignee", "review_assignee_id"),
        Index("ix_proactive_kb_queue_review_sla", "review_sla_due"),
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
    golden_set_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("f_golden_set_metadata.id", ondelete="RESTRICT"), nullable=True
    )

    quality_gate_result: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quality_gate_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_dims: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    calibrated_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_assignee_id: Mapped[int | None] = mapped_column(ForeignKey("owners.id"), nullable=True)
    review_sla_due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    review_diff: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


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
    reviewer_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class KBReviewAudit(Base, IdentifiedMixin, TimestampMixin):
    """Audit trail for KB review actions."""
    __tablename__ = "kb_review_audit"
    __table_args__ = (
        Index("ix_kb_review_audit_queue_entry", "queue_entry_id"),
        Index("ix_kb_review_audit_reviewer", "reviewer_id"),
        Index("ix_kb_review_audit_created", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    queue_entry_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("owners.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    old_values: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    new_values: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class KBQualityGateLog(Base, IdentifiedMixin, TimestampMixin):
    """Log of quality gate evaluations."""
    __tablename__ = "kb_quality_gate_log"
    __table_args__ = (
        Index("ix_kb_quality_gate_log_queue_entry", "queue_entry_id"),
        Index("ix_kb_quality_gate_log_gate", "gate_name"),
        Index("ix_kb_quality_gate_log_evaluated", "evaluated_at"),
        {"schema": FATHER_SCHEMA},
    )

    queue_entry_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    gate_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gate_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    input_data: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class KBReviewConfig(Base, IdentifiedMixin, TimestampMixin):
    """Per-bot review configuration (distinct from ProactiveKBConfig)."""
    __tablename__ = "kb_review_config"
    __table_args__ = (
        Index("ix_kb_review_config_bot", "bot_id"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    reviewer_ids: Mapped[list[int]] = mapped_column(JSONB_VARIANT, nullable=False, default=[])
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    auto_assign: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quality_gates: Mapped[list[dict]] = mapped_column(JSONB_VARIANT, nullable=False, default=[])
    min_confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)
    require_review_above_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
