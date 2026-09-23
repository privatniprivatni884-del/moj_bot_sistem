from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import BigInteger, Boolean, DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


class EvaluationHistory(Base, IdentifiedMixin, TimestampMixin):
    """Audit trail for golden-set evaluations (SI-6/7-v1.1)."""
    __tablename__ = "evaluation_history"
    __table_args__ = (
        Index("ix_evaluation_history_experiment_id", "experiment_id"),
        Index("ix_evaluation_history_variant_id", "variant_id"),
        Index("ix_evaluation_history_golden_set_name", "golden_set_name"),
        Index("ix_evaluation_history_evaluated_at", "evaluated_at"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    variant_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    golden_set_name: Mapped[str] = mapped_column(String(100), nullable=False)
    golden_set_version: Mapped[str] = mapped_column(String(20), nullable=False)
    result: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
    evaluated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
