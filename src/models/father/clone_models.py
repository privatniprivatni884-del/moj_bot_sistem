from datetime import datetime
from enum import Enum

import sqlalchemy as sa
from sqlalchemy import (
    CheckConstraint,
    DateTime,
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


class CloneStatus(str, Enum):
    """Clone operation status states."""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    COMPENSATING = "compensating"
    DEAD_LETTER = "dead_letter"


class CloneOperation(Base, IdentifiedMixin, TimestampMixin):
    """Track clone bot operations for idempotency, progress, and compensation."""
    __tablename__ = "clone_operations"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_clone_operations_idempotency_key"),
        CheckConstraint(
            "status IN ('pending', 'queued', 'running', 'verifying', 'completed', 'failed', 'compensating', 'dead_letter')",
            name="ck_clone_operations_status"
        ),
        Index("ix_clone_operations_status_created", "status", "created_at"),
        Index("ix_clone_operations_source_target", "source_bot_id", "target_bot_id"),
        {"schema": FATHER_SCHEMA},
    )

    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    source_bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target_bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False)
    template: Mapped[str] = mapped_column(String(255), nullable=True)
    hosting: Mapped[str] = mapped_column(String(50), default="client")
    include_profile: Mapped[bool] = mapped_column(default=True)
    include_operational: Mapped[bool] = mapped_column(default=True)
    archive_source: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(20), default=CloneStatus.PENDING, nullable=False)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bot_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    telegram_map: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    id_map: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    compensation_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    compensation_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "idempotency_key": self.idempotency_key,
            "source_bot_id": self.source_bot_id,
            "target_bot_id": self.target_bot_id,
            "owner_id": self.owner_id,
            "template": self.template,
            "hosting": self.hosting,
            "include_profile": self.include_profile,
            "include_operational": self.include_operational,
            "archive_source": self.archive_source,
            "status": self.status,
            "progress_percent": self.progress_percent,
            "current_step": self.current_step,
            "error_message": self.error_message,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "retry_count": self.retry_count,
            "compensation_status": self.compensation_status,
            "compensation_error": self.compensation_error,
        }