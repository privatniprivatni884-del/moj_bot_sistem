"""Git worktree management for parallel task execution."""

import shutil
from pathlib import Path

import git


class WorktreeManager:
    """Manages git worktrees for parallel task execution."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.repo = git.Repo(repo_root)
        self.worktree_base = repo_root / ".main-flow" / "worktrees"
        self.worktree_base.mkdir(parents=True, exist_ok=True)

    def create(self, branch_name: str, base_branch: str = "main") -> Path:
        """Create worktree for branch. Creates branch if needed."""
        wt_path = self.worktree_base / branch_name.replace("/", "-")

        # Ensure branch exists
        if branch_name not in self.repo.heads:
            self.repo.git.branch(branch_name, base_branch)

        # Add worktree
        self.repo.git.worktree("add", str(wt_path), branch_name)
        return wt_path

    def remove(self, wt_path: Path):
        """Remove worktree and cleanup."""
        if wt_path.exists():
            self.repo.git.worktree("remove", "--force", str(wt_path))
            shutil.rmtree(wt_path, ignore_errors=True)

    def get_branch(self, wt_path: Path) -> str:
        """Get current branch of worktree."""
        wt_repo = git.Repo(wt_path)
        return wt_repo.active_branch.name

    def list_worktrees(self) -> list[Path]:
        return [self.worktree_base / d for d in self.worktree_base.iterdir() if d.is_dir()]

    def cleanup_all(self):
        for wt in self.list_worktrees():
            self.remove(wt)
