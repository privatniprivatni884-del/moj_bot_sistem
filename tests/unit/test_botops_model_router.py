# tests/unit/test_botops_model_router.py
from unittest.mock import AsyncMock, patch

import pytest

from src.father.botops.model_router import (
    ModelEndpoint,
    ModelRouter,
    ModelTier,
    UsageTracker,
)


def test_model_endpoint_creation():
    from src.father.botops.model_router import ModelEndpoint, ModelTier
    endpoint = ModelEndpoint(
        name="test-model",
        tier=ModelTier.FREE_FAST,
        provider="groq",
        model_id="llama-3.1-8b-instant",
        api_base="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        daily_limit=14400,
        rpm_limit=30,
        free=True
    )
    assert endpoint.name == "test-model"
    assert endpoint.tier == ModelTier.FREE_FAST
    assert endpoint.free is True


def test_usage_tracker():
    tracker = UsageTracker()
    tracker.record_request("model1", "key1", tokens_in=100, tokens_out=50)
    usage = tracker.get_usage("model1", "key1")
    assert usage["count"] == 1
    assert usage["tokens_in"] == 100
    assert usage["tokens_out"] == 50


@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1
        ),
        ModelEndpoint(
            name="test-openrouter",
            tier=ModelTier.FREE_FAST,
            provider="openrouter",
            model_id="google/gemma-2-9b-it:free",
            api_base="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            daily_limit=1000,
            rpm_limit=20,
            free=True,
            priority=2
        ),
    ]


def test_model_router_selects_first_available(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)
    model = router.get_available_model()
    assert model.name == "test-groq"
    assert model.tier == ModelTier.FREE_FAST


@pytest.mark.asyncio
async def test_chat_completion_groq(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)

    with patch("groq.AsyncGroq") as mock_groq:
        mock_client = AsyncMock()
        mock_groq.return_value = mock_client
        mock_response = AsyncMock()
        mock_response.choices = [AsyncMock(message=AsyncMock(content="test response"))]
        mock_response.usage = AsyncMock(prompt_tokens=10, completion_tokens=5)
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        content, usage = await router.chat_completion(
            system_prompt="test", user_message="hello", model=model_chain[0]
        )

        assert content == "test response"
        assert usage["tokens_in"] == 10
        assert usage["tokens_out"] == 5


@pytest.mark.asyncio
async def test_chat_completion_no_cost_crash(model_chain):
    """Test chat_completion doesn't crash when db_cfg is None (cost logging is skipped)."""
    router = ModelRouter(model_chain=model_chain, db_cfg=None)

    with patch("groq.AsyncGroq") as mock_groq:
        mock_client = AsyncMock()
        mock_groq.return_value = mock_client
        mock_response = AsyncMock()
        mock_response.choices = [AsyncMock(message=AsyncMock(content="test response"))]
        mock_response.usage = AsyncMock(prompt_tokens=10, completion_tokens=5)
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        content, usage = await router.chat_completion(
            system_prompt="test", user_message="hello", model=model_chain[0]
        )

        assert content == "test response"
        assert usage["tokens_in"] == 10
        assert usage["tokens_out"] == 5
