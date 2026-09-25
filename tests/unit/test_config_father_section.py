import pytest
import tempfile
import shutil
from pathlib import Path

from src.config import load_config


def test_father_section_loads_from_toml():
    """Config loads [father] api_url from TOML."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir) / "config"
        config_dir.mkdir()
        
        toml_content = """
[bot]
token_encrypted = "test"
owner_id = 1

[father]
api_url = "http://custom-father:8081"
"""
        (config_dir / "test_bot.toml").write_text(toml_content)
        
        # Change to temp directory so load_config finds the config
        old_cwd = Path.cwd()
        try:
            import os
            os.chdir(tmpdir)
            cfg = load_config("test_bot")
            assert cfg.father.api_url == "http://custom-father:8081"
        finally:
            os.chdir(old_cwd)


def test_father_section_defaults_when_missing():
    """Config uses default when [father] section missing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir) / "config"
        config_dir.mkdir()
        
        toml_content = """
[bot]
token_encrypted = "test"
owner_id = 1
"""
        (config_dir / "test_bot2.toml").write_text(toml_content)
        
        old_cwd = Path.cwd()
        try:
            import os
            os.chdir(tmpdir)
            cfg = load_config("test_bot2")
            assert cfg.father.api_url == "http://127.0.0.1:8001"  # default
        finally:
            os.chdir(old_cwd)
