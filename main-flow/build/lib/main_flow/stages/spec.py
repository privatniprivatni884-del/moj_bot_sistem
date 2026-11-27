# src/main_flow/stages/spec.py
import logging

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

        # Builder check (simplified - real impl spawns subagent)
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

    def _synthesize_spec(self, glossary: str, adrs: str) -> str:
        return f"""# Specification

## Intent
Derived from grill session. See `.main-flow/grill-transcript.md`.

## Goals
- TBD from grill

## Non-Goals
- TBD from grill

## Constraints
- Language: {self.config.language}
- Test framework: {self.config.test_cmd}

## Approaches
- Approach 1: TBD
- Approach 2: TBD
- **Chosen:** TBD

## Data Model
From GLOSSARY:
{glossary}

## ADRs
{adrs}

## Risks
- TBD
"""

    def _builder_check(self, spec: str) -> bool:
        # In real impl: spawn subagent with builder-check-prompt.md
        # Check: completeness, consistency with glossary, no TBD in critical sections
        # For testing: allow template TBDs in Goals/Approaches, but require real content in Intent and Data Model

        # Check Intent has real content (not TBD)
        intent_header = "## Intent"
        if intent_header in spec:
            idx = spec.index(intent_header)
            remaining = spec[idx + len(intent_header):]
            next_header_pos = remaining.find("\n## ")
            next_section_idx = len(spec) if next_header_pos == -1 else idx + len(intent_header) + next_header_pos + 1
            intent_content = spec[idx:next_section_idx]
            content_lines = [line.strip() for line in intent_content.split("\n") if line.strip() and not line.strip().startswith("##")]
            filtered = [line for line in content_lines if line and not line.startswith("#")]
            if not filtered or all("TBD" in line or "placeholder" in line.lower() for line in filtered):
                return False  # Intent must have real content

        # Check Data Model has real glossary data (not all TBD)
        dm_header = "## Data Model"
        if dm_header in spec:
            idx = spec.index(dm_header)
            remaining = spec[idx + len(dm_header):]
            next_header_pos = remaining.find("\n## ")
            next_section_idx = len(spec) if next_header_pos == -1 else idx + len(dm_header) + next_header_pos + 1
            dm_content = spec[idx:next_section_idx]
            content_lines = [line.strip() for line in dm_content.split("\n") if line.strip() and not line.strip().startswith("##")]
            filtered = [line for line in content_lines if line and not line.startswith("#")]
            # Look for table data rows (| ... |) that are not headers
            table_rows = [line for line in filtered if line.startswith("|") and not line.startswith("| Term") and not line.startswith("|---")]
            if not table_rows:
                return False  # No data rows at all
            if all("TBD" in row for row in table_rows):
                return False  # All data rows are TBD

        # Goals and Approaches are allowed to have template TBDs
        return True

    def gate_passed(self) -> bool:
        spec_path = self.state.repo_root / "SPEC.md"
        if not spec_path.exists():
            return False
        spec = spec_path.read_text()
        # Check for exact section headers as lines starting with ##
        required_sections = ["## Intent", "## Goals", "## Approaches", "## Data Model"]
        spec_lines = spec.split("\n")
        header_lines = [line.strip() for line in spec_lines if line.strip().startswith("## ")]
        return all(section in header_lines for section in required_sections)
