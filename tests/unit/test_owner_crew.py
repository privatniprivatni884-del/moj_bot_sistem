from __future__ import annotations

from unittest.mock import AsyncMock, patch


from src.father.owner_crew import OwnerCrew, OwnerInsight


class TestParseResponse:
    def test_valid_json_returns_insights(self) -> None:
        crew = OwnerCrew.__new__(OwnerCrew)  # type: ignore[no-untyped-call]
        response = (
            '[{"action": "alert", "message": "Nema konfigurisanih usluga", '
            '"target": "", "severity": "critical"}, '
            '{"action": "ask_owner", "message": "Da li zelite da dodate radno vreme?", '
            '"target": "owner", "severity": "warning"}]'
        )
        result = crew._parse_response(response)
        assert len(result) == 2
        assert result[0] == OwnerInsight(
            action="alert",
            message="Nema konfigurisanih usluga",
            target="",
            severity="critical",
        )
        assert result[1] == OwnerInsight(
            action="ask_owner",
            message="Da li zelite da dodate radno vreme?",
            target="owner",
            severity="warning",
        )

    def test_invalid_text_returns_empty_list(self) -> None:
        crew = OwnerCrew.__new__(OwnerCrew)
        result = crew._parse_response("Ovo nije JSON.")
        assert result == []

    def test_empty_response_returns_empty_list(self) -> None:
        crew = OwnerCrew.__new__(OwnerCrew)
        result = crew._parse_response("")
        assert result == []

    def test_malformed_json_returns_empty_list(self) -> None:
        crew = OwnerCrew.__new__(OwnerCrew)
        result = crew._parse_response("[{invalid}")
        assert result == []


class TestBuildPrompt:
    def test_returns_string_with_bot_id_and_template(self) -> None:
        crew = OwnerCrew.__new__(OwnerCrew)
        crew.bot_id = "test_bot_123"
        crew.template = "salon"
        crew.owner_telegram_id = 456

        prompt = crew._build_prompt()

        assert "test_bot_123" in prompt
        assert "salon" in prompt
        assert "456" in prompt
        assert prompt.startswith("\n")


class TestRun:
    @patch("src.father.owner_crew.chat_completion")
    async def test_calls_save_decision_for_each_insight(
        self, mock_chat: AsyncMock
    ) -> None:
        mock_chat.return_value = (
            '[{"action": "alert", "message": "Test", "target": "", "severity": "critical"}]'
        )

        sm = AsyncMock()
        crew = OwnerCrew(
            sm=sm,
            bot_id="bot1",
            owner_telegram_id=123,
            template="salon",
        )

        with patch("src.father.owner_crew.save_decision", new_callable=AsyncMock) as mock_save:
            insights = await crew.run()

        assert len(insights) == 1
        assert insights[0].action == "alert"
        mock_save.assert_awaited_once_with(
            sm, "bot1", "alert", "Test", "", "critical"
        )

    @patch("src.father.owner_crew.chat_completion")
    async def test_empty_response_no_save_calls(
        self, mock_chat: AsyncMock
    ) -> None:
        mock_chat.return_value = ""

        crew = OwnerCrew(
            sm=AsyncMock(),
            bot_id="bot1",
            owner_telegram_id=123,
            template="salon",
        )

        with patch("src.father.owner_crew.save_decision", new_callable=AsyncMock) as mock_save:
            insights = await crew.run()

        assert insights == []
        mock_save.assert_not_called()

    @patch("src.father.owner_crew.chat_completion")
    async def test_passes_temperature_and_system_prompt(
        self, mock_chat: AsyncMock
    ) -> None:
        mock_chat.return_value = "[]"

        crew = OwnerCrew(
            sm=AsyncMock(),
            bot_id="bot1",
            owner_telegram_id=123,
            template="salon",
        )

        with patch("src.father.owner_crew.save_decision", new_callable=AsyncMock):
            await crew.run()

        mock_chat.assert_awaited_once()
        _call_kwargs = mock_chat.call_args.kwargs
        assert _call_kwargs["temperature"] == 0.1
        assert "business analyst" in _call_kwargs["system_prompt"]
