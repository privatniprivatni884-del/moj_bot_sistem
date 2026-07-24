from __future__ import annotations

from unittest.mock import MagicMock, patch


from src.father.client_crew import ClientCrew, ClientResponse
from src.father.scope_filter import FilterResult


class TestClientResponse:
    def test_dataclass_structure(self):
        resp = ClientResponse(
            reply_to_client="Test reply",
            action="ask_owner",
            internal_message="Test note",
            severity="info",
        )
        assert resp.reply_to_client == "Test reply"
        assert resp.action == "ask_owner"
        assert resp.internal_message == "Test note"
        assert resp.severity == "info"

    def test_default_values(self):
        resp = ClientResponse(
            reply_to_client="",
            action="nothing",
            internal_message="",
            severity="info",
        )
        assert resp.action == "nothing"


class TestClientCrew:
    @patch("src.father.client_crew.check_scope")
    async def test_non_business_message_returns_canned(self, mock_check_scope):
        mock_check_scope.return_value = FilterResult(
            is_business=False,
            source="pre_filter",
            response_message="Pitajte me samo poslovna pitanja.",
        )
        sm = MagicMock()
        crew = ClientCrew(sm, "test-bot")
        result = await crew.run("hello there")
        assert result.reply_to_client == "Pitajte me samo poslovna pitanja."
        assert result.action == "nothing"
        assert result.severity == "info"

    @patch("src.father.client_crew.chat_completion")
    @patch("src.father.client_crew.check_scope")
    async def test_business_message_calls_llm(self, mock_check_scope, mock_chat):
        mock_check_scope.return_value = FilterResult(
            is_business=True,
            source="pre_filter",
            response_message="",
        )
        mock_chat.return_value = '{"reply_to_client": "Naravno, mogu vam pomoći.", "action": "answer", "internal_message": "Client asked about pricing", "severity": "info"}'

        sm = MagicMock()
        crew = ClientCrew(sm, "test-bot")
        result = await crew.run("Koliko košta šišanje?")
        assert result.reply_to_client == "Naravno, mogu vam pomoći."
        assert result.action == "answer"
        assert result.severity == "info"
        mock_chat.assert_awaited_once()

    @patch("src.father.client_crew.chat_completion")
    @patch("src.father.client_crew.check_scope")
    async def test_parse_response_fallback_on_invalid_json(self, mock_check_scope, mock_chat):
        mock_check_scope.return_value = FilterResult(is_business=True, source="pre_filter", response_message="")
        mock_chat.return_value = "not json at all"

        sm = MagicMock()
        crew = ClientCrew(sm, "test-bot")
        result = await crew.run("hello")
        assert result.action == "ask_owner"
        assert "Hvala" in result.reply_to_client

    @patch("src.father.client_crew.save_question")
    @patch("src.father.client_crew.save_decision")
    @patch("src.father.client_crew.chat_completion")
    @patch("src.father.client_crew.check_scope")
    async def test_analyze_and_save_saves_decision_and_question(
        self, mock_check_scope, mock_chat, mock_save_decision, mock_save_question
    ):
        mock_check_scope.return_value = FilterResult(is_business=True, source="pre_filter", response_message="")
        mock_chat.return_value = '{"reply_to_client": "Pitajte vlasnika.", "action": "ask_owner", "internal_message": "Need owner input", "severity": "info"}'
        mock_save_decision.return_value = 1
        mock_save_question.return_value = 1

        sm = MagicMock()
        crew = ClientCrew(sm, "test-bot")
        result = await crew.analyze_and_save("Pitanje za vlasnika")
        assert result.action == "ask_owner"
        mock_save_decision.assert_awaited_once()
        mock_save_question.assert_awaited_once()
