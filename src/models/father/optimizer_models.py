from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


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
        Integer, ForeignKey("f_golden_set_metadata.id", ondelete="RESTRICT"), nullable=True
    )


class ModelRegistryRow(Base, IdentifiedMixin, TimestampMixin):
    """Model registry entry (SI-6 §3)."""
    __tablename__ = "f_model_registry"
    __table_args__ = {}

    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cost_per_1k_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_per_1k_output: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capabilities: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    latency_tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
