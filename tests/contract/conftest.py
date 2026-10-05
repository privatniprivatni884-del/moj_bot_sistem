"""Contract test configuration - simplified mocking."""

from unittest.mock import AsyncMock, MagicMock

import pytest

# Simple mocking without real DB for contract tests
# These tests verify API contracts, not database behavior


@pytest.fixture
def mock_session():
    """Create a mock async session."""
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none = MagicMock(return_value=None)
    mock_result.scalar_one = MagicMock(return_value=10)
    mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)
    return mock_session


@pytest.fixture
def mock_sessionmaker(mock_session):
    """Create a mock sessionmaker."""
    mock_sm = MagicMock()
    mock_sm.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    return mock_sm
