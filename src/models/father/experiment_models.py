from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


class Experiment(Base, IdentifiedMixin, TimestampMixin):
    """A/B experiment definition."""
    __tablename__ = "f_experiments"
    __table_args__ = (
        Index("ix_f_experiments_name", "name", unique=True),
        Index("ix_f_experiments_status", "status"),
        Index("ix_f_experiments_template_status", "template", "status"),
        Index("ix_f_experiments_status_created", "status", "created_at"),
        Index("ix_f_experiments_running", "status", postgresql_where=sa.text("status = 'running'")),
        {"schema": FATHER_SCHEMA},
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    template: Mapped[str] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    variant_type: Mapped[str] = mapped_column(String(20), nullable=False)
    traffic_allocation: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    holdout_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    ramp_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    guardrail_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    sequential_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    power_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    winner_variant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bandit_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bandit_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bandit_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    bandit_reward_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Cohort extensions (SI-5 v2-3)
    cohort_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cohort_allocation: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    assignment_ttl_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cohort_consistency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Cross-template extensions (SI-5 v2-4)
    cross_template_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_templates: Mapped[list[str] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    bridge_strategy: Mapped[str | None] = mapped_column(String(20), nullable=True)
    propagation_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    burn_in_pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    exploitation_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.95)
    # Power analysis summary (SI-5 v2-2)
    summary: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
    # Audit trail columns (SI-5 v2-5)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    concluded_by: Mapped[str | None] = mapped_column(String(50), nullable=True)


class ExperimentVariant(Base, IdentifiedMixin, TimestampMixin):
    """Variant definition within an experiment."""
    __tablename__ = "f_experiment_variants"
    __table_args__ = (
        UniqueConstraint("experiment_id", "name", name="uq_exp_variant_name"),
        Index("ix_f_experiment_variants_exp_id", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB_VARIANT, nullable=False, default={})
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_control: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bandit_reward_type: Mapped[str | None] = mapped_column(String(50), nullable=True)


class ExperimentAssignment(Base, IdentifiedMixin, TimestampMixin):
    """Persistent assignment of entities to experiment variants."""
    __tablename__ = "f_experiment_assignments"
    __table_args__ = (
        UniqueConstraint("experiment_id", "assignment_type", "assignment_key", name="uq_exp_assignment"),
        Index("ix_f_experiment_assignments_exp_id", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    assignment_type: Mapped[str] = mapped_column(String(20), nullable=False)
    assignment_key: Mapped[str] = mapped_column(String(255), nullable=False)


class ExperimentEvent(Base, IdentifiedMixin, TimestampMixin):
    """Event log for experiment analysis/debugging."""
    __tablename__ = "f_experiment_events"
    __table_args__ = (
        Index("ix_f_experiment_events_exp_created", "experiment_id", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    assignment_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class ExperimentResult(Base, IdentifiedMixin, TimestampMixin):
    """Aggregated results per variant per window."""
    __tablename__ = "f_experiment_results"
    __table_args__ = (
        UniqueConstraint("experiment_id", "variant_id", "window_days", name="uq_exp_result"),
        Index("ix_f_experiment_results_exp_window", "experiment_id", "window_days"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question_reduction_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cost_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_per_interaction: Mapped[float | None] = mapped_column(Float, nullable=True)
    success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)


class BanditState(Base, IdentifiedMixin, TimestampMixin):
    """Posterior parameters per variant for Thompson Sampling bandit."""
    __tablename__ = "f_bandit_state"
    __table_args__ = (
        UniqueConstraint("experiment_id", "variant_id", name="uq_bandit_state_exp_var"),
        Index("ix_f_bandit_state_exp_id", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    alpha: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    beta: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rewards: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # Gaussian Thompson Sampling
    mu: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sigma2: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    n_obs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # UCB
    ucb_sum_rewards: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ucb_n_pulls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Contextual bandits (LinTS)
    contextual_A: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)  # noqa: N815
    contextual_b: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)  # noqa: N815


class BanditAllocationLog(Base, IdentifiedMixin, TimestampMixin):
    """Allocation history for bandit experiments."""
    __tablename__ = "f_bandit_allocation_log"
    __table_args__ = (
        Index("ix_bandit_alloc_log_exp", "experiment_id"),
        Index("ix_bandit_alloc_log_exp_created", "experiment_id", "created_at"),
        {"schema": FATHER_SCHEMA},
    )

    experiment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    variant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    allocation_probability: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(50), nullable=False)
    context: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)
