from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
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


class CohortDefinition(Base, IdentifiedMixin, TimestampMixin):
    """Cohort definition with criteria-driven assignment."""
    __tablename__ = "f_cohort_definition"
    __table_args__ = {"schema": FATHER_SCHEMA}

    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    criteria: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    reeval_cron: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reeval_trigger: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    assignment_ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class UserCohort(Base, IdentifiedMixin):
    """Global user cohort registry."""
    __tablename__ = "f_user_cohort"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_cohort_user"),
        {"schema": FATHER_SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    cohort_metadata: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={}, name="metadata")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # No auto timestamps - IdentifiedMixin only gives id


class UserCohortHistory(Base, IdentifiedMixin):
    """Audit trail for user cohort changes."""
    __tablename__ = "f_user_cohort_history"
    __table_args__ = ({"schema": FATHER_SCHEMA},)

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    old_cohort: Mapped[str | None] = mapped_column(String(50), nullable=True)
    new_cohort: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str] = mapped_column(String(100), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(50), nullable=False, default="system")
    cohort_history_metadata: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={}, name="metadata")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CohortHealth(Base, IdentifiedMixin):
    """Cohort health metrics snapshot."""
    __tablename__ = "f_cohort_health"
    __table_args__ = (
        UniqueConstraint("cohort_name", "measured_at", name="uq_cohort_health_cohort_time"),
        {"schema": FATHER_SCHEMA},
    )

    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    total_users: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_users: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_users_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    churned_users_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assignment_stability_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    drift_rate_24h: Mapped[float | None] = mapped_column(Float, nullable=True)
    reeval_triggered_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    drift_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    size_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class CohortAssignmentTTL(Base):
    """Per-experiment cohort assignment TTL configuration."""
    __tablename__ = "f_cohort_assignment_ttl"
    __table_args__ = (
        sa.PrimaryKeyConstraint("experiment_id", "cohort_name"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(BigInteger, sa.ForeignKey("father.f_experiments.id"), nullable=False, primary_key=True)
    cohort_name: Mapped[str] = mapped_column(String(50), nullable=False, primary_key=True)
    ttl_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    reeval_on_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
