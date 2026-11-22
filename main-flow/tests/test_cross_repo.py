# tests/test_cross_repo.py
import os
import tempfile
from pathlib import Path

import git
from typer.testing import CliRunner

from main_flow.__main__ import app
from main_flow.detect import detect_config


def test_python_repo_flow():
    """Test full flow in a Python project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "pyproject.toml").write_text("""
[project]
name = "test-proj"
dependencies = []
""")
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")

        # Change to the temp repo directory
        old_cwd = os.getcwd()
        os.chdir(repo)
        try:
            runner = CliRunner()
            # Run each stage in CLI mode
            result = runner.invoke(app, ["grill", "Simple CLI tool", "--no-tui"])
            assert result.exit_code == 0

            result = runner.invoke(app, ["spec", "--no-tui"])
            assert result.exit_code == 0

            result = runner.invoke(app, ["tickets", "--no-tui"])
            assert result.exit_code == 0

            result = runner.invoke(app, ["status"])
            assert result.exit_code == 0
            assert "IMPLEMENT" in result.output
        finally:
            os.chdir(old_cwd)


def test_javascript_repo_detection():
    """Test auto-detection works for JS project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "package.json").write_text('{"name": "test"}')
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")

        config = detect_config(repo)
        assert config.language == "javascript"
        assert config.test_cmd == "npm test"


def test_package_installable():
    """Test package can be installed with pipx."""
    # This runs in CI with actual pipx install (see .github/workflows/test.yml)
    # Unit test only verifies package structure - actual pipx install tested in CI
    project_root = Path(__file__).parent.parent
    assert (project_root / "pyproject.toml").exists()
    assert (project_root / "src" / "main_flow" / "__main__.py").exists()


def test_go_repo_detection():
    """Test auto-detection works for Go project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "go.mod").write_text("module test\n")
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")

        config = detect_config(repo)
        assert config.language == "go"
        assert config.test_cmd == "go test ./..."


def test_rust_repo_detection():
    """Test auto-detection works for Rust project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "Cargo.toml").write_text('[package]\nname = "test"\n')
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")

        config = detect_config(repo)
        assert config.language == "rust"
        assert config.test_cmd == "cargo test"


def test_cli_help_works():
    """Test CLI help command works."""
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Grill" in result.output
    assert "Spec" in result.output
    assert "Tickets" in result.output
    assert "Implement" in result.output


def test_version_flag():
    """Test --version flag works."""
    runner = CliRunner()
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "main-flow" in result.output