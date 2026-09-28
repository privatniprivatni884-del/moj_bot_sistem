"""Shared test utilities for integration tests."""

from src.database import get_sessionmaker as real_get_sessionmaker

REAL_GET_SESSIONMAKER = real_get_sessionmaker

_test_db_ctx = None


def _mock_get_sessionmaker(_cfg):
    """Mock get_sessionmaker that returns the test sessionmaker."""
    global _test_db_ctx
    if _test_db_ctx is None:
        raise RuntimeError("Test sessionmaker not initialized.")
    return _test_db_ctx
