import tempfile
from pathlib import Path

import git
from main_flow.orchestrator.worktree import WorktreeManager


def test_worktree_create_and_cleanup():
    with tempfile.TemporaryDirectory() as tmp:
        repo_path = Path(tmp)
        repo = git.Repo.init(repo_path, initial_branch="main")
        # Configure git user for commits
        repo.git.config("user.email", "test@example.com")
        repo.git.config("user.name", "Test User")
        (repo_path / "README.md").write_text("# Test")
        repo.git.add(".")
        repo.git.commit("-m", "initial")

        mgr = WorktreeManager(repo_path)
        wt_path = mgr.create("test-branch", "main")

        assert wt_path.exists()
        assert (wt_path / "README.md").exists()
        assert mgr.get_branch(wt_path) == "test-branch"

        mgr.remove(wt_path)
        assert not wt_path.exists()
