"""SI-6/SI-7: add optimizer tables (prompt versions, config, change proposals, model registry)

Revision ID: 7779407142b1
Revises: f5c6d7e8f9a0
Create Date: 2026-09-03

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "7779407142b1"
down_revision: Union[str, Sequence[str], None] = "f5c6d7e8f9a0"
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
    # 1. f_prompt_versions - immutable prompt versions
    # ============================================================
    op.create_table(
        "f_prompt_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=True),
        sa.Column("change_proposal_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )

    # ============================================================
    # 2. f_optimizer_config - runtime-tunable config
    # ============================================================
    op.create_table(
        "f_optimizer_config",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("scope", sa.String(50), nullable=False, server_default="global"),
        sa.Column("scope_value", sa.String(100), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )

    # ============================================================
    # 3. f_optimizer_change_proposals - SI-7 change proposals
    # ============================================================
    op.create_table(
        "f_optimizer_change_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("risk_level", sa.String(20), nullable=False),
        sa.Column("change_type", sa.String(30), nullable=False),
        sa.Column("target", sa.String(150), nullable=False),
        sa.Column("current_value", sa.Text(), nullable=True),
        sa.Column("proposed_value", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("expected_impact", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=True),
        sa.Column("reviewed_by", sa.String(50), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )

    # ============================================================
    # 4. f_model_registry - model registry entries
    # ============================================================
    op.create_table(
        "f_model_registry",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("provider", sa.String(50), nullable=True),
        sa.Column("cost_per_1k_input", sa.Float(), nullable=True),
        sa.Column("cost_per_1k_output", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("capabilities", sa.JSON(), nullable=True),
        sa.Column("latency_tier", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )


def downgrade() -> None:
    schema_arg = _schema_arg()
    op.drop_table("f_model_registry", **schema_arg)
    op.drop_table("f_optimizer_change_proposals", **schema_arg)
    op.drop_table("f_optimizer_config", **schema_arg)
    op.drop_table("f_prompt_versions", **schema_arg)
