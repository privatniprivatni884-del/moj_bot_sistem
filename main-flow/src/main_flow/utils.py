# src/main_flow/utils.py
import sys
from pathlib import Path
from typing import Optional


class MainFlowError(Exception):
    """Base exception for main-flow errors."""
    def __init__(self, message: str, hint: Optional[str] = None):
        self.message = message
        self.hint = hint
        super().__init__(message)


class NotGitRepoError(MainFlowError):
    def __init__(self, path: Path):
        super().__init__(
            f"Not a git repository: {path}",
            "Run `git init` to initialize a repository."
        )


class OpencodeNotFoundError(MainFlowError):
    def __init__(self):
        super().__init__(
            "opencode not found in PATH",
            "Install opencode: `pipx install opencode` or visit https://opencode.ai"
        )


class StateCorruptedError(MainFlowError):
    def __init__(self, path: Path):
        super().__init__(
            f"State file corrupted: {path}",
            "Run `main-flow clean` to reset state, or manually delete .main-flow/"
        )


def handle_error(error: Exception, verbose: bool = False) -> int:
    """Print user-friendly error and return exit code."""
    if isinstance(error, MainFlowError):
        print(f"Error: {error.message}", file=sys.stderr)
        if error.hint:
            print(f"Hint: {error.hint}", file=sys.stderr)
        return 1
    elif isinstance(error, KeyboardInterrupt):
        print("\nInterrupted.", file=sys.stderr)
        return 130
    else:
        print(f"Unexpected error: {error}", file=sys.stderr)
        if verbose:
            import traceback
            traceback.print_exc()
        return 1
