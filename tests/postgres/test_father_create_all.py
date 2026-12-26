"""Test create_all for father schema on fresh PostgreSQL database."""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.models.father import FATHER_SCHEMA
from src.models.father.experiment_models import Base as FatherBase
from src.models.father.experiment_models import Experiment


@pytest.mark.asyncio
async def test_f_experiments_schema_declaration():
    """Verify f_experiments model declares schema=FATHER_SCHEMA."""

    # __table_args__ je TUPLE (Index(...), ..., {"schema": ...}) — dict-only
    # .get() puca (debt-sweep Task 6): tuple-aware ekstrakcija.
    ta = Experiment.__table_args__
    schema = (
        ta.get("schema")
        if isinstance(ta, dict)
        else next((d.get("schema") for d in ta if isinstance(d, dict)), None)
    )
    assert schema == FATHER_SCHEMA
    assert Experiment.__tablename__ == "f_experiments"


@pytest.mark.asyncio
async def test_create_all_father_schema():
    """Verify create_all works on fresh PostgreSQL database."""
    # This test requires TEST_DATABASE_URL environment variable
    db_url = os.getenv("TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL not set - skipping integration test")

    engine = create_async_engine(db_url)
    godfather_created = False
    golden_stub_created = False
    try:
        async with engine.begin() as conn:
            # Cross-schema stubovi PRE create_all (established pattern, v.
            # test_setup_db_column_drift.py): FatherBase.metadata nosi
            # "godfather" šemu (human_queue_models) i FK na
            # father.f_golden_set_metadata (tabla NIJE u ovom metadata-u →
            # create_all je ne može sam; stub po drift pattern-u).
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM pg_namespace WHERE nspname = 'godfather'")
                )
            ).first()
            if exists is None:
                await conn.execute(text("CREATE SCHEMA godfather"))
                godfather_created = True
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS father"))
            stub = (
                await conn.execute(
                    text(
                        "SELECT 1 FROM information_schema.tables"
                        " WHERE table_schema = 'father'"
                        " AND table_name = 'f_golden_set_metadata'"
                    )
                )
            ).first()
            if stub is None:
                await conn.execute(
                    text(
                        "CREATE TABLE IF NOT EXISTS father.f_golden_set_metadata"
                        " (id SERIAL PRIMARY KEY)"
                    )
                )
                golden_stub_created = True
            # This should not raise UndefinedTableError
            await conn.run_sync(FatherBase.metadata.create_all)
    finally:
        # Cleanup stubova (drift pattern). "father" šemu NE brišemo — mogu na
        # njoj zavisiti drugi testovi; godfather šemu brišemo SAMO ako smo je
        # mi napravili (noseći i create_all-ove godfather tabele).
        async with engine.begin() as conn:
            if golden_stub_created:
                # CASCADE: create_all-ove tabele su već vezale FK na stub —
                # bez CASCADE drop puca (DependentObjectsStillExist).
                await conn.execute(
                    text("DROP TABLE IF EXISTS father.f_golden_set_metadata CASCADE")
                )
            if godfather_created:
                await conn.execute(text("DROP SCHEMA IF EXISTS godfather CASCADE"))
        await engine.dispose()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
