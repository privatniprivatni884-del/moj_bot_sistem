# tests/test_stages/test_spec.py
import tempfile
from pathlib import Path

from main_flow.config import Config
from main_flow.stages.spec import SpecStage
from main_flow.state import Stage, State


def test_spec_synthesizes_from_grill():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Booking system\nQ: What? A: Barbershop booking"
        (repo / "GLOSSARY.md").write_text("# Glossary\n| Term | Def | Alias |\n| Booking | Appointment | |")
        (repo / "docs" / "adr").mkdir(parents=True)
        (repo / "docs" / "adr" / "0001-initial.md").write_text("# ADR\nDecision: Use SQL")

        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)

        result = stage.run()

        assert result is True
        assert (repo / "SPEC.md").exists()
        spec = (repo / "SPEC.md").read_text()
        assert "Booking" in spec
        assert "Intent" in spec
        assert "Goals" in spec
        assert state.current_stage == Stage.TICKETS


def test_spec_builder_check_fails_on_too_many_tbd():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Test"
        # Provide minimal glossary/ADR so critical sections end up mostly TBD
        (repo / "GLOSSARY.md").write_text("# Glossary\n| Term | Def | Alias |\n| TBD | TBD | |")
        (repo / "docs" / "adr").mkdir(parents=True)
        (repo / "docs" / "adr" / "0001-initial.md").write_text("# ADR\nDecision: TBD")

        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)

        # Builder check should fail because glossary data is all TBD
        result = stage.run()

        # run() should return False when builder check fails
        assert result is False
        # Stage should not advance
        assert state.current_stage == Stage.SPEC
        # SPEC.md should still be created (written before builder check)
        assert (repo / "SPEC.md").exists()
        spec = (repo / "SPEC.md").read_text()
        # Gate passes (headers exist) but builder check failed - run() returns False
        assert stage.gate_passed() is True
        # Builder check directly should fail
        assert stage._builder_check(spec) is False


def test_spec_run_returns_false_when_glossary_missing():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Test"
        # No GLOSSARY.md
        (repo / "docs" / "adr").mkdir(parents=True)
        (repo / "docs" / "adr" / "0001-initial.md").write_text("# ADR\nDecision: Test")

        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)

        result = stage.run()

        assert result is False
        assert state.current_stage == Stage.SPEC


def test_spec_run_returns_false_when_adr_dir_missing():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Test"
        (repo / "GLOSSARY.md").write_text("# Glossary\n| Term | Def | Alias |\n| Test | Test def | |")
        # No docs/adr directory

        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)

        result = stage.run()

        assert result is False
        assert state.current_stage == Stage.SPEC


def test_spec_gate_passed_validates_required_sections():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Test"
        (repo / "GLOSSARY.md").write_text("# Glossary\n| Term | Def | Alias |\n| Test | Test def | |")
        (repo / "docs" / "adr").mkdir(parents=True)
        (repo / "docs" / "adr" / "0001-initial.md").write_text("# ADR\nDecision: Test")

        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)

        stage.run()

        # gate_passed should return True for valid spec
        assert stage.gate_passed() is True

        # Remove a required section and verify gate fails
        spec_path = repo / "SPEC.md"
        spec = spec_path.read_text()
        spec = spec.replace("## Goals", "## Goals_REMOVED")
        spec_path.write_text(spec)
        assert stage.gate_passed() is False
