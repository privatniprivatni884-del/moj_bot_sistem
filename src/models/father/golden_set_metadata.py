"""Golden Set Metadata model (v1-17)."""
from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import Boolean, DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


class GoldenSetMetadata(Base, IdentifiedMixin, TimestampMixin):
    """Golden set metadata with versioning (v1-17)."""
    __tablename__ = "f_golden_set_metadata"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_golden_set_name_version"),
        Index("ix_f_golden_set_metadata_content_sha256", "content_sha256"),
        {"schema": "father"},
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[dict | None] = mapped_column(sa.JSON().with_variant(sa.JSON(), "sqlite"), nullable=True)
    author: Mapped[str] = mapped_column(String(50), nullable=False, default="system")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
        doc="SHA-256 over the canonical UTF-8 serialization of the case set (§7.2)",
    )
