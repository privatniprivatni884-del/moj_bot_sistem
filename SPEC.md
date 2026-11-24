# Specification

## Intent
Fix the `create_all` failure for father schema when running on a fresh PostgreSQL database.

The root cause is that `f_experiments` model lacks `schema=FATHER_SCHEMA` declaration,
causing the ForeignKey from `f_cohort_assignment_ttl.experiment_id` to fail target resolution
during `Base.metadata.create_all(tables=father_tables)`. This manifests as
`UndefinedTableError: relation "f_experiments" does not exist` on fresh databases.

Key domain concepts involved: Father Bot, Child Bot, Father Schema, Child Schema, FATHER_SCHEMA.

## Goals
- Fix `create_all(father_tables)` to succeed on fresh PostgreSQL database
- Ensure `f_experiments` model declares `schema=FATHER_SCHEMA`
- Ensure FK from `f_cohort_assignment_ttl.experiment_id` resolves to `father.f_experiments.id`
- Create Alembic migration for `f_experiments` in father schema
- Add test verifying `create_all` works on fresh database

## Non-Goals
- Modify existing production data (checkfirst=True handles existing tables)
- Change FK behavior (only fix schema declaration)
- Refactor unrelated models or schemas

## Constraints
- Language: Python 3.11+
- Framework: SQLAlchemy 2.0 + Alembic
- Database: PostgreSQL (production), SQLite (testing)
- Test framework: pytest
- Existing migration chain must not be broken

## Approaches
### Approach 1: Minimal Fix (Chosen)
Add `schema=FATHER_SCHEMA` to `f_experiments` model `__table_args__`, ensure FK uses schema-qualified target `father.f_experiments.id`, create single Alembic migration.

**Pros:** Minimal change, targeted fix, low risk
**Cons:** Requires careful FK target qualification

### Approach 2: Refactor All Father Models
Audit all father schema models for schema declarations, fix all cross-schema FKs at once.

**Pros:** Comprehensive fix, prevents future similar issues
**Cons:** Larger scope, higher risk, more testing needed

### Approach 3: Workaround in create_all
Patch `create_all` to handle missing schema declarations dynamically.

**Pros:** Quick workaround
**Cons:** Technical debt, masks root cause, fragile

**Chosen: Approach 1** — Minimal, targeted fix addressing root cause directly.

## Data Model
| Term | Definition | Aliases |
|------|------------|---------|
| Father Bot | Orchestrator bot that manages child tenant bots | Father, Orchestrator |
| Child Bot | Tenant-specific bot instance running in isolated schema | Tenant Bot, Bot Instance |
| Father Schema | PostgreSQL schema `father` containing shared tables | Father DB |
| Child Schema | Tenant-specific PostgreSQL schema (e.g., `frizer_e276ed25`) | Tenant Schema |
| FATHER_SCHEMA | Constant defining father schema name (`"father"`) | |
| f_experiments | Father table for A/B experiment definitions | Experiments Table |
| f_cohort_assignment_ttl | Father table linking cohorts to experiments with TTL | Cohort TTL Table |
| create_all | SQLAlchemy method to create all tables in metadata | |
| FATHER_SCHEMA | SQLAlchemy schema constant for father tables | |
| UndefinedTableError | PostgreSQL error when relation doesn't exist | |
| checkfirst | SQLAlchemy flag to skip existing tables | |
| FK | Foreign Key constraint | Foreign Key |
| Alembic | Database migration tool | |
| Base.metadata.create_all | SQLAlchemy method to create all tables | |
| f_cohort_assignment_ttl.experiment_id | FK column referencing f_experiments.id | |
| f_experiments.id | Primary key of experiments table | |
| schema=FATHER_SCHEMA | SQLAlchemy table argument for schema | |
| Base.metadata.tables | Registry of all table metadata | |
| father_tables | List of Table objects belonging to father schema | |
| SQLAlchemy FK | ForeignKey(constraint) with schema support | |
| Cross-schema FK | ForeignKey referencing table in another schema | |
| Alembic revision | Migration script with upgrade/downgrade | |
| op.execute | Alembic operation to execute raw SQL | |
| op.create_table | Alembic operation to create table | |
| sa.ForeignKey | SQLAlchemy ForeignKey constructor | |
| sa.Column | SQLAlchemy Column constructor | |
| sa.Integer | SQLAlchemy Integer type | |
| sa.String | SQLAlchemy String type | |
| sa.ForeignKeyConstraint | SQLAlchemy explicit FK constraint | |
| sa.PrimaryKeyConstraint | SQLAlchemy explicit PK constraint | |
| DGR-51 | Design Gap Review item #51: create_all broken for father schema | |
| UndefinedTableError | PostgreSQL error: relation does not exist | |
| relation "f_experiments" does not exist | Exact error message from PostgreSQL | |
| father_tables | List of Table objects for father schema | |
| Base.metadata | SQLAlchemy MetaData registry | |
| SQLAlchemy Table | Table metadata object | |
| Table.schema | Schema name for table | |
| FK target resolution | Process of resolving FK target table | |
| Schema-qualified FK | FK with explicit schema in target | |
| MetaData.create_all | Method to create all tables | |
| Table.metadata | MetaData associated with table | |
| Table.columns | Collection of column objects | |
| Column.foreign_keys | Collection of FK constraints on column | |
| ForeignKeyConstraint.target_fullname | Full target name including schema | |
| op.f | Alembic naming convention function | |
| batch_operations | Alembic batch operations context | |
| context.execute | Alembic context execute method | |


## ADRs
# ADR 001: Fix FK declaration for f_cohort_assignment_ttl.experiment_id

## Context
Fix create_all za father šemu — FK na f_experiments koja ne postoji u father šemi

The model `f_cohort_assignment_ttl` has a ForeignKey on `experiment_id` referencing `f_experiments.id`.
However, `f_experiments` model is not declared with `schema=FATHER_SCHEMA`, causing the FK target
resolution to fail when `create_all(father_tables)` is called on a fresh database.

## Decision
1. Add `schema=FATHER_SCHEMA` to `f_experiments` model `__table_args__`
2. Ensure `f_cohort_assignment_ttl.experiment_id` FK uses schema-qualified target: `father.f_experiments.id`
3. Create Alembic migration to add `f_experiments` to father schema

## Consequences
- `create_all(father_tables)` will work on fresh database
- Cross-schema FK resolution will work correctly
- Existing production data unaffected (checkfirst=True)



# ADR: Initial Architecture Decision

## Context
Fix create_all za father šemu — FK na f_experiments koja ne postoji u father šemi

## Decision
TBD - to be resolved during grilling.

## Consequences
TBD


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



## Risks
- Migration may need manual intervention if `f_experiments` has existing data with incompatible schema
- Cross-schema FK resolution depends on SQLAlchemy version behavior
- Test on fresh DB required to verify fix (CI/CD must include Postgres test)
- Existing production data protected by `checkfirst=True` but migration must be tested
