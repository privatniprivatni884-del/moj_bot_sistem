"""Test create_all for father schema on fresh PostgreSQL database."""

import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from src.models.father import FATHER_SCHEMA
from src.models.father.experiment_models import Base as FatherBase
from src.models.father.experiment_models import Experiment


@pytest.mark.asyncio
async def test_f_experiments_schema_declaration():
    """Verify f_experiments model declares schema=FATHER_SCHEMA."""

    assert Experiment.__table_args__.get("schema") == FATHER_SCHEMA
    assert Experiment.__tablename__ == "f_experiments"


@pytest.mark.asyncio
async def test_create_all_father_schema():
    """Verify create_all works on fresh PostgreSQL database."""
    # This test requires TEST_DATABASE_URL environment variable
    db_url = os.getenv("TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL not set - skipping integration test")

    engine = create_async_engine(db_url)

    async with engine.begin() as conn:
        # This should not raise UndefinedTableError
        await conn.run_sync(FatherBase.metadata.create_all)

    await engine.dispose()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
