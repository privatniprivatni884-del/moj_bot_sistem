import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
import git
from main_flow.stages.implement import ImplementStage
from main_flow.state import State, Stage
from main_flow.config import Config


def test_implement_runs_subagents_on_frontier():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo, initial_branch="main")
        g.git.config("user.email", "test@example.com")
        g.git.config("user.name", "Test User")
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        state = State(repo)
        state.current_stage = Stage.IMPLEMENT
        state.frontier = ["TICKET-001", "TICKET-002"]
        state.task_graph_path = str(repo / ".main-flow" / "task-graph.json")
        state.integration_branch = "main-flow/integrate-test"
        
        # Create minimal task graph
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "task-graph.json").write_text("""
{"nodes": [{"id": "TICKET-001", "title": "Setup DB"}, {"id": "TICKET-002", "title": "API"}], "edges": []}
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode", parallel_subagents=2
        )
        stage = ImplementStage(state, config)
        
        with patch("main_flow.orchestrator.subagent.SubagentSpawner.spawn") as mock_spawn:
            mock_proc = MagicMock()
            mock_proc.pid = 12345
            mock_spawn.return_value = mock_proc
            
            with patch("main_flow.orchestrator.subagent.SubagentSpawner.check_completion") as mock_check:
                mock_check.side_effect = [
                    {"ticket_id": "TICKET-001", "commit_sha": "abc123", "tests_passed": True, "review_verdict": "clean"},
                    {"ticket_id": "TICKET-002", "commit_sha": "def456", "tests_passed": True, "review_verdict": "clean"},
                ]
                
                with patch("main_flow.orchestrator.merger.Merger.merge_ticket") as mock_merge:
                    mock_merge.return_value = True
                    
                    result = stage.run()
                    
                    assert mock_spawn.call_count == 2
                    assert "TICKET-001" in state.completed_tickets
                    assert "TICKET-002" in state.completed_tickets


def test_implement_gate_passed():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.IMPLEMENT
        state.frontier = []
        state.task_graph_path = str(repo / ".main-flow" / "task-graph.json")
        state.integration_branch = "main-flow/integrate-test"
        state.completed_tickets = ["TICKET-001"]
        
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "task-graph.json").write_text("""
{"nodes": [{"id": "TICKET-001", "title": "Setup DB"}], "edges": []}
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode", parallel_subagents=1
        )
        stage = ImplementStage(state, config)
        
        # Should pass - completed tickets > 0 and frontier empty
        assert stage.gate_passed() is True
        
        # Should fail - no completed tickets
        state.completed_tickets = []
        state.frontier = []
        assert stage.gate_passed() is False
        
        # Should fail - frontier not empty
        state.completed_tickets = ["TICKET-001"]
        state.frontier = ["TICKET-002"]
        assert stage.gate_passed() is False