import tempfile
from pathlib import Path
import git
from main_flow.orchestrator.merger import Merger
from main_flow.orchestrator.worktree import WorktreeManager


def test_merger_merges_completed_ticket():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo, initial_branch="main")
        g.git.config("user.email", "test@example.com")
        g.git.config("user.name", "Test User")
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        # Create integration branch
        g.git.branch("main-flow/integrate-test", "main")
        
        mgr = WorktreeManager(repo)
        wt_path = mgr.create("ticket-001", "main-flow/integrate-test")
        
        # Make change in worktree
        (wt_path / "feature.txt").write_text("done")
        wt_repo = git.Repo(wt_path)
        wt_repo.index.add(["feature.txt"])
        commit = wt_repo.index.commit("feat: ticket 001")
        
        # Merge
        merger = Merger(repo, "main-flow/integrate-test", "no-ff")
        result = merger.merge_ticket("TICKET-001", wt_path, commit.hexsha)
        
        assert result is True
        # Verify merge commit exists on integration branch
        g.git.checkout("main-flow/integrate-test")
        assert (repo / "feature.txt").exists()
        assert (repo / "feature.txt").read_text() == "done"


def test_merger_creates_integration_branch():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo, initial_branch="main")
        g.git.config("user.email", "test@example.com")
        g.git.config("user.name", "Test User")
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        merger = Merger(repo, "main-flow/integrate-new", "no-ff")
        branch_name = merger.create_integration_branch("main")
        
        assert branch_name == "main-flow/integrate-new"
        assert branch_name in g.heads


def test_merger_squash_strategy():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo, initial_branch="main")
        g.git.config("user.email", "test@example.com")
        g.git.config("user.name", "Test User")
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        # Create integration branch
        g.git.branch("main-flow/integrate-squash", "main")
        
        mgr = WorktreeManager(repo)
        wt_path = mgr.create("ticket-squash", "main-flow/integrate-squash")
        
        # Make change in worktree
        (wt_path / "feature.txt").write_text("squashed")
        wt_repo = git.Repo(wt_path)
        wt_repo.index.add(["feature.txt"])
        commit = wt_repo.index.commit("feat: ticket squash")
        
        # Merge with squash strategy
        merger = Merger(repo, "main-flow/integrate-squash", "squash")
        result = merger.merge_ticket("TICKET-SQUASH", wt_path, commit.hexsha)
        
        assert result is True
        # Verify merge commit exists on integration branch
        g.git.checkout("main-flow/integrate-squash")
        assert (repo / "feature.txt").exists()
        assert (repo / "feature.txt").read_text() == "squashed"


def test_merger_ff_strategy():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo, initial_branch="main")
        g.git.config("user.email", "test@example.com")
        g.git.config("user.name", "Test User")
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        # Create integration branch
        g.git.branch("main-flow/integrate-ff", "main")
        
        mgr = WorktreeManager(repo)
        wt_path = mgr.create("ticket-ff", "main-flow/integrate-ff")
        
        # Make change in worktree
        (wt_path / "feature.txt").write_text("fast-forward")
        wt_repo = git.Repo(wt_path)
        wt_repo.index.add(["feature.txt"])
        commit = wt_repo.index.commit("feat: ticket ff")
        
        # Merge with ff strategy
        merger = Merger(repo, "main-flow/integrate-ff", "ff")
        result = merger.merge_ticket("TICKET-FF", wt_path, commit.hexsha)
        
        assert result is True
        # Verify merge commit exists on integration branch
        g.git.checkout("main-flow/integrate-ff")
        assert (repo / "feature.txt").exists()
        assert (repo / "feature.txt").read_text() == "fast-forward"