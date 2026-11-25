# src/main_flow/detect.py
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DetectedConfig:
    tracker: str           # "github" | "gitlab" | "linear" | "local"
    language: str          # "python" | "javascript" | "go" | "rust" | "unknown"
    test_cmd: str          # e.g. "pytest", "npm test", "go test", "cargo test"
    lint_cmd: str          # e.g. "ruff check", "eslint", "golangci-lint", "cargo clippy"
    opencode_path: str     # absolute path to opencode binary


def detect_config(repo_root: Path) -> DetectedConfig:
    # Issue tracker detection
    if (repo_root / ".github").exists():
        tracker = "github"
    elif (repo_root / ".gitlab").exists():
        tracker = "gitlab"
    elif (repo_root / "linear.toml").exists():
        tracker = "linear"
    else:
        tracker = "local"

    # Language detection
    if (repo_root / "pyproject.toml").exists():
        language = "python"
        test_cmd = "pytest"
        lint_cmd = "ruff check"
    elif (repo_root / "package.json").exists():
        language = "javascript"
        test_cmd = "npm test"
        lint_cmd = "eslint"
    elif (repo_root / "go.mod").exists():
        language = "go"
        test_cmd = "go test ./..."
        lint_cmd = "golangci-lint run"
    elif (repo_root / "Cargo.toml").exists():
        language = "rust"
        test_cmd = "cargo test"
        lint_cmd = "cargo clippy"
    else:
        language = "unknown"
        test_cmd = ""
        lint_cmd = ""

    # opencode detection
    opencode_path = shutil.which("opencode") or "opencode"

    return DetectedConfig(
        tracker=tracker,
        language=language,
        test_cmd=test_cmd,
        lint_cmd=lint_cmd,
        opencode_path=opencode_path,
    )
