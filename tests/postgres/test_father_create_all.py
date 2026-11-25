"""Test that Base.metadata.create_all works for father schema on fresh PostgreSQL database.

This test verifies DGR-51 fix: f_experiments model has schema=FATHER_SCHEMA and
FK from f_cohort_assignment_ttl.experiment_id resolves to father.f_experiments.id.
"""

import os

import pytest
import pytest_asyncio
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.models.base import Base
from src.models.father import FATHER_SCHEMA
import src.models.father  # noqa: F401 - registers models


TEST_URL_ENV = "TEST_DATABASE_URL"
ADMIN_DB = "postgres"


def _require_url() -> str:
    url = os.environ.get(TEST_URL_ENV)
    if not url:
        pytest.skip(f"{TEST_URL_ENV} not set (real Postgres required for this test)")
    return url


def _swap_db(url: str, dbname: str) -> str:
    from urllib.parse import urlparse, urlunparse
    u = urlparse(url)
    return urlunparse(u._replace(path=f"/{dbname}"))


@pytest_asyncio.fixture(scope="function")
async def fresh_pg_db():
    """Create a fresh PostgreSQL database for each test."""
    url = _require_url()
    dbname = f"test_father_create_all_{os.getpid()}_{id(url)}"

    admin_engine = create_async_engine(_swap_db(url, ADMIN_DB), isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    finally:
        await admin_engine.dispose()

    test_url = _swap_db(url, dbname)
    engine = create_async_engine(test_url)

    try:
        yield engine
    finally:
        await engine.dispose()
        admin_engine = create_async_engine(_swap_db(url, ADMIN_DB), isolation_level="AUTOCOMMIT")
        try:
            async with admin_engine.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        finally:
            await admin_engine.dispose()


async def test_create_all_father_schema(fresh_pg_db):
    """Test that create_all works for all father schema tables on fresh DB."""
    # Get father tables from metadata
    father_tables = [t for t in Base.metadata.sorted_tables if t.schema == FATHER_SCHEMA]
    assert father_tables, "No father schema tables found in metadata"

    # Verify f_experiments is in the list
    f_experiments_table = None
    f_cohort_assignment_ttl_table = None
    for t in father_tables:
        if t.name == "f_experiments":
            f_experiments_table = t
        if t.name == "f_cohort_assignment_ttl":
            f_cohort_assignment_ttl_table = t

    assert f_experiments_table is not None, "f_experiments table not found in father_tables"
    assert f_cohort_assignment_ttl_table is not None, "f_cohort_assignment_ttl table not found in father_tables"

    # Verify f_experiments has correct schema
    assert f_experiments_table.schema == FATHER_SCHEMA, f"f_experiments schema is {f_experiments_table.schema}, expected {FATHER_SCHEMA}"

    # Verify FK from f_cohort_assignment_ttl.experiment_id points to father.f_experiments.id
    fk_found = False
    for col in f_cohort_assignment_ttl_table.columns:
        if col.name == "experiment_id":
            for fk in col.foreign_keys:
                assert fk.target_fullname == "father.f_experiments.id", \
                    f"FK target is {fk.target_fullname}, expected father.f_experiments.id"
                fk_found = True
    assert fk_found, "FK from f_cohort_assignment_ttl.experiment_id to father.f_experiments.id not found"

    # Run create_all on fresh database
    async with fresh_pg_db.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=father_tables, checkfirst=True)

    # Verify all tables were created
    async with fresh_pg_db.connect() as conn:
        # Get list of tables in father schema
        result = await conn.execute(text("""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = :schema
            ORDER BY table_name
        """), {"schema": FATHER_SCHEMA})
        created_tables = {row[0] for row in result.fetchall()}

    # Verify key tables exist
    expected_tables = {
        "f_experiments",
        "f_experiment_variants",
        "f_experiment_assignments",
        "f_experiment_events",
        "f_experiment_results",
        "f_bandit_state",
        "f_bandit_allocation_log",
        "f_cohort_definition",
        "f_cohort_health",
        "f_cohort_assignment_ttl",
        "f_user_cohort",
        "f_user_cohort_history",
        "bot_registry",
        "bot_questions",
        "bot_answers",
        "bot_deployments",
        "bot_events",
        "monthly_reports",
    }

    for table_name in expected_tables:
        assert table_name in created_tables, f"Table {table_name} not created in father schema"

    # Verify FK constraint exists in database
    async with fresh_pg_db.connect() as conn:
        result = await conn.execute(text("""
            SELECT
                tc.table_name,
                kcu.column_name,
                ccu.table_schema AS foreign_table_schema,
                ccu.table_name AS foreign_table_name,
                ccu.column_name AS foreign_column_name
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage AS ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
                AND tc.table_schema = :schema
                AND tc.table_name = 'f_cohort_assignment_ttl'
                AND kcu.column_name = 'experiment_id'
        """), {"schema": FATHER_SCHEMA})
        fk_rows = result.fetchall()

    assert len(fk_rows) == 1, f"Expected 1 FK on f_cohort_assignment_ttl.experiment_id, found {len(fk_rows)}"
    fk_row = fk_rows[0]
    assert fk_row[2] == FATHER_SCHEMA, f"FK references schema {fk_row[2]}, expected {FATHER_SCHEMA}"
    assert fk_row[3] == "f_experiments", f"FK references table {fk_row[3]}, expected f_experiments"
    assert fk_row[4] == "id", f"FK references column {fk_row[4]}, expected id"


async def test_f_experiments_schema_declaration():
    """Verify f_experiments model declares schema=FATHER_SCHEMA."""
    from src.models.father.experiment_models import Experiment

    # Check __table_args__ contains schema
    table_args = Experiment.__table_args__
    schema_found = False
    if isinstance(table_args, dict):
        schema_found = table_args.get("schema") == FATHER_SCHEMA
    elif isinstance(table_args, (tuple, list)):
        for arg in table_args:
            if isinstance(arg, dict) and arg.get("schema") == FATHER_SCHEMA:
                schema_found = True
                break

    assert schema_found, f"Experiment.__table_args__ does not contain schema={FATHER_SCHEMA}"


async def test_f_cohort_assignment_ttl_fk_target():
    """Verify f_cohort_assignment_ttl.experiment_id FK uses schema-qualified target."""
    from src.models.father.cohort_models import CohortAssignmentTTL

    table = CohortAssignmentTTL.__table__
    fk_found = False
    for col in table.columns:
        if col.name == "experiment_id":
            for fk in col.foreign_keys:
                assert fk.target_fullname == "father.f_experiments.id", \
                    f"FK target is {fk.target_fullname}, expected father.f_experiments.id"
                fk_found = True
    assert fk_found, "FK from f_cohort_assignment_ttl.experiment_id not found"