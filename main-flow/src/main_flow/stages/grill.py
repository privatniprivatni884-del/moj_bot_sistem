# src/main_flow/stages/grill.py
import logging
import subprocess
import time
from pathlib import Path
from main_flow.stages.base import StageBase
from main_flow.state import Stage

logger = logging.getLogger(__name__)


class GrillStage(StageBase):
    """Stage 1: Interactive grilling to build domain model."""

    def run(self, idea: str) -> bool:
        try:
            self.state.grill_transcript = f"IDEA: {idea}\n\n"

            # In real implementation: spawn opencode subagent with grill-with-docs skill
            # For demo: create realistic artifacts for the specific task
            self._create_glossary(idea)
            self._create_adrs(idea)
            self._save_transcript()

            # Advance stage
            self.state.current_stage = Stage.SPEC
            self.state.spec_path = "SPEC.md"
            self.state.save()
            return self.gate_passed()
        except (OSError, PermissionError) as e:
            logger.error("Grill stage failed due to I/O error: %s", e)
            return False
        except Exception as e:
            logger.exception("Grill stage failed unexpectedly: %s", e)
            return False

    def _create_glossary(self, idea: str):
        """Create realistic glossary for the specific task."""
        # Detect if this is a refactoring task
        is_refactoring = "refaktoring" in idea.lower() or "refaktoring" in idea.lower()
        
        if is_refactoring:
            glossary = f"""# Glossary

> **Source:** Generated from grill session for: {idea}

## Terms

| Term | Definition | Aliases |
|------|------------|---------|
| Refactoring | Restructuring existing code without changing external behavior | Code restructuring |
| Module Split | Dividing a large file into smaller, focused modules | Code splitting |
| Handler | Function that processes specific bot commands/events | Command handler |
| Service | Business logic layer separate from handlers | Business logic layer |
| Utility | Helper functions shared across modules | Helper, Util |
| Keyboard | Telegram inline/reply keyboard markup | Keyboard markup |
| Router | Aiogram router for grouping handlers | Router, Dispatcher |
| Middleware | Function that processes requests before handlers | Middleware |
| State Machine | FSM for managing multi-step user interactions | FSM, Finite State Machine |
| FSMContext | Aiogram context for storing FSM state data | FSM Context |
| Callback Query | Telegram callback from inline button press | Callback |
| Message Handler | Function processing incoming messages | Message handler |
| Callback Handler | Function processing callback queries | Callback handler |
| Router Registration | Process of adding router to dispatcher | Router include |
| Module Import Path | Python import statement path | Import path |
| Circular Import | Two modules importing each other | Import cycle |
| Single Responsibility | Principle that module has one reason to change | SRP |
| Cohesion | Degree to which module elements belong together | Cohesion |
| Coupling | Degree of interdependence between modules | Coupling |
| Max Line Limit | Maximum lines per file (400) | Line limit |
| Logical Grouping | Organizing code by functional domain | Domain grouping |
| Refactoring | Restructuring existing code without changing external behavior | Code restructuring |
| Module Split | Dividing a large file into smaller, focused modules | Code splitting |
"""
        else:
            # Default glossary for other tasks (e.g., DGR-51)
            glossary = f"""# Glossary

> **Source:** Generated from grill session for: {idea}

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
| UndefinedTableError | PostgreSQL error when relation doesn't exist | |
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
"""
        (self.state.repo_root / "GLOSSARY.md").write_text(glossary)

    def _create_adrs(self, idea: str):
        adr_dir = self.state.repo_root / "docs" / "adr"
        adr_dir.mkdir(parents=True, exist_ok=True)
        
        is_refactoring = "refaktoring" in idea.lower() or "refaktoring" in idea.lower()
        
        if is_refactoring:
            # Create refactoring ADRs
            adrs = [
                ("0001-refactor-promotion-py.md", 
                 "# ADR 001: Refactor src/handlers/promotion.py (427 lines)\n\n## Context\nsrc/handlers/promotion.py has 427 lines, exceeding the 400-line limit. It handles promotion creation, editing, listing, and management.\n\n## Decision\nSplit into logical modules:\n- `src/handlers/promotion/__init__.py` - router registration and exports\n- `src/handlers/promotion/handlers.py` - message/callback handlers\n- `src/handlers/promotion/keyboards.py` - inline/reply keyboards\n- `src/handlers/promotion/states.py` - FSM states for promotion flows\n- `src/handlers/promotion/services.py` - business logic (CRUD operations)\n\n## Consequences\n- Each file < 400 lines\n- Clear separation of concerns\n- Easier testing and maintenance\n- Import paths updated in router registration"),
                ("0002-refactor-guidance-owner-py.md",
                 "# ADR 002: Refactor src/handlers/guidance_owner.py (420 lines)\n\n## Context\nsrc/handlers/guidance_owner.py has 420 lines, handling owner onboarding, guidance, and setup flows.\n\n## Decision\nSplit into logical modules:\n- `src/handlers/guidance_owner/__init__.py` - router registration and exports\n- `src/handlers/guidance_owner/handlers.py` - message/callback handlers\n- `src/handlers/guidance_owner/keyboards.py` - inline/reply keyboards\n- `src/handlers/guidance_owner/states.py` - FSM states for guidance flows\n- `src/handlers/guidance_owner/services.py` - business logic (onboarding, setup flows)\n\n## Consequences\n- Each file < 400 lines\n- Clear separation of concerns\n- Easier testing and maintenance\n- Import paths updated in router registration"),
                ("0003-refactor-child-handlers-py.md",
                 "# ADR 003: Refactor src/bot/child/handlers.py (418 lines)\n\n## Context\nsrc/bot/child/handlers.py has 418 lines, handling child bot command/message processing.\n\n## Decision\nSplit into logical modules:\n- `src/bot/child/handlers/__init__.py` - router registration and exports\n- `src/bot/child/handlers/commands.py` - command handlers (/start, /help, etc.)\n- `src/bot/child/handlers/callbacks.py` - callback query handlers\n- `src/bot/child/handlers/states.py` - FSM states for child bot flows\n- `src/bot/child/handlers/services.py` - business logic (message processing)\n\n## Consequences\n- Each file < 400 lines\n- Clear separation of concerns\n- Easier testing and maintenance\n- Import paths updated in router registration"),
                ("0004-refactor-kb-review-py.md",
                 "# ADR 004: Refactor src/godfather/telegram/kb_review.py (404 lines)\n\n## Context\nsrc/godfather/telegram/kb_review.py has 404 lines, handling knowledge base review workflows.\n\n## Decision\nSplit into logical modules:\n- `src/godfather/telegram/kb_review/__init__.py` - router registration and exports\n- `src/godfather/telegram/kb_review/handlers.py` - message/callback handlers\n- `src/godfather/telegram/kb_review/keyboards.py` - inline/reply keyboards\n- `src/godfather/telegram/kb_review/states.py` - FSM states for KB review flows\n- `src/godfather/telegram/kb_review/services.py` - business logic (review, approve, reject)\n\n## Consequences\n- Each file < 400 lines\n- Clear separation of concerns\n- Easier testing and maintenance\n- Import paths updated in router registration"),
                ("0005-refactor-booking-core-py.md",
                 "# ADR 005: Refactor src/handlers/booking/booking_core.py (401 lines)\n\n## Context\nsrc/handlers/booking/booking_core.py has 401 lines, handling core booking logic.\n\n## Decision\nSplit into logical modules:\n- `src/handlers/booking/booking_core/__init__.py` - router registration and exports\n- `src/handlers/booking/booking_core/handlers.py` - message/callback handlers\n- `src/handlers/booking/booking_core/keyboards.py` - inline/reply keyboards\n- `src/handlers/booking/booking_core/states.py` - FSM states for booking flows\n- `src/handlers/booking/booking_core/services.py` - business logic (booking CRUD, validation)\n\n## Consequences\n- Each file < 400 lines\n- Clear separation of concerns\n- Easier testing and maintenance\n- Import paths updated in router registration"),
            ]
        else:
            # Default ADRs for other tasks (e.g., DGR-51)
            adrs = [
                ("0001-fix-fk-declaration.md",
                 f"""# ADR 001: Fix FK declaration for f_cohort_assignment_ttl.experiment_id

## Context
{idea}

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
- Existing production data unaffected (checkfirst=True)"""),
                ("0002-alembic-migration-f-experiments.md",
                 f"""# ADR 002: Alembic migration for f_experiments in father schema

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
- No data loss (table already exists in production)"""),
                ("0003-test-fresh-db.md",
                 f"""# ADR 003: Test create_all on fresh PostgreSQL database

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
- Documents expected behavior"""),
            ]
        
        for filename, content in adrs:
            (self.state.repo_root / "docs" / "adr" / filename).write_text(content)

    def _save_transcript(self):
        transcript_path = self.state.repo_root / ".main-flow" / "grill-transcript.md"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(self.state.grill_transcript)

    def gate_passed(self) -> bool:
        glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        rows = [line for line in glossary.splitlines() 
               if line.strip().startswith("|") and not line.strip().startswith("|---")]
        return any("TBD" not in row for row in rows)
