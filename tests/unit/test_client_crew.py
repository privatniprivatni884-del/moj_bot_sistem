from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.client_crew import ClientCrew, ClientResponse


@pytest.fixture
def sm():
    return MagicMock()


@pytest.fixture
def crew(sm):
    return ClientCrew(sm=sm, bot_id="bot-123")


def _filter_result(*, is_business: bool, response_message: str = "", source: str = "pre_filter"):
    return MagicMock(is_business=is_business, response_message=response_message, source=source)


class TestRunNonBusiness:
    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    async def test_run_returns_early_when_not_business(self, mock_scope, crew):
        mock_scope.return_value = _filter_result(
            is_business=False,
            response_message="Nisam siguran da razumem.",
            source="pre_filter",
        )

        result = await crew.run("cao sta ima")

        assert isinstance(result, ClientResponse)
        assert result.action == "nothing"
        assert result.reply_to_client == "Nisam siguran da razumem."
        assert "Non-business message filtered" in result.internal_message
        assert result.severity == "info"


class TestRunHappyPath:
    @patch("src.father.client_crew.chat_completion", new_callable=AsyncMock)
    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    async def test_run_returns_client_response(self, mock_scope, mock_chat, crew):
        mock_scope.return_value = _filter_result(is_business=True)
        payload = {
            "reply_to_client": "Zdravo, hvala na poruci.",
            "action": "answer",
            "internal_message": "Odgovoreno direktno.",
            "severity": "info",
        }
        mock_chat.return_value = json.dumps(payload)

        result = await crew.run("Zelim da zakazem termin", client_telegram_id=42)

        assert isinstance(result, ClientResponse)
        assert result.reply_to_client == "Zdravo, hvala na poruci."
        assert result.action == "answer"
        assert result.internal_message == "Odgovoreno direktno."
        assert result.severity == "info"
        mock_chat.assert_awaited_once()


class TestRunInvalidJson:
    @patch("src.father.client_crew.chat_completion", new_callable=AsyncMock)
    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    async def test_run_returns_fallback_on_invalid_json(self, mock_scope, mock_chat, crew):
        mock_scope.return_value = _filter_result(is_business=True)
        mock_chat.return_value = "totally not json"

        result = await crew.run("poruka")

        assert isinstance(result, ClientResponse)
        assert result.action == "ask_owner"
        assert "Could not parse" in result.internal_message


class TestBuildPrompt:
    def test_contains_client_message(self, crew):
        prompt = crew._build_prompt("Zelim da zakazem sutra")
        assert "Zelim da zakazem sutra" in prompt
        assert "JSON" in prompt


class TestParseResponse:
    def test_valid_json_object(self, crew):
        data = {
            "reply_to_client": "Odgovor",
            "action": "ask_owner",
            "internal_message": "Pitanje za vlasnika",
            "severity": "warning",
        }
        result = crew._parse_response(json.dumps(data))

        assert isinstance(result, ClientResponse)
        assert result.reply_to_client == "Odgovor"
        assert result.action == "ask_owner"
        assert result.internal_message == "Pitanje za vlasnika"
        assert result.severity == "warning"

    def test_no_json_returns_fallback(self, crew):
        result = crew._parse_response("plain text only")
        assert isinstance(result, ClientResponse)
        assert result.action == "ask_owner"
        assert "Could not parse" in result.internal_message

    def test_invalid_json_returns_fallback(self, crew):
        result = crew._parse_response("{not valid json,,,}")
        assert isinstance(result, ClientResponse)
        assert result.action == "ask_owner"

    def test_defaults_for_missing_fields(self, crew):
        data = {"action": "answer"}
        result = crew._parse_response(json.dumps(data))
        assert result.action == "answer"
        assert result.reply_to_client == "Hvala na poruci."
        assert result.internal_message == ""
        assert result.severity == "info"


class TestAnalyzeAndSave:
    @patch("src.father.client_crew.save_question", new_callable=AsyncMock)
    @patch("src.father.client_crew.save_decision", new_callable=AsyncMock)
    @patch("src.father.client_crew.chat_completion", new_callable=AsyncMock)
    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    async def test_saves_decision_and_question_when_ask_owner(
        self, mock_scope, mock_chat, mock_save_decision, mock_save_question, crew, sm
    ):
        mock_scope.return_value = _filter_result(is_business=True)
        mock_chat.return_value = json.dumps(
            {
                "reply_to_client": "Pitanje",
                "action": "ask_owner",
                "internal_message": "Treba vlasnika",
                "severity": "warning",
            }
        )

        result = await crew.analyze_and_save("poruka", client_telegram_id=42)

        assert isinstance(result, ClientResponse)
        assert result.action == "ask_owner"
        mock_save_decision.assert_awaited_once_with(
            sm, "bot-123", "ask_owner", "Treba vlasnika", target="client", severity="warning"
        )
        mock_save_question.assert_awaited_once_with(
            sm, "bot-123", target="owner", question="Pitanje"
        )

    @patch("src.father.client_crew.save_question", new_callable=AsyncMock)
    @patch("src.father.client_crew.save_decision", new_callable=AsyncMock)
    @patch("src.father.client_crew.chat_completion", new_callable=AsyncMock)
    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    async def test_does_not_save_question_when_not_ask_owner(
        self, mock_scope, mock_chat, mock_save_decision, mock_save_question, crew, sm
    ):
        mock_scope.return_value = _filter_result(is_business=True)
        mock_chat.return_value = json.dumps(
            {
                "reply_to_client": "Odgovor",
                "action": "answer",
                "internal_message": "Direktno odgovoreno",
                "severity": "info",
            }
        )

        await crew.analyze_and_save("poruka")

        mock_save_decision.assert_awaited_once()
        mock_save_question.assert_not_awaited()
