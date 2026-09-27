from __future__ import annotations

import pytest

from src.father.observability.retry import (
    POLICIES,
    RetryExhausted,
    RetryPolicy,
    classify_error,
    get_policy,
    with_retry,
)


def test_policies_defined_per_component():
    assert set(POLICIES) == {"kb", "llm", "db", "http", "eval_gate"}
    assert isinstance(get_policy("llm"), RetryPolicy)
    assert POLICIES["llm"].max_retries == 5
    assert POLICIES["llm"].timeout == 30.0
    assert POLICIES["kb"].max_delay >= 24 * 3600


def test_classify_transient():
    assert classify_error(TimeoutError()) == "transient"
    assert classify_error(ConnectionError()) == "transient"


def test_classify_permanent():
    assert classify_error(ValueError("bad")) == "permanent"
    assert classify_error(TypeError("t")) == "permanent"


@pytest.mark.asyncio
async def test_with_retry_succeeds_immediately():
    calls = []

    async def factory():
        calls.append(1)
        return "ok"

    result = await with_retry(factory, component="db")
    assert result == "ok"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_with_retry_transient_then_success():
    calls = []

    async def factory():
        calls.append(1)
        if len(calls) < 3:
            raise TimeoutError("transient")
        return "ok"

    result = await with_retry(factory, component="db")
    assert result == "ok"
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_with_retry_exhausts_on_persistent_transient():
    async def factory():
        raise ConnectionError("always")

    with pytest.raises(RetryExhausted):
        await with_retry(factory, component="db")


@pytest.mark.asyncio
async def test_with_retry_raises_immediately_on_permanent():
    async def factory():
        raise ValueError("permanent")

    with pytest.raises(RetryExhausted) as ei:
        await with_retry(factory, component="db")
    assert "permanent" in str(ei.value).lower()
