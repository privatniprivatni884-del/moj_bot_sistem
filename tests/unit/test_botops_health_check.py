# tests/unit/test_botops_health_check.py
from unittest.mock import AsyncMock, patch

import pytest

from src.father.botops.health_check import HealthChecker
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier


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
    ]


@pytest.mark.asyncio
async def test_health_checker(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)

    # Mock the chat_completion method to return success
    with patch.object(router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
        mock_chat.return_value = ("pong", {"tokens_in": 1, "tokens_out": 1})

        checker = HealthChecker(router, interval_seconds=1)
        await checker._check_all_models()

        assert model_chain[0]._healthy is True
        assert model_chain[0]._last_health_check > 0
        mock_chat.assert_called_once()
