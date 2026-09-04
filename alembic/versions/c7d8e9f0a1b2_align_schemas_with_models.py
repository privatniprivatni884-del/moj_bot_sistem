"""Align schemas with SQLAlchemy models (idempotent, dialect-safe)

Revision ID: c7d8e9f0a1b2
Revises: a4b5c6d7e8f0
Create Date: 2026-08-18 21:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c7d8e9f0a1b2"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"
GODFATHER_SCHEMA = "godfather"

UQ_EVENTS = "uq_bot_events_bot_id_event_key"

# Drift kolone koje runtime guarded ALTER već dodaje; migracija ih dodaje
# samo ako ne postoje (idempotentno) — pokriva fresh install i PRISTAJE na live.
_DRIFT_COLUMNS = {
    ("child_bot_questions", "client_telegram_id", "BIGINT"),
    ("child_bot_questions", "client_name", "VARCHAR(255)"),
    ("child_bot_questions", "normalized_text", "VARCHAR(500)"),
    ("child_bot_questions", "context_text", "TEXT"),
    ("child_bot_questions", "member_json", "TEXT"),
    ("child_bot_questions", "reply_mode", "VARCHAR(20)"),
    ("child_bot_questions", "reply_expires_at", "TIMESTAMPTZ"),
    ("child_bot_questions", "answered_to_client_at", "TIMESTAMPTZ"),
    ("child_bot_questions", "reminded_at", "TIMESTAMPTZ"),
    ("import_logs", "imported_promotions", "INTEGER"),
    ("import_logs", "imported_promotion_ids", "TEXT"),
    ("import_logs", "imported_service_ids", "TEXT"),
    ("bot_registry", "last_event_at", "TIMESTAMPTZ"),
    ("bot_registry", "last_analyzed_at", "TIMESTAMPTZ"),
    ("bot_events", "event_key", "VARCHAR(64)"),
    ("bot_events", "processed", "BOOLEAN"),
    ("monthly_reports", "questions_total", "INTEGER"),
    ("monthly_reports", "questions_answered", "INTEGER"),
    ("monthly_reports", "clients_with_bookings", "INTEGER"),
    ("monthly_reports", "clients_with_cancellations", "INTEGER"),
    ("monthly_reports", "cancellation_rate", "FLOAT"),
    ("monthly_reports", "visited_not_booked", "INTEGER"),
}

# Father tabele koje IMAJU sopstvene migracije posle ove.
# Ove tabele NE SMEJU da se kreiraju ovde, jer će ih njihove migracije
# kreirati sa pravim šemama i indeksima.
_FATHER_TABLES_WITH_OWN_MIGRATIONS = {
    "f_ai_insights",
    "f_ai_decisions",
    "f_bot_questions",
    "f_bot_answers",
    "f_bot_events",
    "f_bot_deployments",
    "f_feature_requests",
    "f_ai_cost_log",
    "f_ai_decision_log",
    "f_question_log",
    "f_outcome_measurements",
    "f_question_counter",
    "f_proactive_kb_queue",
    "f_cross_bot_patterns",
    "f_missing_service_candidates",
    "f_cross_bot_kb_entries",
    "f_cross_bot_conflicts",
    "f_cross_bot_quality_gate",
    "f_cross_bot_review_queue",
    "f_cross_template_bridge",
    "f_conflict_resolution_training",
    "f_cross_bot_analytics_daily",
    "f_privacy_control",
    "f_cross_bot_propagation_log",
    "f_cross_template_bridge_log",
    "f_cross_bot_experiment",
    "f_cross_bot_rate_limit_state",
    "f_conflict_model_registry",
    "f_cross_bot_audit_log",
    "f_prompt_versions",
    "f_optimizer_config",
    "f_optimizer_change_proposals",
    "f_model_registry",
    "f_cohort_definition",
    "f_experiments",
    "f_experiment_variants",
    "f_experiment_assignments",
    "f_experiment_events",
    "f_experiment_results",
    "f_bandit_state",
    "f_bandit_allocation_log",
    "bot_registry",
}

# Father tabele koje u modelu NEMU schema (bug u modelu) ali TREBAJU da budu u father šemi.
# Ovde ih isključujemo iz child_tables da ne bi se kreirale bez šeme.
_FATHER_TABLES_WITHOUT_SCHEMA_IN_MODEL = {
    "f_ai_insights",
    "f_cross_bot_conflicts",
    "f_experiment_events",
    "f_experiments",
    "f_model_registry",
    "f_optimizer_change_proposals",
    "f_optimizer_config",
    "f_outcome_measurements",
    "f_prompt_versions",
    "f_question_log",
    "f_ai_cost_log",
    "f_ai_decision_log",
    "analytics_aggregates",
    "bot_answers",
    "bot_deployments",
    "bot_questions",
    "bot_registry",
    "daily_reports",
    "extension_logs",
    "feature_requests_father",
    "monthly_reports",
}


def _qual(table: str, schema: str | None) -> str:
    return f"{schema}.{table}" if schema else table


def _columns(conn, schema: str | None, table: str) -> set[str]:
    insp = sa.inspect(conn)
    try:
        if schema:
            cols = insp.get_columns(table, schema=schema)
        else:
            cols = insp.get_columns(table)
    except Exception:
        return set()
    return {c["name"] for c in cols}


def _table_exists(conn, schema: str | None, table: str) -> bool:
    insp = sa.inspect(conn)
    try:
        names = insp.get_table_names(schema=schema) if schema else insp.get_table_names()
        return table in names
    except Exception:
        return False


def _create_missing_tables(conn, is_sqlite: bool) -> None:
    """Kreira nedostajuće child tabele iz modela (checkfirst).

    Father/Godfather tabele su isključene jer imaju sopstvene migracije.
    Takođe isključujemo father tabele koje u modelu nemaju schema (bug).
    """
    from src.models.child import Base as ChildBase
    from src.models.father import Base as FatherBase
    from src.models.godfather import Base as GodfatherBase

    # Samo child tabele (bez šeme) - one nemaju sopstvene migracije
    # Isključujemo father tabele koje u modelu nemaju schema (bug u modelu)
    child_tables = [
        t for t in ChildBase.metadata.sorted_tables
        if not t.schema and t.name not in _FATHER_TABLES_WITHOUT_SCHEMA_IN_MODEL
    ]

    # Father tabele BEZ sopstvenih migracija (ako postoje takve)
    father_tables = [
        t for t in FatherBase.metadata.sorted_tables
        if t.schema == FATHER_SCHEMA and t.name not in _FATHER_TABLES_WITH_OWN_MIGRATIONS
    ]
    godfather_tables = [
        t for t in GodfatherBase.metadata.sorted_tables
        if t.schema == GODFATHER_SCHEMA and t.name not in _FATHER_TABLES_WITH_OWN_MIGRATIONS
    ]

    if is_sqlite:
        from sqlalchemy import MetaData

        target = MetaData()
        for t in father_tables + godfather_tables + child_tables:
            t.to_metadata(target, schema=None)
        target.create_all(bind=conn, checkfirst=True)
    else:
        if father_tables:
            FatherBase.metadata.create_all(bind=conn, tables=father_tables, checkfirst=True)
        if godfather_tables:
            GodfatherBase.metadata.create_all(bind=conn, tables=godfather_tables, checkfirst=True)
        if child_tables:
            ChildBase.metadata.create_all(bind=conn, tables=child_tables, checkfirst=True)


def _add_column(conn, schema: str | None, table: str, col: str, ctype: str) -> None:
    if col in _columns(conn, schema, table):
        return
    ctype = ctype if conn.dialect.name != "sqlite" or ctype != "TIMESTAMPTZ" else "DATETIME"
    stmt = f"ALTER TABLE {_qual(table, schema)} ADD COLUMN {col} {ctype}"
    op.execute(stmt)


def _add_unique_bot_events(conn, is_sqlite: bool) -> None:
    if is_sqlite:
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_bot_events_sqlite "
            "ON bot_events (bot_id, event_key)"
        )
        return
    exists = conn.execute(
        sa.text(
            "SELECT 1 FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": FATHER_SCHEMA, "name": UQ_EVENTS},
    ).scalar_one_or_none()
    if exists is not None:
        return
    conn.execute(
        sa.text(
            f"DELETE FROM {FATHER_SCHEMA}.bot_events a"
            f" USING {FATHER_SCHEMA}.bot_events b"
            " WHERE a.event_key IS NOT NULL AND b.event_key IS NOT NULL"
            " AND a.bot_id = b.bot_id AND a.event_key = b.event_key AND a.id > b.id"
        )
    )
    conn.execute(
        sa.text(
            f"ALTER TABLE {FATHER_SCHEMA}.bot_events ADD CONSTRAINT {UQ_EVENTS}"
            " UNIQUE (bot_id, event_key)"
        )
    )


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"

    # 1. Kreiraj nedostajuće child tabele (fresh install)
    _create_missing_tables(conn, is_sqlite)

    # 2. Guarded ADD COLUMN za drift kolone (father shema; child tabela je u
    #    father shemi na PG, obična na sqlite)
    for table, col, ctype in sorted(_DRIFT_COLUMNS):  # deterministic order
        schema = None if is_sqlite else FATHER_SCHEMA
        if table == "import_logs" and not is_sqlite:
            # import_logs je per-bot tabela; u father shemi je NEMA na PG
            # (runtime create_all je kreira). Skupi je da ne dam pogrešan ALTER.
            continue
        if not _table_exists(conn, schema, table):
            continue
        _add_column(conn, schema, table, col, ctype)

    # 3. UNIQUE(bot_events.bot_id, event_key) — guarded
    if _table_exists(conn, None if is_sqlite else FATHER_SCHEMA, "bot_events"):
        _add_unique_bot_events(conn, is_sqlite)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE {FATHER_SCHEMA}.bot_events DROP CONSTRAINT IF EXISTS {UQ_EVENTS}")
