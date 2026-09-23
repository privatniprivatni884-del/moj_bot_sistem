from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    Index,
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
