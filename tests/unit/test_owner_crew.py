from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.owner_crew import OwnerCrew, OwnerInsight


@pytest.fixture
def sm():
    return MagicMock()


@pytest.fixture
def crew(sm):
    return OwnerCrew(
        sm=sm,
        bot_id="bot-123",
        owner_telegram_id=999,
        template="frizer",
    )


class TestOwnerCrewRun:
    @patch("src.father.owner_crew.save_decision", new_callable=AsyncMock)
    @patch("src.father.owner_crew.chat_completion", new_callable=AsyncMock)
    async def test_run_happy_path(self, mock_chat, mock_save, crew, sm):
        payload = [
            {
                "action": "alert",
                "message": "Nema usluga",
                "target": "owner",
                "severity": "critical",
            },
            {
                "action": "suggest_reminder",
                "message": "Podseti vlasnika",
                "target": "",
                "severity": "info",
            },
        ]
        mock_chat.return_value = json.dumps(payload)

        result = await crew.run()

        assert len(result) == 2
        assert isinstance(result[0], OwnerInsight)
        assert result[0].action == "alert"
        assert result[0].severity == "critical"
        assert result[1].action == "suggest_reminder"
        assert mock_save.await_count == 2
        mock_save.assert_any_await(
            sm, "bot-123", "alert", "Nema usluga", "owner", "critical"
        )
        mock_save.assert_any_await(
            sm, "bot-123", "suggest_reminder", "Podseti vlasnika", "", "info"
        )

    @patch("src.father.owner_crew.save_decision", new_callable=AsyncMock)
    @patch("src.father.owner_crew.chat_completion", new_callable=AsyncMock)
    async def test_run_invalid_json_returns_empty(self, mock_chat, mock_save, crew):
        mock_chat.return_value = "not json at all"

        result = await crew.run()

        assert result == []
        mock_save.assert_not_awaited()


class TestBuildPrompt:
    def test_contains_template_bot_id_owner_id(self, crew):
        prompt = crew._build_prompt()

        assert "frizer" in prompt
        assert "bot-123" in prompt
        assert "999" in prompt


class TestParseResponse:
    def test_valid_json_array(self, crew):
        data = [
            {"action": "alert", "message": "msg1", "target": "owner", "severity": "critical"},
            {"action": "nothing", "message": "msg2", "target": "", "severity": "info"},
        ]
        result = crew._parse_response(json.dumps(data))

        assert len(result) == 2
        assert result[0].action == "alert"
        assert result[0].message == "msg1"
        assert result[0].target == "owner"
        assert result[0].severity == "critical"
        assert result[1].action == "nothing"

    def test_no_json_returns_empty(self, crew):
        result = crew._parse_response("just plain text without json")
        assert result == []

    def test_invalid_json_returns_empty(self, crew):
        result = crew._parse_response("[not valid json,}")
        assert result == []

    def test_defaults_for_missing_fields(self, crew):
        data = [{"action": "ask_owner"}]
        result = crew._parse_response(json.dumps(data))

        assert len(result) == 1
        assert result[0].action == "ask_owner"
        assert result[0].message == ""
        assert result[0].target == ""
        assert result[0].severity == "info"
