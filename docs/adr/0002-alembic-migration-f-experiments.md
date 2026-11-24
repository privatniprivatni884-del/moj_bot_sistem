# ADR 002: Alembic migration for f_experiments in father schema

## Context
The `f_experiments` table exists in the database but is not managed by Alembic in the father schema.
Need to create a migration that adds it to father schema management.

## Decision
Create Alembic revision that:
1. Creates `f_experiments` table in `father` schema if not exists
2. Adds proper indexes and constraints
3. Sets `schema=FATHER_SCHEMA` on the table

## Consequences
- Father schema becomes self-contained for create_all
- Migration is idempotent (checkfirst=True)
- No data loss (table already exists in production)

