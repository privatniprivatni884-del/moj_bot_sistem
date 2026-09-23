"""Tests for kb_retry module."""

import asyncio
from datetime import timedelta

import pytest

from src.father.selfimprove.kb_retry import classify_error, next_retry_delta, should_retry


def test_classify_error_transient():
    assert classify_error(TimeoutError()) == "transient"
    assert classify_error(ConnectionError()) == "transient"
    assert classify_error(asyncio.TimeoutError()) == "transient"


def test_classify_error_permanent():
    assert classify_error(ValueError("validation")) == "permanent"
    assert classify_error(KeyError("missing")) == "permanent"
    assert classify_error(TypeError("bad type")) == "permanent"


def test_should_retry_transient():
    assert should_retry("transient", 1, 3) is True
    assert should_retry("transient", 2, 3) is True
    assert should_retry("transient", 3, 3) is False


def test_should_retry_permanent():
    assert should_retry("permanent", 1, 3) is False
    assert should_retry("permanent", 2, 3) is False


def test_next_retry_delta():
    assert next_retry_delta(1, base_hours=1) == timedelta(hours=1)
    assert next_retry_delta(2, base_hours=1) == timedelta(hours=2)
    assert next_retry_delta(3, base_hours=1) == timedelta(hours=4)
    assert next_retry_delta(4, base_hours=1) == timedelta(hours=8)
    # With max retry hours cap
    assert next_retry_delta(10, base_hours=1, max_hours=24) == timedelta(hours=24)


def test_classify_asyncpg_timeout():
    """Test asyncpg timeout errors are classified as transient if available."""
    try:
        import asyncpg
        # asyncpg uses IdleSessionTimeoutError, TransactionTimeoutError, etc.
        assert classify_error(asyncpg.IdleSessionTimeoutError()) == "transient"
        assert classify_error(asyncpg.TransactionTimeoutError()) == "transient"
    except ImportError:
        pytest.skip("asyncpg not installed")
