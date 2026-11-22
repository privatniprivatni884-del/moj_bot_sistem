# tests/test_config.py
import tempfile
from pathlib import Path

from main_flow.config import load_config
from main_flow.detect import DetectedConfig


def test_config_defaults_from_detection():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        detected = DetectedConfig(
            tracker="github",
            language="python",
            test_cmd="pytest",
            lint_cmd="ruff check",
            opencode_path="/usr/bin/opencode",
        )
        config = load_config(repo, detected)
        assert config.tracker == "github"
        assert config.parallel_subagents == 3
        assert config.branch_template == "main-flow/{stage}-{slug}"


def test_config_overrides_from_file():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "config.toml").write_text("""
parallel_subagents = 5
branch_template = "feature/{slug}"
theme = "light"
""")
        detected = DetectedConfig(
            tracker="local",
            language="python",
            test_cmd="pytest",
            lint_cmd="ruff check",
            opencode_path="opencode",
        )
        config = load_config(repo, detected)
        assert config.parallel_subagents == 5
        assert config.branch_template == "feature/{slug}"
        assert config.theme == "light"
