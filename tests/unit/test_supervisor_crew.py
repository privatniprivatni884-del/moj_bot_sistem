from __future__ import annotations

from unittest.mock import AsyncMock, patch

from src.father.supervisor_crew import DailyReport, SupervisorCrew, SupervisorRecommendation


class TestSupervisorRecommendation:
    def test_dataclass_fields(self) -> None:
        rec = SupervisorRecommendation(
            category="filter_tuning",
            title="Podesi filtere",
            description="Filteri propustaju previse",
            severity="warning",
            suggested_action="Pregledaj filtere",
        )
        assert rec.category == "filter_tuning"
        assert rec.title == "Podesi filtere"
        assert rec.description == "Filteri propustaju previse"
        assert rec.severity == "warning"
        assert rec.suggested_action == "Pregledaj filtere"


class TestDailyReport:
    def test_without_recommendations(self) -> None:
        report = DailyReport(date="2025-01-01", total_bots=5, total_decisions=10, total_filters=3)
        assert report.date == "2025-01-01"
        assert report.total_bots == 5
        assert report.total_decisions == 10
        assert report.total_filters == 3
        assert report.recommendations == []

    def test_with_recommendations(self) -> None:
        rec = SupervisorRecommendation(
            category="general",
            title="Test",
            description="Test desc",
            severity="info",
            suggested_action="Do something",
        )
        report = DailyReport(
            date="2025-01-01",
            total_bots=1,
            total_decisions=2,
            total_filters=3,
            recommendations=[rec],
        )
        assert len(report.recommendations) == 1
        assert report.recommendations[0] == rec


class TestParseRecommendations:
    def test_valid_json_array(self) -> None:
        crew = SupervisorCrew.__new__(SupervisorCrew)
        response = (
            '[{"category": "filter_tuning", "title": "Podesi filtere", '
            '"description": "Filteri propustaju previse", '
            '"severity": "warning", "suggested_action": "Pregledaj filtere"}, '
            '{"category": "general", "title": "Dodaj opcije", '
            '"description": "Korisnici zele vise opcija", '
            '"severity": "info", "suggested_action": "Dodaj opcije"}]'
        )
        result = crew._parse_recommendations(response)
        assert len(result) == 2
        assert result[0] == SupervisorRecommendation(
            category="filter_tuning",
            title="Podesi filtere",
            description="Filteri propustaju previse",
            severity="warning",
            suggested_action="Pregledaj filtere",
        )
        assert result[1] == SupervisorRecommendation(
            category="general",
            title="Dodaj opcije",
            description="Korisnici zele vise opcija",
            severity="info",
            suggested_action="Dodaj opcije",
        )

    def test_invalid_text_returns_empty_list(self) -> None:
        crew = SupervisorCrew.__new__(SupervisorCrew)
        result = crew._parse_recommendations("Ovo nije JSON.")
        assert result == []

    def test_empty_response_returns_empty_list(self) -> None:
        crew = SupervisorCrew.__new__(SupervisorCrew)
        result = crew._parse_recommendations("")
        assert result == []

    def test_malformed_json_returns_empty_list(self) -> None:
        crew = SupervisorCrew.__new__(SupervisorCrew)
        result = crew._parse_recommendations("[{invalid}")
        assert result == []

    def test_non_array_json_returns_empty_list(self) -> None:
        crew = SupervisorCrew.__new__(SupervisorCrew)
        result = crew._parse_recommendations('{"key": "value"}')
        assert result == []


class TestRunDailyAnalysis:
    @patch("src.father.supervisor_crew.chat_completion")
    async def test_returns_daily_report(self, mock_chat: AsyncMock) -> None:
        mock_chat.return_value = (
            '[{"category": "filter_tuning", "title": "Podesi filtere", '
            '"description": "Filteri propustaju previse", '
            '"severity": "warning", "suggested_action": "Pregledaj filtere"}]'
        )

        sm = AsyncMock()
        crew = SupervisorCrew(sm=sm, bot_id="bot1")

        with patch("src.father.supervisor_crew.save_insight", new_callable=AsyncMock) as mock_save:
            report = await crew.run_daily_analysis()

        assert isinstance(report, DailyReport)
        assert report.date is not None
        assert len(report.recommendations) == 1
        assert report.recommendations[0].title == "Podesi filtere"

        mock_save.assert_awaited_once_with(
            sm,
            "bot1",
            "Podesi filtere: Filteri propustaju previse",
            insight_type="supervisor_analysis",
            severity="warning",
            metadata_json='{"category": "filter_tuning", "suggested_action": "Pregledaj filtere"}',
        )

    @patch("src.father.supervisor_crew.chat_completion")
    async def test_empty_response_no_save_calls(self, mock_chat: AsyncMock) -> None:
        mock_chat.return_value = ""

        crew = SupervisorCrew(sm=AsyncMock(), bot_id="bot1")

        with patch("src.father.supervisor_crew.save_insight", new_callable=AsyncMock) as mock_save:
            report = await crew.run_daily_analysis()

        assert report.recommendations == []
        mock_save.assert_not_called()

    @patch("src.father.supervisor_crew.chat_completion")
    async def test_passes_temperature_and_system_prompt(self, mock_chat: AsyncMock) -> None:
        mock_chat.return_value = "[]"

        crew = SupervisorCrew(sm=AsyncMock(), bot_id="bot1")

        with patch("src.father.supervisor_crew.save_insight", new_callable=AsyncMock):
            await crew.run_daily_analysis()

        mock_chat.assert_awaited_once()
        call_kwargs = mock_chat.call_args.kwargs
        assert call_kwargs["temperature"] == 0.3
        assert "supervisor AI" in call_kwargs["system_prompt"]
