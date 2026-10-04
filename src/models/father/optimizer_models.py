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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin
from src.models.father.utils import FATHER_SCHEMA

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")

# Lifecycle state CHECK constraint values
_LIFECYCLE_STATES = (
    "discovered", "shadow", "evaluated", "inactive",
    "canary", "active", "deprecated", "failed",
)
_LIFECYCLE_CHECK_EXPR = (
    "lifecycle_state IN (" +
    ", ".join(f"'{s}'" for s in _LIFECYCLE_STATES) + ")"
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
    golden_set_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("father.f_golden_set_metadata.id", ondelete="RESTRICT"), nullable=True
    )


class ModelRegistryRow(Base, IdentifiedMixin, TimestampMixin):
    """Model registry entry (SI-6 §3)."""
    __tablename__ = "f_model_registry"
    __table_args__ = (
        CheckConstraint(
            _LIFECYCLE_CHECK_EXPR,
            name="ck_f_model_registry_lifecycle_state",
        ),
        CheckConstraint(
            "canary_successful_calls IS NULL OR canary_successful_calls >= 0",
            name="ck_f_model_registry_canary_successful_calls",
        ),
        CheckConstraint(
            "canary_error_count IS NULL OR canary_error_count >= 0",
            name="ck_f_model_registry_canary_error_count",
        ),
        UniqueConstraint("route_key", name="uq_f_model_registry_route_key"),
        Index("ix_f_model_registry_provider", "provider"),
        Index("ix_f_model_registry_lifecycle", "lifecycle_state"),
        Index("ix_f_model_registry_active_lifecycle", "is_active", "lifecycle_state"),
        {"schema": FATHER_SCHEMA},
    )

    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    provider_model_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    route_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    catalog_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("father.f_model_catalog.id", ondelete="SET NULL"), nullable=True
    )
    lifecycle_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="inactive",
        doc=f"One of: {', '.join(_LIFECYCLE_STATES)}"
    )
    source: Mapped[str | None] = mapped_column(
        String(20), nullable=True, doc="Provenance: manual, catalog, imported"
    )
    manual_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        doc="True if manually overridden by operator"
    )
    manual_override_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="Reason for manual override"
    )
    manual_override_actor: Mapped[str | None] = mapped_column(
        String(100), nullable=True, doc="Who performed the override"
    )
    manual_override_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="When override was applied"
    )
    metadata_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, doc="Hash of metadata for change detection"
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="Last sync that saw this model"
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, doc="Optimistic lock version"
    )
    observed_latency_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True, doc="Observed latency in milliseconds"
    )
    observed_latency_source: Mapped[str | None] = mapped_column(
        String(50), nullable=True, doc="Source of latency observation"
    )
    cost_per_1k_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_per_1k_output: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capabilities: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    latency_tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Durable canary counters (§7.4): 5% traffic, >=100 successful calls, 24h expiry.
    canary_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="When canary traffic began"
    )
    canary_successful_calls: Mapped[int | None] = mapped_column(
        Integer, nullable=True, doc="Successful canary calls observed so far"
    )
    canary_error_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, doc="Failed canary calls observed so far"
    )
    canary_p99_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True, doc="Observed canary p99 latency in milliseconds"
    )
    canary_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="Canary expiry instant (24h window)"
    )
