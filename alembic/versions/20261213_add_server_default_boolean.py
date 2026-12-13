"""add server_default to Boolean columns (T11)

Revision ID: 20261213_server_default_boolean
Revises: add_godfather_bot_tables
Create Date: 2026-12-13

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '20261213_server_default_boolean'
down_revision: Union[str, Sequence[str], None] = 'add_godfather_bot_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _table_exists(conn, table: str, schema: str | None = None) -> bool:
    inspector = sa.inspect(conn)
    if _is_sqlite():
        return table in inspector.get_table_names()
    return table in inspector.get_table_names(schema=schema)


def _column_exists(conn, table: str, column: str, schema: str | None = None) -> bool:
    inspector = sa.inspect(conn)
    if _is_sqlite():
        cols = {c["name"] for c in inspector.get_columns(table)}
    else:
        cols = {c["name"] for c in inspector.get_columns(table, schema=schema)}
    return column in cols


def _get_column_default(conn, table: str, column: str, schema: str | None = None):
    inspector = sa.inspect(conn)
    if _is_sqlite():
        cols = inspector.get_columns(table)
    else:
        cols = inspector.get_columns(table, schema=schema)
    return next((c for c in cols if c["name"] == column), None)


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    is_sqlite = _is_sqlite()
    
    # Father schema tables
    father_tables = [
        ("f_ai_insights", "action_required", sa.false()),
        ("f_ai_insights", "human_override", sa.false()),
        ("f_ai_decisions", "success", sa.true()),
        ("f_question_log", "is_sent_to_godfather", sa.false()),
        ("f_experiments", "bandit_enabled", sa.false()),
        ("f_experiments", "cohort_enabled", sa.false()),
        ("f_experiments", "cohort_consistency", sa.true()),
        ("f_experiments", "cross_template_enabled", sa.false()),
        ("f_experiment_variants", "is_control", sa.false()),
        ("f_model_registry", "is_active", sa.true()),
        ("f_prompt_versions", "is_active", sa.true()),
        ("f_optimizer_config", "is_active", sa.true()),
        ("f_optimizer_change_proposals", "is_approved", sa.false()),
        ("f_optimizer_change_proposals", "is_applied", sa.false()),
        ("f_golden_set_metadata", "is_active", sa.true()),
        ("f_cross_bot_kb_entries", "cross_template_source", sa.false()),
        ("f_cross_bot_kb_entries", "propagation_active", sa.true()),
        ("f_proactive_kb_config", "enabled", sa.true()),
        ("f_proactive_kb_config", "auto_assign", sa.true()),
        ("bot_registry", "is_active", sa.true()),
        ("bot_registry", "cross_learning_enabled", sa.true()),
        ("bot_registry", "privacy_kb_propagation", sa.true()),
        ("bot_registry", "privacy_schedule_mining", sa.true()),
        ("bot_registry", "privacy_missing_service", sa.true()),
        ("bot_registry", "cross_template_enabled", sa.false()),
        ("bot_events", "processed", sa.false()),
    ]
    
    for table, column, default_val in father_tables:
        schema = None if is_sqlite else "father"
        if _table_exists(conn, table, schema=schema):
            if _column_exists(conn, table, column, schema=schema):
                col_info = _get_column_default(conn, table, column, schema=schema)
                if col_info and col_info.get("default") is None:
                    if not is_sqlite:
                        op.alter_column(
                            table, column,
                            server_default=sa.text(str(default_val).lower()),
                            schema=schema
                        )
                    # SQLite doesn't support ALTER COLUMN SET DEFAULT
                    # server_default is handled at Python level

    # Godfather schema tables
    godfather_tables = [
        ("father_registry", "is_active", sa.true()),
        ("feature_request_logs", "is_implemented", sa.false()),
    ]
    
    for table, column, default_val in godfather_tables:
        schema = None if is_sqlite else "godfather"
        if _table_exists(conn, table, schema=schema):
            if _column_exists(conn, table, column, schema=schema):
                col_info = _get_column_default(conn, table, column, schema=schema)
                if col_info and col_info.get("default") is None:
                    if not is_sqlite:
                        op.alter_column(
                            table, column,
                            server_default=sa.text(str(default_val).lower()),
                            schema=schema
                        )
                    # SQLite doesn't support ALTER COLUMN SET DEFAULT
                    # server_default is handled at Python level


def downgrade() -> None:
    # Not easily reversible, skip
    pass