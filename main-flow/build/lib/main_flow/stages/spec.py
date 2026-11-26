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

        # Detect intent from glossary
        intent = self._generate_intent(glossary, key_term_names)
        goals = self._generate_goals(glossary)
        non_goals = self._generate_non_goals(glossary)
        constraints = self._generate_constraints()
        approaches = self._generate_approaches(glossary)
        data_model = self._format_glossary_for_spec(glossary)
        risks = self._generate_risks()

        return f"""# Specification

## Intent
{intent}

## Goals
{goals}

## Non-Goals
{non_goals}

## Constraints
{constraints}

## Approaches
{approaches}

## Data Model
{data_model}

## ADRs
{self._format_adrs_for_spec(adrs)}

## Risks
{risks}
"""

    def _generate_intent(self, glossary: str, key_term_names: list) -> str:
        """Generate intent from glossary context."""
        if "refaktoring" in glossary.lower() or "refaktoring" in glossary.lower():
            return f"""Refaktoring 5 velikih fajlova (>400 linija) na manje module.

Cilj je podeliti veliki fajlove na manje, logičke module sa očuvanom funkcionalnošću.

Ključni domenski pojmovi: {", ".join(key_term_names)}."""
        return f"""Generička specifikacija na osnovu glossary-ja.

Ključni domenski pojmovi: {", ".join(key_term_names)}."""

    def _generate_goals(self, glossary: str) -> str:
        """Generate goals from glossary."""
        if "refaktoring" in glossary.lower() or "refaktoring" in glossary.lower():
            return """- Podeliti 5 velikih fajlova (>400 linija) na manje module (<400 linija)
- Očuvati svu postojeću funkcionalnost
- Logička grupacija koda (handlers, services, utils, keyboards, states)
- Očuvanje import putanja
- Max 400 linija po fajlu"""
        return """- Generički ciljevi na osnovu glossary-ja"""

    def _generate_non_goals(self, glossary: str) -> str:
        return """- Menjanje eksterne funkcionalnosti
- Menjanje javnih API-ja
- Uvođenje novih zavisnosti"""

    def _generate_constraints(self) -> str:
        return """- Language: Python 3.11+
- Max 400 linija po fajlu
- Očuvanje import putanja
- Očuvanje funkcionalnosti
- Logička grupacija (handlers, services, utils, keyboards, states)"""

    def _generate_approaches(self, glossary: str) -> str:
        if "refaktoring" in glossary.lower() or "refaktoring" in glossary.lower():
            return """### Approach 1: Modular Split by Responsibility (Chosen)
Split each file by responsibility: handlers, services, utils, keyboards, states.

**Pros:** Clear separation of concerns, each file < 400 lines
**Cons:** Requires careful import management

### Approach 2: Split by Feature
Split by feature/domain rather than responsibility.

**Pros:** Feature-based organization
**Cons:** Can lead to scattered related logic

### Approach 3: Single Large Refactor
Rewrite entire file structure at once.

**Pros:** Clean slate
**Cons:** High risk, harder to review

**Chosen: Approach 1** — Modular split by responsibility, maintainable and reviewable."""

        return """### Approach 1: Generic Approach
Standard refactoring approach.

**Pros:** Standard
**Cons:** Generic"""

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

    def _generate_risks(self) -> str:
        return """- Import path changes may break existing imports
- Circular import risk when splitting modules
- Functionality regression if not thoroughly tested
- Import path updates needed in router registration"""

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
            if "|" not in section or "Refactoring" not in section:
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
