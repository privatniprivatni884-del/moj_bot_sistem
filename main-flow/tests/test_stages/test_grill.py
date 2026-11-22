# tests/test_stages/test_grill.py
import tempfile
from pathlib import Path

from main_flow.config import Config
from main_flow.stages.grill import GrillStage
from main_flow.state import Stage, State


def test_grill_creates_glossary_and_adrs():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = GrillStage(state, config)

        # Mock LLM responses (simplified - real impl uses subagent)
        stage.run("Build a booking system for barbershops")

        assert (repo / "GLOSSARY.md").exists()
        assert (repo / "docs" / "adr").exists()
        assert len(list((repo / "docs" / "adr").glob("*.md"))) >= 1
        assert state.current_stage == Stage.SPEC
        assert "booking" in state.grill_transcript.lower()
