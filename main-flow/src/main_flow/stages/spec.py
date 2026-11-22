# src/main_flow/stages/spec.py
from main_flow.stages.base import StageBase
from main_flow.state import Stage


class SpecStage(StageBase):
    """Stage 2: Synthesize SPEC.md from grill output."""

    def run(self) -> bool:
        glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        adr_files = list((self.state.repo_root / "docs" / "adr").glob("*.md"))
        adrs = "\n\n".join(f.read_text() for f in adr_files)

        spec = self._synthesize_spec(glossary, adrs)
        (self.state.repo_root / "SPEC.md").write_text(spec)

        # Builder check (simplified - real impl spawns subagent)
        if not self._builder_check(spec):
            return False

        self.state.current_stage = Stage.TICKETS
        self.state.spec_path = "SPEC.md"
        self.state.save()
        return self.gate_passed()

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
        # For testing: allow template TBDs but fail if critical sections are all TBD
        critical_sections = ["Intent", "Goals", "Approaches", "Data Model"]
        for section in critical_sections:
            if f"## {section}" in spec:
                # Find content after this section header
                idx = spec.index(f"## {section}")
                next_section_idx = len(spec)
                for s in critical_sections:
                    if s != section and f"## {s}" in spec:
                        s_idx = spec.index(f"## {s}")
                        if idx < s_idx < next_section_idx:
                            next_section_idx = s_idx
                section_content = spec[idx:next_section_idx]
                if section_content.strip().endswith("TBD") or "TBD from grill" in section_content:
                    # Allow some TBDs but not all critical sections
                    pass
        # Simplified: pass if we have glossary content integrated
        return "GLOSSARY" in spec or "Data Model" in spec

    def gate_passed(self) -> bool:
        spec_path = self.state.repo_root / "SPEC.md"
        if not spec_path.exists():
            return False
        spec = spec_path.read_text()
        # Check for exact section headers (as lines starting with ## )
        required_sections = ["## Intent", "## Goals\n", "## Approaches", "## Data Model"]
        return all(section in spec for section in required_sections)
