# tests/test_cli_integration.py
import os
import tempfile
from pathlib import Path

import git
from main_flow.__main__ import app
from typer.testing import CliRunner


def test_full_cli_flow():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")

        # Change to the temp repo directory
        old_cwd = os.getcwd()
        os.chdir(repo)
        try:
            runner = CliRunner()

            # Test grill command (with --no-tui for automated testing)
            result = runner.invoke(app, ["grill", "--no-tui", "Build a todo app"])
            assert result.exit_code == 0
            assert (repo / "GLOSSARY.md").exists()

            # Test spec command
            result = runner.invoke(app, ["spec", "--no-tui"])
            assert result.exit_code == 0
            assert (repo / "SPEC.md").exists()

            # Test tickets command
            result = runner.invoke(app, ["tickets", "--no-tui"])
            assert result.exit_code == 0
            assert (repo / "tickets").exists()

            # Test status command
            result = runner.invoke(app, ["status"])
            assert result.exit_code == 0
            assert "IMPLEMENT" in result.output or "TICKETS" in result.output
        finally:
            os.chdir(old_cwd)
