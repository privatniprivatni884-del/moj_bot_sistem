from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
