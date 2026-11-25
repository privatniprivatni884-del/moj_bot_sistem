# src/main_flow/config.py
import tomllib
from dataclasses import dataclass
from pathlib import Path

from main_flow.detect import DetectedConfig


@dataclass
class Config:
    tracker: str
    language: str
    test_cmd: str
    lint_cmd: str
    opencode_path: str
    parallel_subagents: int = 3
    branch_template: str = "main-flow/{stage}-{slug}"
    theme: str = "dark"  # "dark" | "light" | "auto"
    test_timeout: int = 300  # seconds
    merge_strategy: str = "no-ff"  # "no-ff" | "ff" | "squash"
    poll_interval_seconds: int = 2  # Poll interval for subagent completion checks
    base_branch: str = "main"  # Default base branch for integration branch creation


def load_config(repo_root: Path, detected: DetectedConfig) -> Config:
    config_path = repo_root / ".main-flow" / "config.toml"
    overrides = {}
    if config_path.exists():
        overrides = tomllib.loads(config_path.read_text())

    return Config(
        tracker=detected.tracker,
        language=detected.language,
        test_cmd=detected.test_cmd,
        lint_cmd=detected.lint_cmd,
        opencode_path=detected.opencode_path,
        parallel_subagents=overrides.get("parallel_subagents", 3),
        branch_template=overrides.get("branch_template", "main-flow/{stage}-{slug}"),
        theme=overrides.get("theme", "dark"),
        test_timeout=overrides.get("test_timeout", 300),
        merge_strategy=overrides.get("merge_strategy", "no-ff"),
        poll_interval_seconds=overrides.get("poll_interval_seconds", 2),
        base_branch=overrides.get("base_branch", "main"),
    )
