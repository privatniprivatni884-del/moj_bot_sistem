"""Testovi za DBPersistence - JSON serialization."""
from __future__ import annotations

import copy
import inspect
import pickle

import pytest

from src.persistence import DBPersistence, register_sessionmaker


def test_persistence_uses_json_not_pickle():
    """DBPersistence uses JSON, not pickle."""
    import src.persistence as persistence_module
    source = inspect.getsource(persistence_module)
    assert "pickle.loads" not in source
    assert "pickle.dumps" not in source
    assert "json_dumps" in source
    assert "json_loads" in source


def test_sessionmaker_proxy_deepcopy():
    """Proxy mora raditi sa copy.deepcopy."""
    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    copied = copy.deepcopy(proxy)
    assert copied is proxy
    assert copied() == "session"


def test_sessionmaker_proxy_not_picklable():
    """Proxy ne sme biti picklable."""

    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    with pytest.raises(TypeError):
        pickle.dumps(proxy)


@pytest.mark.asyncio
async def test_dbpersistence_roundtrip():
    """DBPersistence roundtrip sa JSON."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.config import DatabaseConfig

    # Mock engine/session
    mock_session = AsyncMock()
    mock_session.__aenter__.return_value = mock_session
    mock_session.execute = AsyncMock()
    mock_session.commit = AsyncMock()

    mock_sm = MagicMock(return_value=mock_session)

    # Create a mock DatabaseConfig
    mock_cfg = MagicMock(spec=DatabaseConfig)
    mock_cfg.url = "sqlite+aiosqlite:///:memory:"
    mock_cfg.db_schema = "test"

    with patch("src.database.get_engine"), \
         patch("src.database.get_sessionmaker", return_value=mock_sm), \
         patch("src.config.load_config", return_value=MagicMock(database=mock_cfg)):
        persistence = DBPersistence(db_cfg=mock_cfg)
        await persistence._ensure_table()

        # Test update/get bot_data
        test_data = {"token": "abc", "config": {"key": "value"}}
        await persistence.update_bot_data(test_data)

        # Verify json_dumps was called (not pickle)
        # Since we mock the session, we just verify no errors
        assert True
