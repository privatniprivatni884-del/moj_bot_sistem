"""F5-9: E2E testovi create_bot CLI father/godfather."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from scripts.create_bot import main


@pytest_asyncio.fixture
async def temp_config_dir(tmp_path):
    """Create a temporary config directory and set it as CWD for isolation."""
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)

    # Create a minimal config.toml
    (config_dir / "config.toml").write_text("log_level = \"INFO\"\n\n[bot]\ntoken_encrypted = \"\"\nowner_id = 123\n")

    # Save original CWD and change to tmp_path
    original_cwd = os.getcwd()
    os.chdir(tmp_path)

    yield config_dir

    # Restore CWD
    os.chdir(original_cwd)


@pytest.mark.asyncio
async def test_create_father_e2e(temp_config_dir):
    """E2E: create father + config + update config.toml (DB insert mocked)."""
    # Mock the DB insert to avoid needing a real database
    with patch("scripts.create_bot._insert_father_registry", new_callable=AsyncMock) as mock_insert:
        exit_code = main([
            "--father", "--owner-id", "999999", "--token", "123:TEST",
            "--father-id", "testfather1", "--port", "18001", "--schema", "father1",
        ])
        # Should succeed (exit 0)
        assert exit_code == 0
        mock_insert.assert_called_once()

    # Verify config created
    config_file = Path("config") / "testfather1.toml"
    assert config_file.exists()

    # Verify config.toml updated with father api_url
    main_config = Path("config") / "config.toml"
    content = main_config.read_text()
    assert "api_url = \"http://127.0.0.1:18001\"" in content


@pytest.mark.asyncio
async def test_create_godfather_singleton(temp_config_dir):
    """Godfather singleton — drugi put fail."""
    exit_code = main(["--godfather", "--owner-id", "1", "--token", "tok"])
    assert exit_code == 0  # First succeeds

    # Second attempt should fail
    exit_code2 = main(["--godfather", "--owner-id", "2", "--token", "tok2"])
    assert exit_code2 != 0
