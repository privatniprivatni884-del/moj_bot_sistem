from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.groq_client import chat_completion, get_groq_client
from src.father.observability.circuit_breaker import CircuitBreaker, CircuitBreakerConfig


class TestGetGroqClient:
    def test_raises_value_error_when_key_missing(self):
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(ValueError, match="GROQ_API_KEY environment variable is not set"):
                get_groq_client()


class TestChatCompletion:
    @patch("src.father.groq_client.get_groq_client")
    async def test_returns_empty_string_on_empty_response(self, mock_get_client):
        mock_client = AsyncMock()
        mock_choice = MagicMock()
        mock_choice.message.content = ""
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        result = await chat_completion(
            system_prompt="You are a test assistant.",
            user_message="Say nothing.",
        )

        assert result == ""

    @patch("src.father.groq_client.get_groq_client")
    async def test_chat_completion_uses_circuit_breaker_open_blocks(self, mock_get_client):
        from src.father.groq_client import chat_completion
        cb = CircuitBreaker("llm", CircuitBreakerConfig(rejection_threshold=0.0, window_size=1))
        with pytest.raises(Exception):  # CircuitOpenError or RetryExhausted
            await chat_completion("sys", "user", circuit=cb)
