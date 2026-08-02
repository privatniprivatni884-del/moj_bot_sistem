from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.father.crew_db import save_insight
from src.father.groq_client import chat_completion


@dataclass
class SupervisorRecommendation:
    category: str
    title: str
    description: str
    severity: str
    suggested_action: str


@dataclass
class DailyReport:
    date: str
    total_bots: int
    total_decisions: int
    total_filters: int
    recommendations: list[SupervisorRecommendation] = field(default_factory=list)


class SupervisorCrew:
    def __init__(self, sm: async_sessionmaker[AsyncSession], bot_id: str) -> None:
        self.sm = sm
        self.bot_id = bot_id

    async def run_daily_analysis(self) -> DailyReport:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        report = DailyReport(
            date=today,
            total_bots=0,
            total_decisions=0,
            total_filters=0,
        )

        recommendations = await self._generate_recommendations()
        report.recommendations = recommendations

        for rec in recommendations:
            await save_insight(
                self.sm,
                self.bot_id,
                f"{rec.title}: {rec.description}",
                insight_type="supervisor_analysis",
                severity=rec.severity,
                metadata_json=json.dumps(
                    {
                        "category": rec.category,
                        "suggested_action": rec.suggested_action,
                    }
                ),
            )

        return report

    async def _generate_recommendations(self) -> list[SupervisorRecommendation]:
        prompt = (
            "You are a supervisor for a Telegram bot system that uses AI to help small businesses. "
            "Generate 2-3 recommendations for improving the AI features. "
            "Return a JSON array of objects, each with:\n"
            '- "category": "filter_tuning", "decision_quality", or "general"\n'
            '- "title": short title in Serbian\n'
            '- "description": brief description in Serbian\n'
            '- "severity": "critical", "warning", or "info"\n'
            '- "suggested_action": what should be done in Serbian'
        )

        response = await chat_completion(
            system_prompt="You are a supervisor AI for a Telegram bot system.",
            user_message=prompt,
            temperature=0.3,
        )
        return self._parse_recommendations(response)

    def _parse_recommendations(self, response: str) -> list[SupervisorRecommendation]:
        json_match = re.search(r"\[.*\]", response, re.DOTALL)
        if not json_match:
            return []

        try:
            data = json.loads(json_match.group())
        except json.JSONDecodeError:
            return []

        recommendations = []
        for item in data:
            recommendations.append(
                SupervisorRecommendation(
                    category=item.get("category", "general"),
                    title=item.get("title", ""),
                    description=item.get("description", ""),
                    severity=item.get("severity", "info"),
                    suggested_action=item.get("suggested_action", ""),
                )
            )
        return recommendations
