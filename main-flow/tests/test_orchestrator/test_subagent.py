import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from main_flow.orchestrator.subagent import SubagentSpawner


def test_subagent_spawns_opencode_task():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()

        spawner = SubagentSpawner(repo, "opencode")

        with patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.pid = 12345
            mock_popen.return_value = mock_proc

            proc = spawner.spawn(
                ticket_id="TICKET-001",
                worktree_path=repo / "wt",
                spec_path=repo / "SPEC.md",
                ticket_path=repo / "tickets" / "TICKET-001.md",
                glossary_path=repo / "GLOSSARY.md",
            )

            assert proc == mock_proc
            mock_popen.assert_called_once()
            # Verify command includes opencode task with correct args
            call_args = mock_popen.call_args[0][0]
            assert "opencode" in call_args[0]
            assert "task" in call_args
