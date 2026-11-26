"""Test create_all for father schema on fresh PostgreSQL database."""

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from src.models.father.experiment_models import Base as FatherBase
from src.models.father.cohort_models import CohortAssignmentTTL
from src.models.father.utils import FATHER_SCHEMA
from src.models.father.experiment_models import Experiment


@pytest.mark.asyncio
async def test_f_experiments_schema_declaration():
    """Verify f_experiments model declares schema=FATHER_SCHEMA."""
    # __table_args__ is a tuple where the last element is the dict with schema
    table_args = Experiment.__table_args__
    # Find the dict element in the tuple
    schema_dict = None
    for arg in table_args:
        if isinstance(arg, dict):
            schema_dict = arg
            break
    
    assert schema_dict is not None, "No schema dict found in __table_args__"
    assert schema_dict.get('schema') == FATHER_SCHEMA
    assert Experiment.__tablename__ == 'f_experiments'


@pytest.mark.asyncio
async def test_f_cohort_assignment_ttl_fk_target():
    """Verify f_cohort_assignment_ttl.experiment_id FK targets father.f_experiments.id."""
    from src.models.father.cohort_models import CohortAssignmentTTL
    from sqlalchemy import inspect
    
    inspector = inspect(CohortAssignmentTTL.__table__)
    fks = inspector.foreign_keys
    
    fk = list(fks)[0]
    assert fk.target_fullname == f"{FATHER_SCHEMA}.f_experiments.id"


@pytest.mark.asyncio
async def test_create_all_father_schema():
    """Verify create_all works on fresh PostgreSQL database."""
    # This test requires TEST_DATABASE_URL environment variable
    import os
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
