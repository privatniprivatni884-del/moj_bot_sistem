"""Add audit trail columns to experiments.

Revision ID: 010_add_experiment_audit_trail
Revises: 009_extend_cross_template_bridge
Create Date: 2026-09-06
"""
import sqlalchemy as sa

from alembic import op

revision = '010_add_experiment_audit_trail'
down_revision = '009_extend_cross_template_bridge'
branch_labels = None
depends_on = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade():
    fs = None if _is_sqlite() else "father"
    op.add_column('f_experiments', sa.Column('created_by', sa.String(50), nullable=True), schema=fs)
    op.add_column('f_experiments', sa.Column('started_by', sa.String(50), nullable=True), schema=fs)
    op.add_column('f_experiments', sa.Column('started_at', sa.DateTime(timezone=True), nullable=True), schema=fs)
    op.add_column('f_experiments', sa.Column('paused_by', sa.String(50), nullable=True), schema=fs)
    op.add_column('f_experiments', sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True), schema=fs)
    op.add_column('f_experiments', sa.Column('concluded_by', sa.String(50), nullable=True), schema=fs)
    # concluded_at already exists from earlier migration


def downgrade():
    fs = None if _is_sqlite() else "father"
    op.drop_column('f_experiments', 'concluded_by', schema=fs)
    op.drop_column('f_experiments', 'paused_at', schema=fs)
    op.drop_column('f_experiments', 'paused_by', schema=fs)
    op.drop_column('f_experiments', 'started_at', schema=fs)
    op.drop_column('f_experiments', 'started_by', schema=fs)
    op.drop_column('f_experiments', 'created_by', schema=fs)
