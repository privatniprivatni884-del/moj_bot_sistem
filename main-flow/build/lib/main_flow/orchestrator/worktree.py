"""Git worktree management for parallel task execution."""

import logging
import shutil
from pathlib import Path

import git

logger = logging.getLogger(__name__)


class WorktreeManager:
    """Manages git worktrees for parallel task execution."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.repo = git.Repo(repo_root)
        self.worktree_base = repo_root / ".main-flow" / "worktrees"
        self.worktree_base.mkdir(parents=True, exist_ok=True)

    def create(self, branch_name: str, base_branch: str = "main") -> Path:
        """Create worktree for branch. Creates branch if needed. Idempotent.
        
        Uses unique branch name to avoid conflicts with existing worktrees.
        """
        # Use unique branch name to avoid "already used by worktree" errors
        safe_branch = branch_name.replace("/", "-")
        unique_branch = f"mf-{safe_branch}-{self._get_unique_suffix()}"
        
        wt_path = self.worktree_base / safe_branch

        # Check if worktree already exists and is valid
        if wt_path.exists():
            try:
                wt_repo = git.Repo(wt_path)
                if wt_repo.active_branch.name == unique_branch:
                    logger.info("Worktree already exists and is valid: %s", wt_path)
                    return wt_path
                else:
                    logger.warning("Worktree exists but on wrong branch, recreating: %s", wt_path)
                    self.remove(wt_path)
            except (git.InvalidGitRepositoryError, git.NoSuchPathError) as e:
                logger.warning("Worktree exists but is invalid (%s), recreating: %s", e, wt_path)
                self.remove(wt_path)

        # Ensure branch exists
        if unique_branch not in self.repo.heads:
            self.repo.git.branch(unique_branch, base_branch)

        # Add worktree
        self.repo.git.worktree("add", str(wt_path), unique_branch)
        logger.info("Created worktree: %s (branch: %s)", wt_path, unique_branch)
        return wt_path

    def _get_unique_suffix(self) -> str:
        """Generate unique suffix for branch name."""
        import uuid
        return uuid.uuid4().hex[:8]

    def remove(self, wt_path: Path) -> bool:
        """Remove worktree and cleanup. Returns True on success."""
        if not wt_path.exists():
            logger.debug("Worktree does not exist: %s", wt_path)
            return True
        try:
            self.repo.git.worktree("remove", "--force", str(wt_path))
            # git worktree remove --force already deletes the directory,
            # but if it didn't (e.g., on older git), clean up
            if wt_path.exists():
                shutil.rmtree(wt_path)
            logger.info("Removed worktree: %s", wt_path)
            return True
        except Exception as e:
            logger.warning("Failed to remove worktree %s: %s", wt_path, e)
            return False

    def get_branch(self, wt_path: Path) -> str:
        """Get current branch of worktree."""
        wt_repo = git.Repo(wt_path)
        return wt_repo.active_branch.name

    def list_worktrees(self) -> list[Path]:
        return [self.worktree_base / d for d in self.worktree_base.iterdir() if d.is_dir()]

    def cleanup_all(self):
        for wt in self.list_worktrees():
            self.remove(wt)
