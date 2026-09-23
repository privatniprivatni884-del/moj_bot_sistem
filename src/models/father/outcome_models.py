from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


class OutcomeMeasurement(Base, IdentifiedMixin):
    __tablename__ = "f_outcome_measurements"
    __table_args__ = {}

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    question_reduction_rate: Mapped[float] = mapped_column(Float, nullable=False)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cost_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_per_interaction: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Legacy fields for backward compatibility
    decision_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    metric_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    metric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    measurement_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
