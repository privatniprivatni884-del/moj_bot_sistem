from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
