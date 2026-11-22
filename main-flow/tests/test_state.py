# tests/test_state.py
import tempfile
from pathlib import Path

from main_flow.state import Stage, State


def test_state_save_load():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        state.completed_tickets = ["TICKET-001", "TICKET-002"]
        state.frontier = ["TICKET-003"]
        state.grill_transcript = "Q: What? A: Thing."
        state.save()

        # Load fresh
        state2 = State.load(repo)
        assert state2.current_stage == Stage.TICKETS
        assert state2.completed_tickets == ["TICKET-001", "TICKET-002"]
        assert state2.frontier == ["TICKET-003"]
        assert state2.grill_transcript == "Q: What? A: Thing."


def test_state_checkpoint_rollback():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.checkpoint("pre-spec")

        state.current_stage = Stage.TICKETS
        state.save()

        state.rollback("pre-spec")
        assert state.current_stage == Stage.SPEC


def test_state_corrupted_recovery():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Write corrupted state
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "state.json").write_text("{not valid json")

        state = State.load(repo)
        assert state.current_stage == Stage.GRILL  # Default
        assert state.completed_tickets == []
