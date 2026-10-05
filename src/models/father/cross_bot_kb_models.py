from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Boolean,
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
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_breakdown: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    golden_set: Mapped[str | None] = mapped_column(String(100), nullable=True)
    golden_set_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("father.f_golden_set_metadata.id", ondelete="RESTRICT"), nullable=True
    )
    edited_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_bots: Mapped[list[str] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
