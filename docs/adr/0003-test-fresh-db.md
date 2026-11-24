# ADR 003: Test create_all on fresh PostgreSQL database

## Context
Need to verify that `create_all(father_tables)` works on a completely fresh PostgreSQL database.

## Decision
Create test `tests/postgres/test_father_create_all.py` that:
1. Creates temporary PostgreSQL database
2. Runs `Base.metadata.create_all(tables=father_tables)`
3. Verifies all father tables created including `f_experiments`
4. Verifies FK constraints are properly created

## Consequences
- CI/CD can catch regressions
- Confirms fix works end-to-end
- Documents expected behavior

