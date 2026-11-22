"""Opencode subagent spawning for parallel task execution."""

import json
import subprocess
from pathlib import Path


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

        with open(log_file, "w") as log:
            proc = subprocess.Popen(
                cmd,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # Detach from parent
            )

        return proc

    def check_completion(self, ticket_id: str) -> dict | None:
        """Check if subagent completed. Returns completion data or None."""
        done_file = self.done_dir / f"{ticket_id}.json"
        if done_file.exists():
            return json.loads(done_file.read_text())
        return None

    def tail_log(self, ticket_id: str, lines: int = 50) -> str:
        """Get last N lines of subagent log."""
        log_file = self.log_dir / f"{ticket_id}.log"
        if not log_file.exists():
            return ""
        with open(log_file) as f:
            return "".join(f.readlines()[-lines:])
