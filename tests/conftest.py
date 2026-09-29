"""Shared test utilities for integration tests."""

from src.database import get_sessionmaker as real_get_sessionmaker

REAL_GET_SESSIONMAKER = real_get_sessionmaker

_test_db_ctx = None


def _mock_get_sessionmaker(_cfg):
    """Mock get_sessionmaker that returns the test sessionmaker."""
    # Import here to avoid circular import, get from integration conftest
    from tests.integration.conftest import _test_db_ctx as integration_test_db_ctx
    global _test_db_ctx
    _test_db_ctx = integration_test_db_ctx
    if _test_db_ctx is None:
        raise RuntimeError("Test sessionmaker not initialized.")
    return _test_db_ctx
