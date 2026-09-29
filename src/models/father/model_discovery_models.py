"""Model discovery tables for SI-6/7-v1-4 (Phase 1 & 2)."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin
from src.models.father.utils import FATHER_SCHEMA

# Type alias for Mapped to work with sa namespace
MappedType = Mapped


class ModelCatalogRow(Base, IdentifiedMixin, TimestampMixin):
    """OpenRouter model catalog entry (discovered models)."""

    __tablename__ = "f_model_catalog"
    __table_args__ = (
        UniqueConstraint("provider", "provider_model_id", name="uq_f_model_catalog_provider_model"),
        Index("ix_f_model_catalog_provider", "provider"),
        Index("ix_f_model_catalog_eligibility", "is_eligible"),
        {"schema": FATHER_SCHEMA},
    )

    provider: Mapped[str] = mapped_column(
        String(50), nullable=False, doc="Provider name (groq, openrouter, etc.)"
    )
    provider_model_id: Mapped[str] = mapped_column(
        String(255), nullable=False, doc="Exact provider model identifier"
    )
    route_key: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, doc="Deterministic hash of provider:provider_model_id"
    )
    name: Mapped[str | None] = mapped_column(
        String(255), nullable=True, doc="Display name"
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="Model description"
    )
    capabilities: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, doc="Structured capabilities from API"
    )
    modalities: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, doc="Architecture modalities (input/output types)"
    )
    supported_parameters: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, doc="Supported parameters from API"
    )
    pricing_prompt: Mapped[sa.Numeric | None] = mapped_column(
        Numeric(20, 10), nullable=True, doc="Prompt price per 1K tokens (Decimal)"
    )
    pricing_completion: Mapped[sa.Numeric | None] = mapped_column(
        Numeric(20, 10), nullable=True, doc="Completion price per 1K tokens (Decimal)"
    )
    api_expiration_at: Mapped[sa.DateTime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="When this catalog entry expires"
    )
    first_seen_at: Mapped[sa.DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        doc="First time this model was discovered"
    )
    last_seen_at: Mapped[sa.DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(), doc="Last successful sync"
    )
    is_eligible: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, doc="Passes price/capability filters"
    )
    eligibility_reason: Mapped[str | None] = mapped_column(
        String(255), nullable=True, doc="Reason if not eligible"
    )


class ModelDiscoveryRunRow(Base, IdentifiedMixin, TimestampMixin):
    """One discovery/reconciliation run."""

    __tablename__ = "f_model_discovery_run"
    __table_args__ = (
        Index("ix_f_model_discovery_run_status", "status"),
        Index("ix_f_model_discovery_run_started", "started_at"),
        {"schema": FATHER_SCHEMA},
    )

    trigger_type: Mapped[str] = mapped_column(
        sa.Enum("scheduled", "manual", "dry_run", name="trigger_type_enum"),
        nullable=False, doc="What triggered this run"
    )
    started_at: Mapped[sa.DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[sa.DateTime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        sa.Enum("running", "success", "partial", "failed", "auth_unavailable", "dry_run", name="discovery_status_enum"),
        nullable=False, default="running"
    )
    fetched: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Total models fetched from API"
    )
    parsed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Successfully parsed models"
    )
    rejected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Rejected by eligibility filter"
    )
    added: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="New models added to catalog"
    )
    updated: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Existing models updated"
    )
    unchanged: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Models unchanged"
    )
    missing: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Previously seen models now missing"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="Error details if status=failed"
    )


class ModelLifecycleEventRow(Base, IdentifiedMixin, TimestampMixin):
    """Lifecycle state transition audit log."""

    __tablename__ = "f_model_lifecycle_event"
    __table_args__ = (
        Index("ix_f_model_lifecycle_event_catalog", "catalog_id"),
        Index("ix_f_model_lifecycle_event_registry", "registry_id"),
        Index("ix_f_model_lifecycle_event_created", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    catalog_id: Mapped[int | None] = mapped_column(
        ForeignKey("father.f_model_catalog.id", ondelete="SET NULL"),
        nullable=True, doc="Catalog entry that triggered this event"
    )
    registry_id: Mapped[int | None] = mapped_column(
        ForeignKey("father.f_model_registry.id", ondelete="SET NULL"),
        nullable=True, doc="Registry entry affected"
    )
    from_state: Mapped[str | None] = mapped_column(
        sa.Enum(
            "discovered", "shadow", "evaluated", "inactive",
            "canary", "active", "deprecated", "failed",
            name="lifecycle_state_enum",
        ),
        nullable=True, doc="Previous lifecycle state"
    )
    to_state: Mapped[str] = mapped_column(
        sa.Enum(
            "discovered", "shadow", "evaluated", "inactive",
            "canary", "active", "deprecated", "failed",
            name="lifecycle_state_enum",
        ),
        nullable=False, doc="New lifecycle state"
    )
    actor: Mapped[str | None] = mapped_column(
        String(100), nullable=True, doc="Who/what caused the transition (system, human, override)"
    )
    reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="Reason for transition"
    )
