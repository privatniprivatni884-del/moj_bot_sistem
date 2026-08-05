from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.scope_filter import (
    NON_BUSINESS_RESPONSE,
    FilterResult,
    _pre_filter,
    check_scope,
)


class TestFilterResult:
    def test_business_result_structure(self):
        result = FilterResult(is_business=True, source="llm_classifier", response_message="")
        assert result.is_business is True
        assert result.source == "llm_classifier"
        assert result.response_message == ""

    def test_non_business_result_structure(self):
        result = FilterResult(
            is_business=False, source="pre_filter", response_message=NON_BUSINESS_RESPONSE
        )
        assert result.is_business is False
        assert result.source == "pre_filter"
        assert result.response_message == NON_BUSINESS_RESPONSE


class TestPreFilter:
    @pytest.mark.parametrize(
        "message",
        [
            "how are you",
            "what's up",
            "zdravo",
            "ćao",
            "cao",
            "tell me a joke",
            "ispričaj vic",
            "do you have a girlfriend",
            "kako se zoveš",
            "what's the weather",
            "koji je danas datum",
            "asdf",
            "test",
            "123",
            "hello",
            "kako si",
            "what is your favorite movie",
            "koji ti je omiljeni film",
            "sing a song",
            "recite mi nešto zanimljivo",
        ],
    )
    def test_detects_non_business(self, message: str):
        result = _pre_filter(message)
        assert result is not None
        assert result.is_business is False
        assert result.source == "pre_filter"
        assert result.response_message == NON_BUSINESS_RESPONSE

    @pytest.mark.parametrize(
        "message",
        [
            "I want to book an appointment",
            "koliko košta šišanje",
            "da li radite subotom",
            "how much does a haircut cost",
            "can I schedule for tomorrow",
            "where is your salon located",
            "please contact me about the service",
            "šta radite od usluga",
            "imam pitanje o cenama",
            "do you have availability on Monday",
            "hvala na pomoći",
            "dobar dan, želeo bih da zakažem termin",
        ],
    )
    def test_lets_through_business(self, message: str):
        result = _pre_filter(message)
        assert result is None


class TestCheckScope:
    @patch("src.father.scope_filter.chat_completion")
    async def test_pre_filter_caught_returns_directly(self, mock_chat: AsyncMock):
        result = await check_scope("tell me a joke")
        assert result.is_business is False
        assert result.source == "pre_filter"
        mock_chat.assert_not_called()

    @patch("src.father.scope_filter.chat_completion")
    async def test_llm_classifier_business(self, mock_chat: AsyncMock):
        mock_chat.return_value = "BUSINESS"
        result = await check_scope("I want to book an appointment")
        assert result.is_business is True
        assert result.source == "llm_classifier"
        assert result.response_message == ""

    @patch("src.father.scope_filter.chat_completion")
    async def test_llm_classifier_non_business(self, mock_chat: AsyncMock):
        mock_chat.return_value = "NON_BUSINESS"
        result = await check_scope("what is the meaning of life")
        assert result.is_business is False
        assert result.source == "llm_classifier"
        assert result.response_message == NON_BUSINESS_RESPONSE

    @patch("src.father.scope_filter.chat_completion")
    async def test_llm_classifier_extra_whitespace_and_case(self, mock_chat: AsyncMock):
        mock_chat.return_value = "  business \n"
        result = await check_scope("can you cut my hair")
        assert result.is_business is True
        assert result.source == "llm_classifier"

    @patch("src.father.scope_filter.chat_completion")
    async def test_llm_classifier_partial_match(self, mock_chat: AsyncMock):
        mock_chat.return_value = "The message is BUSINESS related"
        result = await check_scope("I have a question about pricing")
        assert result.is_business is True
        assert result.source == "llm_classifier"
