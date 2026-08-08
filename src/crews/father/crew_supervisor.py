from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.crews.father.db import save_decision

logger = logging.getLogger(__name__)


async def run_supervisor_crew(
    db_cfg: DatabaseConfig, period: str, stats: dict
) -> dict:
    decision = await _crew_decision(db_cfg, period, stats)
    decision_id = await save_decision(
        db_cfg, {**decision, "decision_type": f"supervisor_{period}"}
    )
    decision["id"] = decision_id
    return decision


async def _crew_decision(
    db_cfg: DatabaseConfig, period: str, stats: dict
) -> dict:
    try:
        from crewai import Agent, Crew, Task

        strategist = Agent(
            role="Strateg",
            goal="Analiziraj agregirane podatke sistema i predloži akcije",
            backstory="Sistemski strateg koji sagledava celo okruženje botova.",
            allow_delegation=False,
        )
        safety = Agent(
            role="Safety Gate",
            goal="Proveri da predlozi ne nose rizik",
            backstory="Sigurnosni revizor koji blokira rizične predloge.",
            allow_delegation=False,
        )
        analysis = Task(
            description=f"Analiziraj period '{period}' sa podacima: {stats}",
            expected_output="Kratak sažetak i rizik (info/warning/critical)",
            agent=strategist,
        )
        review = Task(
            description="Proveri predlog na rizik i vrati finalnu odluku",
            expected_output="Odluka: odobreno ili odbijeno",
            agent=safety,
        )
        crew = Crew(agents=[strategist, safety], tasks=[analysis, review], verbose=False)
        result = crew.kickoff()
        return {
            "summary": str(result) or "Supervisor analiza bez konkretnog izveštaja",
            "risk_level": "info",
            "details": {"period": period, "source": "crewai"},
            "solution": {},
        }
    except Exception as exc:
        logger.exception("CrewAI execution failed for %s: %s", period, exc)
        return {
            "summary": f"CrewAI analiza nije uspela: {exc}",
            "risk_level": "warning",
            "details": {"period": period, "source": "crewai", "error": str(exc)},
            "solution": {},
        }
