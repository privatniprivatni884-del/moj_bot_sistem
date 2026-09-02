"""SI-4-v2: add 12 cross-bot tables + CrossBotKBEntry/BotRegistry columns

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-09-01

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    """Return schema argument dict for non-SQLite dialects."""
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def upgrade() -> None:
    schema_arg = _schema_arg()

    # ============================================================
    # 1. f_cross_bot_quality_gate
    # ============================================================
    op.create_table(
        "f_cross_bot_quality_gate",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("kb_entry_id", sa.BigInteger(), nullable=False),
        sa.Column("gate_name", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, default="pending"),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kb_entry_id", "gate_name", name="uq_quality_gate_entry"),
        **schema_arg,
    )

    # ============================================================
    # 2. f_cross_bot_review_queue
    # ============================================================
    op.create_table(
        "f_cross_bot_review_queue",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("source_bot_id", sa.String(255), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("confidence_breakdown", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, default="pending"),
        sa.Column("reviewed_by", sa.String(50), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edited_answer", sa.Text(), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("target_bots", sa.JSON(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_cross_bot_review_queue_status", "status"),
        sa.Index("ix_cross_bot_review_queue_template", "template"),
        **schema_arg,
    )

    # ============================================================
    # 3. f_cross_template_bridge
    # ============================================================
    op.create_table(
        "f_cross_template_bridge",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("source_template", sa.String(255), nullable=False),
        sa.Column("target_template", sa.String(255), nullable=False),
        sa.Column("industry_category", sa.String(100), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=False),
        sa.Column("kb_entries_bridged", sa.Integer(), nullable=False, default=0),
        sa.Column("source_template_version", sa.String(50), nullable=True),
        sa.Column("target_template_version", sa.String(50), nullable=True),
        sa.Column("canary_percentage", sa.Float(), nullable=False, default=0.0),
        sa.Column("canary_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, default="paused"),
        sa.Column("last_bridge_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_template", "target_template", name="uq_cross_template_bridge"),
        sa.Index("ix_cross_template_bridge_source", "source_template"),
        sa.Index("ix_cross_template_bridge_target", "target_template"),
        sa.Index("ix_cross_template_bridge_category", "industry_category"),
        **schema_arg,
    )

    # ============================================================
    # 4. f_conflict_resolution_training
    # ============================================================
    op.create_table(
        "f_conflict_resolution_training",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("resolution", sa.String(50), nullable=False),
        sa.Column("resolved_answer", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(50), nullable=True),
        sa.Column("is_training_data", sa.Boolean(), nullable=False, default=True),
        sa.Column("model_version", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_conflict_training_template", "template"),
        sa.Index("ix_conflict_training_conflict", "question_hash"),
        **schema_arg,
    )

    # ============================================================
    # 5. f_cross_bot_analytics_daily
    # ============================================================
    op.create_table(
        "f_cross_bot_analytics_daily",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("total_kb_entries", sa.Integer(), nullable=False, default=0),
        sa.Column("propagated_entries", sa.Integer(), nullable=False, default=0),
        sa.Column("conflicts_detected", sa.Integer(), nullable=False, default=0),
        sa.Column("conflicts_resolved", sa.Integer(), nullable=False, default=0),
        sa.Column("avg_confidence", sa.Float(), nullable=True),
        sa.Column("cross_template_bridges", sa.Integer(), nullable=False, default=0),
        sa.Column("privacy_denied_propagations", sa.Integer(), nullable=False, default=0),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "date", name="uq_cross_bot_analytics_daily"),
        sa.Index("ix_cross_bot_analytics_date", "date"),
        **schema_arg,
    )

    # ============================================================
    # 6. f_privacy_control
    # ============================================================
    op.create_table(
        "f_privacy_control",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=True),  # NULL = template-level
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("data_type", sa.String(50), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, default=True),
        sa.Column("owner_consent", sa.Boolean(), nullable=False, default=False),
        sa.Column("consent_source", sa.String(50), nullable=True),
        sa.Column("consent_changed_by", sa.String(255), nullable=True),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("audit_ref", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "template", "data_type", name="uq_privacy_control"),
        sa.Index("ix_privacy_control_bot", "bot_id"),
        **schema_arg,
    )

    # ============================================================
    # 7. f_cross_bot_propagation_log
    # ============================================================
    op.create_table(
        "f_cross_bot_propagation_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("crossbot_kb_entry_id", sa.BigInteger(), nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("target_bot_ids", sa.JSON(), nullable=False),
        sa.Column("source_bot_id", sa.String(255), nullable=True),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, default="active"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.String(50), nullable=True),
        sa.Column("revoke_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_cross_bot_propagation_log_entry", "crossbot_kb_entry_id"),
        sa.Index("ix_cross_bot_propagation_log_status", "status"),
        **schema_arg,
    )

    # ============================================================
    # 8. f_cross_template_bridge_log
    # ============================================================
    op.create_table(
        "f_cross_template_bridge_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bridge_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("source_template", sa.String(255), nullable=False),
        sa.Column("target_template", sa.String(255), nullable=False),
        sa.Column("source_template_version", sa.String(50), nullable=True),
        sa.Column("target_template_version", sa.String(50), nullable=True),
        sa.Column("log_metadata", sa.JSON(), nullable=True),
        sa.Column("changed_by", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_bridge_log_bridge", "bridge_id"),
        sa.Index("ix_bridge_log_templates", "source_template", "target_template"),
        **schema_arg,
    )

    # ============================================================
    # 9. f_cross_bot_experiment
    # ============================================================
    op.create_table(
        "f_cross_bot_experiment",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, default="draft"),
        sa.Column("variant_config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("traffic_allocation", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "name", name="uq_cross_bot_experiment"),
        sa.Index("ix_cross_bot_experiment_template", "template"),
        **schema_arg,
    )

    # ============================================================
    # 10. f_cross_bot_rate_limit_state
    # ============================================================
    op.create_table(
        "f_cross_bot_rate_limit_state",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("operations_count", sa.Integer(), nullable=False, default=0),
        sa.Column("dead_letter_count", sa.Integer(), nullable=False, default=0),
        sa.Column("last_operation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "template", "window_start", name="uq_rate_limit_state"),
        sa.Index("ix_rate_limit_bot_template", "bot_id", "template"),
        **schema_arg,
    )

    # ============================================================
    # 11. f_conflict_model_registry
    # ============================================================
    op.create_table(
        "f_conflict_model_registry",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("model_version", sa.String(50), nullable=False),
        sa.Column("model_type", sa.String(30), nullable=False),
        sa.Column("model_artifact", sa.Text(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, default="trained"),
        sa.Column("trained_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "model_name", "model_version", name="uq_conflict_model_registry"),
        sa.Index("ix_conflict_model_template", "template"),
        **schema_arg,
    )

    # ============================================================
    # 12. f_cross_bot_audit_log
    # ============================================================
    op.create_table(
        "f_cross_bot_audit_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=True),
        sa.Column("actor_type", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_audit_log_template", "template"),
        sa.Index("ix_audit_log_actor", "actor_type", "actor_id"),
        sa.Index("ix_audit_log_entity", "entity_type", "entity_id"),
        sa.Index("ix_audit_log_created", "created_at"),
        **schema_arg,
    )

    # ============================================================
    # Add columns to f_cross_bot_kb_entries (12 columns)
    # ============================================================
    fs = None if _is_sqlite() else FATHER_SCHEMA
    with op.batch_alter_table("f_cross_bot_kb_entries", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("source_bot_appointments", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("unique_bots", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="active"))
        batch_op.add_column(sa.Column("quality_gate_status", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("confidence_breakdown", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("cross_template_source", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("ml_resolution_predicted", sa.String(50), nullable=True))
        batch_op.add_column(sa.Column("propagation_active", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("source_template_version", sa.String(50), nullable=True))
        batch_op.add_column(sa.Column("target_template_version", sa.String(50), nullable=True))
        batch_op.create_index("ix_cross_bot_kb_status", ["status"])
        batch_op.create_index("ix_cross_bot_kb_experiment", ["experiment_id"])

    # ============================================================
    # Add columns to bot_registry (5 columns)
    # ============================================================
    with op.batch_alter_table("bot_registry", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("privacy_kb_propagation", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("privacy_schedule_mining", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("privacy_missing_service", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("cross_template_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("experiment_bucket", sa.String(20), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else FATHER_SCHEMA

    # Drop columns from bot_registry
    with op.batch_alter_table("bot_registry", schema=fs) as batch_op:
        batch_op.drop_column("experiment_bucket")
        batch_op.drop_column("cross_template_enabled")
        batch_op.drop_column("privacy_missing_service")
        batch_op.drop_column("privacy_schedule_mining")
        batch_op.drop_column("privacy_kb_propagation")

    # Drop columns from f_cross_bot_kb_entries
    with op.batch_alter_table("f_cross_bot_kb_entries", schema=fs) as batch_op:
        batch_op.drop_index("ix_cross_bot_kb_experiment")
        batch_op.drop_index("ix_cross_bot_kb_status")
        batch_op.drop_column("target_template_version")
        batch_op.drop_column("source_template_version")
        batch_op.drop_column("experiment_id")
        batch_op.drop_column("propagation_active")
        batch_op.drop_column("ml_resolution_predicted")
        batch_op.drop_column("cross_template_source")
        batch_op.drop_column("confidence_breakdown")
        batch_op.drop_column("quality_gate_status")
        batch_op.drop_column("status")
        batch_op.drop_column("unique_bots")
        batch_op.drop_column("source_bot_appointments")
        batch_op.drop_column("confidence")

    # Drop tables in reverse order
    schema = FATHER_SCHEMA if not _is_sqlite() else None
    op.drop_table("f_cross_bot_audit_log", schema=schema)
    op.drop_table("f_conflict_model_registry", schema=schema)
    op.drop_table("f_cross_bot_rate_limit_state", schema=schema)
    op.drop_table("f_cross_bot_experiment", schema=schema)
    op.drop_table("f_cross_template_bridge_log", schema=schema)
    op.drop_table("f_cross_bot_propagation_log", schema=schema)
    op.drop_table("f_privacy_control", schema=schema)
    op.drop_table("f_cross_bot_analytics_daily", schema=schema)
    op.drop_table("f_conflict_resolution_training", schema=schema)
    op.drop_table("f_cross_template_bridge", schema=schema)
    op.drop_table("f_cross_bot_review_queue", schema=schema)
    op.drop_table("f_cross_bot_quality_gate", schema=schema)
