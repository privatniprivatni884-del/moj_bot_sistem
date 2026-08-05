from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.father.crew_db import save_decision
from src.father.groq_client import chat_completion


@dataclass
class OwnerInsight:
    action: str
    message: str
    target: str
    severity: str


class OwnerCrew:
    def __init__(
        self,
        sm: async_sessionmaker[AsyncSession],
        bot_id: str,
        owner_telegram_id: int,
        template: str,
    ) -> None:
        self.sm = sm
        self.bot_id = bot_id
        self.owner_telegram_id = owner_telegram_id
        self.template = template

    async def run(self) -> list[OwnerInsight]:
        prompt = self._build_prompt()
        response = await chat_completion(
            system_prompt="You are a business analyst for small service businesses. Analyze the owner's data and return insights in JSON format.",
            user_message=prompt,
            temperature=0.1,
        )
        insights = self._parse_response(response)
        for insight in insights:
            await save_decision(
                self.sm,
                self.bot_id,
                insight.action,
                insight.message,
                insight.target,
                insight.severity,
            )
        return insights

    def _build_prompt(self) -> str:
        return f"""
Business type: {self.template}
Bot ID: {self.bot_id}
Owner telegram ID: {self.owner_telegram_id}

Analyze this business and return insights as a JSON array of objects.
Each object must have:
- "action": one of "alert", "ask_owner", "suggest_reminder", "nothing"
- "message": description in Serbian
- "target": "owner" if asking the owner, "" otherwise
- "severity": "critical", "warning", or "info"

Consider:
1. Does the owner have services configured?
2. Is the business template complete?
3. Any obvious gaps?

Return ONLY valid JSON array, no other text.
"""

    def _parse_response(self, response: str) -> list[OwnerInsight]:
        json_match = re.search(r"\[.*\]", response, re.DOTALL)
        if not json_match:
            return []

        try:
            data = json.loads(json_match.group())
        except json.JSONDecodeError:
            return []

        insights = []
        for item in data:
            insights.append(
                OwnerInsight(
                    action=item.get("action", "nothing"),
                    message=item.get("message", ""),
                    target=item.get("target", ""),
                    severity=item.get("severity", "info"),
                )
            )
        return insights
