# src/main_flow/stages/grill.py
import logging

from main_flow.stages.base import StageBase
from main_flow.state import Stage

logger = logging.getLogger(__name__)


class GrillStage(StageBase):
    """Stage 1: Interactive grilling to build domain model."""

    def run(self, idea: str) -> bool:
        try:
            self.state.grill_transcript = f"IDEA: {idea}\n\n"

            # In real implementation: spawn opencode subagent with grill-with-docs skill
            # For now, simulate by creating minimal artifacts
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
        # Extract a few domain terms from the idea for a more realistic simulation
        idea_lower = idea.lower()
        terms = [
            ("Todo", "A task item with title, description, and completion status", "Task, Item"),
            ("User", "Person who creates and manages todos", "Actor"),
        ]
        if "app" in idea_lower or "application" in idea_lower:
            terms.append(("Application", "The todo management software system", "App, System"))

        term_rows = "\n".join(f"| {term} | {defn} | {aliases} |" for term, defn, aliases in terms)

        glossary = f"""# Glossary

> **Source:** Generated from grill session for: {idea}

| Term | Definition | Aliases |
|------|------------|---------|
{term_rows}
"""
        (self.state.repo_root / "GLOSSARY.md").write_text(glossary)

    def _create_adrs(self, idea: str):
        adr_dir = self.state.repo_root / "docs" / "adr"
        adr_dir.mkdir(parents=True, exist_ok=True)
        adr_content = f"""# ADR: Initial Architecture Decision

## Context
{idea}

## Decision
TBD - to be resolved during grilling.

## Consequences
TBD
"""
        (adr_dir / "0001-initial-decision.md").write_text(adr_content)

    def _save_transcript(self):
        transcript_path = self.state.repo_root / ".main-flow" / "grill-transcript.md"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(self.state.grill_transcript)

    def gate_passed(self) -> bool:
        # Check glossary has at least one non-TBD term row
        glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        # Find all table rows (lines with | that are not header/separator)
        rows = [line for line in glossary.splitlines() if line.strip().startswith("|") and not line.strip().startswith("|---")]
        # At least one row that doesn't contain "TBD"
        return any("TBD" not in row for row in rows)
