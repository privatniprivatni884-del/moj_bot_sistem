# tests/test_error_handling.py
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from main_flow.__main__ import app
from typer.testing import CliRunner


def test_non_git_directory_error(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.chdir(tmp)
        runner = CliRunner()
        result = runner.invoke(app, ["grill", "test"])
        assert result.exit_code == 1
        assert "Not a git repository" in result.output


def test_opencode_not_found_error(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        # Initialize a proper git repository
        subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, capture_output=True, check=True)
        monkeypatch.chdir(repo)

        # Mock shutil.which to return None using patch context manager
        with patch("shutil.which", return_value=None):
            runner = CliRunner()
            result = runner.invoke(app, ["implement"])
            # Should fail gracefully with helpful message
            assert "opencode" in result.output.lower()
