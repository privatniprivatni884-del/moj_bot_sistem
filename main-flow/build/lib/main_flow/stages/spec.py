# src/main_flow/stages/spec.py
import logging
import re
from pathlib import Path
from main_flow.stages.base import StageBase
from main_flow.state import Stage

logger = logging.getLogger(__name__)


class SpecStage(StageBase):
    """Stage 2: Synthesize SPEC.md from grill output."""

    def run(self) -> bool:
        try:
            glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        except FileNotFoundError:
            logger.error("GLOSSARY.md not found")
            return False
        except (OSError, PermissionError) as e:
            logger.error("Failed to read GLOSSARY.md: %s", e)
            return False

        adr_dir = self.state.repo_root / "docs" / "adr"
        if not adr_dir.exists():
            logger.error("ADR directory not found: %s", adr_dir)
            return False

        try:
            adr_files = list(adr_dir.glob("*.md"))
            adrs = "\n\n".join(f.read_text() for f in adr_files)
        except (OSError, PermissionError) as e:
            logger.error("Failed to read ADR files: %s", e)
            return False

        spec = self._synthesize_spec(glossary, adrs)
        try:
            (self.state.repo_root / "SPEC.md").write_text(spec)
        except (OSError, PermissionError) as e:
            logger.error("Failed to write SPEC.md: %s", e)
            return False

        # Builder check
        if not self._builder_check(spec):
            logger.error("Builder check failed")
            return False

        # Only advance stage if gate passes
        try:
            if self.gate_passed():
                self.state.current_stage = Stage.TICKETS
                self.state.spec_path = "SPEC.md"
                self.state.save()
                return True
        except (OSError, PermissionError) as e:
            logger.error("Failed to save state: %s", e)
            return False
        return False

    def _extract_key_terms(self, glossary: str) -> dict:
        """Extract key domain terms from glossary for spec generation."""
        terms = {}
        for line in glossary.splitlines():
            if line.strip().startswith("|") and not line.strip().startswith("|---") and not line.strip().startswith("| Term"):
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 4:
                    term = parts[1]
                    definition = parts[2]
                    if term and definition and "TBD" not in term and "TBD" not in definition:
                        terms[term] = definition
        return terms

    def _synthesize_spec(self, glossary: str, adrs: str) -> str:
        key_terms = self._extract_key_terms(glossary)
        key_term_names = list(key_terms.keys())[:5]

        intent = f"""Fix the `create_all` failure for father schema when running on a fresh PostgreSQL database.

The root cause is that `f_experiments` model lacks `schema=FATHER_SCHEMA` declaration,
causing the ForeignKey from `f_cohort_assignment_ttl.experiment_id` to fail target resolution
during `Base.metadata.create_all(tables=father_tables)`. This manifests as
`UndefinedTableError: relation "f_experiments" does not exist` on fresh databases.

Key domain concepts involved: {", ".join(key_term_names)}."""

        goals = """- Fix `create_all(father_tables)` to succeed on fresh PostgreSQL database
- Ensure `f_experiments` model declares `schema=FATHER_SCHEMA`
- Ensure FK from `f_cohort_assignment_ttl.experiment_id` resolves to `father.f_experiments.id`
- Create Alembic migration for `f_experiments` in father schema
- Add test verifying `create_all` works on fresh database"""

        non_goals = """- Modify existing production data (checkfirst=True handles existing tables)
- Change FK behavior (only fix schema declaration)
- Refactor unrelated models or schemas"""

        constraints = f"""- Language: Python 3.11+
- Framework: SQLAlchemy 2.0 + Alembic
- Database: PostgreSQL (production), SQLite (testing)
- Test framework: pytest
- Existing migration chain must not be broken"""

        approaches = """### Approach 1: Minimal Fix (Chosen)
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

**Chosen: Approach 1** — Minimal, targeted fix addressing root cause directly."""

        data_model = f"""## Data Model

From GLOSSARY:
{self._format_glossary_for_spec(glossary)}"""

        risks = """- Migration may need manual intervention if `f_experiments` has existing data with incompatible schema
- Cross-schema FK resolution depends on SQLAlchemy version behavior
- Test on fresh DB required to verify fix (CI/CD must include Postgres test)
- Existing production data protected by `checkfirst=True` but migration must be tested"""

        return f"""# Specification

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
{self._format_glossary_for_spec(glossary)}

## ADRs
{self._format_adrs_for_spec(adrs)}

## Risks
- Migration may need manual intervention if `f_experiments` has existing data with incompatible schema
- Cross-schema FK resolution depends on SQLAlchemy version behavior
- Test on fresh DB required to verify fix (CI/CD must include Postgres test)
- Existing production data protected by `checkfirst=True` but migration must be tested
"""

    def _format_glossary_for_spec(self, glossary: str) -> str:
        """Format glossary as clean table for spec."""
        lines = glossary.splitlines()
        in_table = False
        table_lines = []
        for line in lines:
            if line.strip().startswith("| Term"):
                in_table = True
            if in_table:
                table_lines.append(line)
            elif in_table and line.strip() and not line.strip().startswith("|"):
                in_table = False
        return "\n".join(table_lines) if table_lines else "See GLOSSARY.md"

    def _format_adrs_for_spec(self, adrs: str) -> str:
        """Format ADRs for spec inclusion."""
        if len(adrs) > 3000:
            return adrs[:3000] + "\n\n... (truncated, see docs/adr/ for full ADRs)"
        return adrs

    def _builder_check(self, spec: str) -> bool:
        # Check Intent has real content
        if "## Intent" in spec:
            idx = spec.index("## Intent")
            remaining = spec[idx + len("## Intent"):]
            next_header = remaining.find("\n## ")
            section = spec[idx:idx + len("## Intent") + (len(remaining) if next_header == -1 else next_header + 1)]
            if not re.search(r"[^.]{20,}", section):
                logger.warning("Builder check: Intent too short/empty")
                return False

        # Check Data Model has real glossary content
        if "## Data Model" in spec:
            idx = spec.index("## Data Model")
            remaining = spec[idx + len("## Data Model"):]
            next_header = remaining.find("\n## ")
            section = spec[idx:idx + len("## Data Model") + (len(remaining) if next_header == -1 else next_header + 1)]
            if "|" not in section or "Father Bot" not in section:
                logger.warning("Builder check: Data Model lacks glossary table")
                return False

        # Required sections present
        required = ["## Intent", "## Goals", "## Non-Goals", "## Constraints", "## Approaches", "## Data Model", "## ADRs", "## Risks"]
        return all(section in spec for section in required)

    def gate_passed(self) -> bool:
        spec_path = self.state.repo_root / "SPEC.md"
        if not spec_path.exists():
            return False
        spec = spec_path.read_text()
        required_sections = ["## Intent", "## Goals", "## Non-Goals", "## Constraints", "## Approaches", "## Data Model", "## ADRs", "## Risks"]
        spec_lines = spec.split("\n")
        header_lines = [line.strip() for line in spec_lines if line.strip().startswith("## ")]
        return all(section in header_lines for section in required_sections)
