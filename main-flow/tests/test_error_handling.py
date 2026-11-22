# tests/test_error_handling.py
from typer.testing import CliRunner
from main_flow.__main__ import app
import tempfile
import os
import subprocess
from pathlib import Path


def test_non_git_directory_error():
    with tempfile.TemporaryDirectory() as tmp:
        runner = CliRunner()
        old_cwd = os.getcwd()
        try:
            os.chdir(tmp)
            result = runner.invoke(app, ["grill", "test"])
            assert result.exit_code == 1
            assert "Not a git repository" in result.output
        finally:
            os.chdir(old_cwd)


def test_opencode_not_found_error():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        # Initialize a proper git repository
        subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, capture_output=True, check=True)
        
        # Mock shutil.which to return None
        import shutil
        original_which = shutil.which
        shutil.which = lambda x: None if x == "opencode" else original_which(x)

        old_cwd = os.getcwd()
        try:
            os.chdir(str(repo))
            runner = CliRunner()
            result = runner.invoke(app, ["implement"])
            # Should fail gracefully with helpful message
            assert "opencode" in result.output.lower()
        finally:
            os.chdir(old_cwd)
            shutil.which = original_which