"""Opencode subagent spawning for parallel task execution."""

import json
import logging
import subprocess
from collections import deque
from pathlib import Path

logger = logging.getLogger(__name__)


class SubagentSpawner:
    """Spawns opencode task processes for implementer subagents."""

    def __init__(self, repo_root: Path, opencode_path: str):
        self.repo_root = repo_root
        self.opencode_path = opencode_path
        self.log_dir = repo_root / ".main-flow" / "subagent-logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.done_dir = repo_root / ".main-flow" / "done"
        self.done_dir.mkdir(parents=True, exist_ok=True)

    def spawn(self, ticket_id: str, worktree_path: Path, spec_path: Path,
              ticket_path: Path, glossary_path: Path) -> subprocess.Popen:
        """Spawn implementer subagent for a ticket."""

        # Build prompt with context pointers (not content)
        prompt = f"""You are an implementer subagent for ticket: {ticket_id}

SPEC: {spec_path.relative_to(self.repo_root)}
TICKET: {ticket_path.relative_to(self.repo_root)}
GLOSSARY: {glossary_path.relative_to(self.repo_root)}
REPO: {self.repo_root}
WORKTREE: {worktree_path}

Instructions:
1. Work in the worktree at {worktree_path}
2. Run TDD: write failing test -> make pass -> refactor
3. Call code-review skill when done
4. Write completion signal to {self.done_dir / f'{ticket_id}.json'}
5. Exit - merger will handle merge

Output format (JSON to completion file):
{{
  "ticket_id": "{ticket_id}",
  "commit_sha": "<sha>",
  "tests_passed": true,
  "review_verdict": "clean|issues",
  "review_details": "..."
}}
"""
        log_file = self.log_dir / f"{ticket_id}.log"

        # Spawn opencode task in background
        cmd = [
            self.opencode_path, "task",
            "--prompt", prompt,
            "--cwd", str(worktree_path),
        ]

        # Open log file and spawn process; clean up log file on Popen failure
        log_handle = open(log_file, "w")
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # Detach from parent
            )
        except Exception:
            log_handle.close()
            # Remove the empty log file on spawn failure
            try:
                log_file.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        return proc

    def check_completion(self, ticket_id: str) -> dict | None:
        """Check if subagent completed. Returns completion data or None."""
        done_file = self.done_dir / f"{ticket_id}.json"
        if not done_file.exists():
            return None
        try:
            return json.loads(done_file.read_text())
        except json.JSONDecodeError as e:
            logger.warning("Failed to parse completion file for %s: %s", ticket_id, e)
            return None

    def tail_log(self, ticket_id: str, lines: int = 50) -> str:
        """Get last N lines of subagent log. Uses O(lines) memory."""
        log_file = self.log_dir / f"{ticket_id}.log"
        if not log_file.exists():
            return ""
        try:
            with open(log_file) as f:
                # Use deque for O(lines) memory instead of reading entire file
                return "".join(deque(f, maxlen=lines))
        except OSError as e:
            logger.warning("Failed to read log file for %s: %s", ticket_id, e)
            return ""
