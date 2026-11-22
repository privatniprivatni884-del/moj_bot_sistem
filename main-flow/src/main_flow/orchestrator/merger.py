# src/main_flow/orchestrator/merger.py
"""Merger for integrating completed ticket worktrees into the integration branch."""

import logging
from pathlib import Path

import git

logger = logging.getLogger(__name__)


class Merger:
    """Merges completed ticket worktrees into the integration branch."""

    def __init__(self, repo_root: Path, integration_branch: str, merge_strategy: str = "no-ff", base_branch: str = "main"):
        self.repo_root = repo_root
        self.repo = git.Repo(repo_root)
        self.integration_branch = integration_branch
        self.merge_strategy = merge_strategy
        self.base_branch = base_branch

    def merge_ticket(self, ticket_id: str, worktree_path: Path, commit_sha: str) -> bool:
        """Merge completed ticket worktree into integration branch."""
        try:
            # Ensure integration branch exists
            if self.integration_branch not in self.repo.heads:
                self.repo.git.branch(self.integration_branch, self.base_branch)

            # Checkout integration branch
            self.repo.git.checkout(self.integration_branch)

            # Merge with strategy
            if self.merge_strategy == "no-ff":
                self.repo.git.merge("--no-ff", commit_sha, "-m", f"Merge {ticket_id}")
            elif self.merge_strategy == "squash":
                self.repo.git.merge("--squash", commit_sha)
                self.repo.index.commit(f"Merge {ticket_id} (squash)")
            else:  # ff
                self.repo.git.merge(commit_sha)

            return True
        except git.GitCommandError as e:
            # Merge conflict - leave for manual resolution
            logger.warning("Merge conflict for %s: %s", ticket_id, e)
            return False

    def create_integration_branch(self, base: str | None = None) -> str:
        branch_name = self.integration_branch
        if branch_name not in self.repo.heads:
            base_branch = base or self.base_branch
            self.repo.git.branch(branch_name, base_branch)
        return branch_name
