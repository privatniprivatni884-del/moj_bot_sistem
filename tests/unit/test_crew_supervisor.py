from __future__ import annotations

import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.father.crew_supervisor import _crew_decision, run_supervisor_crew


class TestRunSupervisorCrew:
    @pytest.mark.asyncio
    async def test_returns_decision(self) -> None:
        db_cfg = MagicMock(spec=DatabaseConfig)
        stats = {"total_bots": 1, "total_appointments": 3}

        with (
            patch(
                "src.crews.father.crew_supervisor.save_decision",
                AsyncMock(return_value=1),
            ),
            patch(
                "src.crews.father.crew_supervisor._crew_decision",
                AsyncMock(return_value={"summary": "sve ok", "risk_level": "info"}),
            ),
        ):
            result = await run_supervisor_crew(db_cfg, "daily", stats)

        assert result["summary"] == "sve ok"
        assert result["risk_level"] == "info"

    @pytest.mark.asyncio
    async def test_saves_decision_with_type_and_id(self) -> None:
        db_cfg = MagicMock(spec=DatabaseConfig)
        with (
            patch(
                "src.crews.father.crew_supervisor.save_decision",
                AsyncMock(return_value=42),
            ) as mock_save,
            patch(
                "src.crews.father.crew_supervisor._crew_decision",
                AsyncMock(
                    return_value={"summary": "s", "risk_level": "info", "solution": {}}
                ),
            ),
        ):
            result = await run_supervisor_crew(db_cfg, "weekly", {"total_bots": 2})

        mock_save.assert_awaited_once()
        saved = mock_save.call_args.args[1]
        assert saved["decision_type"] == "supervisor_weekly"
        assert saved["summary"] == "s"
        assert result["id"] == 42

    @pytest.mark.asyncio
    async def test_forwards_db_cfg_and_stats(self) -> None:
        db_cfg = MagicMock(spec=DatabaseConfig)
        stats = {"total_bots": 5}
        with (
            patch(
                "src.crews.father.crew_supervisor.save_decision",
                AsyncMock(return_value=1),
            ),
            patch(
                "src.crews.father.crew_supervisor._crew_decision",
                AsyncMock(return_value={"summary": "s", "risk_level": "info"}),
            ) as mock_crew,
        ):
            await run_supervisor_crew(db_cfg, "monthly", stats)

        mock_crew.assert_awaited_once_with(db_cfg, "monthly", stats)


class TestCrewDecision:
    @pytest.mark.asyncio
    async def test_success_shape(self) -> None:
        crew = MagicMock()
        crew.kickoff.return_value = "izveštaj ok"
        crewai = MagicMock()
        crewai.Crew.return_value = crew

        with patch.dict(sys.modules, {"crewai": crewai}):
            decision = await _crew_decision(
                MagicMock(spec=DatabaseConfig), "daily", {"total_bots": 1}
            )

        assert decision["summary"] == "izveštaj ok"
        assert decision["risk_level"] == "info"
        assert decision["details"]["period"] == "daily"
        assert decision["details"]["source"] == "crewai"

    @pytest.mark.asyncio
    async def test_summary_coerced_to_str(self) -> None:
        crew = MagicMock()
        crew.kickoff.return_value = 123
        crewai = MagicMock()
        crewai.Crew.return_value = crew

        with patch.dict(sys.modules, {"crewai": crewai}):
            decision = await _crew_decision(
                MagicMock(spec=DatabaseConfig), "daily", {}
            )

        assert decision["summary"] == "123"

    @pytest.mark.asyncio
    async def test_graceful_failure_on_exception(self) -> None:
        crewai = MagicMock()
        crewai.Crew.side_effect = RuntimeError("no LLM key")

        with patch.dict(sys.modules, {"crewai": crewai}):
            decision = await _crew_decision(
                MagicMock(spec=DatabaseConfig), "daily", {}
            )

        assert decision["risk_level"] == "warning"
        assert "no LLM key" in decision["summary"]
        assert decision["details"]["error"] == "no LLM key"
