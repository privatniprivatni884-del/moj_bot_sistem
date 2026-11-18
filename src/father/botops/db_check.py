# src/father/botops/db_check.py
from __future__ import annotations

from sqlalchemy import text

from src.database import get_sessionmaker


async def verify_botops_tables(db_cfg) -> list[str]:
    """Verify required tables exist. Returns list of errors."""
    errors = []
    sm = get_sessionmaker(db_cfg)

    required_tables = [
        ("godfather", "ai_cost_log"),
        ("godfather", "father_registry"),
    ]

    async with sm() as session:
        for schema, table in required_tables:
            result = await session.execute(text(f"""
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = '{schema}' AND table_name = '{table}'
            """))
            if not result.scalar():
                errors.append(f"Missing table: {schema}.{table}")

    return errors
