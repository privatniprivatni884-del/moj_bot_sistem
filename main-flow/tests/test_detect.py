# tests/test_detect.py
import tempfile
from pathlib import Path

from main_flow.detect import detect_config


def test_detect_github_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".github").mkdir()
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "github"


def test_detect_gitlab_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".gitlab").mkdir()
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "gitlab"


def test_detect_linear_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "linear.toml").write_text("")
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "linear"


def test_detect_local_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "local"


def test_detect_python_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "pyproject.toml").write_text("[project]\nname = 'test'\n")
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "python"
        assert config.test_cmd == "pytest"
        assert "ruff" in config.lint_cmd


def test_detect_node_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "package.json").write_text('{"name": "test"}')
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "javascript"
        assert config.test_cmd == "npm test"
        assert "eslint" in config.lint_cmd


def test_detect_go_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "go.mod").write_text("module test\n")
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "go"
        assert config.test_cmd == "go test ./..."
        assert "golangci-lint" in config.lint_cmd


def test_detect_rust_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "Cargo.toml").write_text('[package]\nname = "test"\n')
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "rust"
        assert config.test_cmd == "cargo test"
        assert "cargo clippy" in config.lint_cmd


def test_detect_unknown_language():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "unknown"
        assert config.test_cmd == ""
        assert config.lint_cmd == ""


def test_detect_opencode_in_path(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Mock shutil.which
        import shutil
        monkeypatch.setattr(shutil, "which", lambda x: "/usr/bin/opencode" if x == "opencode" else None)
        config = detect_config(repo)
        assert config.opencode_path == "/usr/bin/opencode"


def test_detect_opencode_not_in_path(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Mock shutil.which to return None
        import shutil
        monkeypatch.setattr(shutil, "which", lambda x: None)
        config = detect_config(repo)
        assert config.opencode_path == "opencode"
