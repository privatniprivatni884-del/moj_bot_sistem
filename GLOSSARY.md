# Glossary

> **Source:** Generated from grill session for: Fix create_all za father šemu — FK na f_experiments koja ne postoji u father šemi

## Terms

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

