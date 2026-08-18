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

# Tabele koje trenutno kreira SAMO runtime create_all — migracija ih mora
# napraviti na fresh install (telo se generiše iz modela, ne ručno).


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
    """Kreira nedostajuće father+godfather tabele iz modela (checkfirst)."""
    from src.models.father import Base as FatherBase
    from src.models.godfather import Base as GodfatherBase

    father_tables = [t for t in FatherBase.metadata.sorted_tables
                     if t.schema == FATHER_SCHEMA]
    godfather_tables = [t for t in GodfatherBase.metadata.sorted_tables
                        if t.schema == GODFATHER_SCHEMA]

    if is_sqlite:
        # SQLite nema prave schem-e; preslikaj u obične tabele (kao test fixture).
        from sqlalchemy import MetaData

        target = MetaData()
        for t in father_tables + godfather_tables:
            # to_metadata automatski registruje tabelu u `target.tables`
            # pod kljucem (ime, schema). NE pozivaj _add_table rucno — to bi
            # bacilo duplikat. Preskoci ako isto ime vec postoji.
            tt = t.to_metadata(target, schema=None)
            continue
        target.create_all(bind=conn, checkfirst=True)
    else:
        FatherBase.metadata.create_all(bind=conn, tables=father_tables, checkfirst=True)
        GodfatherBase.metadata.create_all(bind=conn, tables=godfather_tables, checkfirst=True)


def _add_column(conn, schema: str | None, table: str, col: str, ctype: str) -> None:
    if col in _columns(conn, schema, table):
        return
    ctype = ctype if conn.dialect.name != "sqlite" or ctype != "TIMESTAMPTZ" else "DATETIME"
    stmt = f"ALTER TABLE {_qual(table, schema)} ADD COLUMN {col} {ctype}"
    op.execute(stmt)


def _add_unique_bot_events(conn, is_sqlite: bool) -> None:
    if is_sqlite:
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_bot_events_sqlite "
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

    # 1. Kreiraj nedostajuće father+godfather tabele (fresh install)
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
