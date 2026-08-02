from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.father.crew_db import save_decision, save_question
from src.father.groq_client import chat_completion
from src.father.scope_filter import check_scope


@dataclass
class ClientResponse:
    reply_to_client: str
    action: str
    internal_message: str
    severity: str


class ClientCrew:
    def __init__(self, sm: async_sessionmaker[AsyncSession], bot_id: str):
        self.sm = sm
        self.bot_id = bot_id

    async def run(
        self, client_message: str, client_telegram_id: int | None = None
    ) -> ClientResponse:
        filter_result = await check_scope(client_message)
        if not filter_result.is_business:
            return ClientResponse(
                reply_to_client=filter_result.response_message,
                action="nothing",
                internal_message=f"Non-business message filtered: {filter_result.source}",
                severity="info",
            )

        response = await chat_completion(
            system_prompt=(
                "You are a business assistant for a small service business. "
                "Analyze the client's message and respond appropriately."
            ),
            user_message=self._build_prompt(client_message),
            temperature=0.1,
        )

        return self._parse_response(response)

    def _build_prompt(self, client_message: str) -> str:
        return f'''Client message: "{client_message}"

Analyze this business inquiry and return a JSON object with:
- "reply_to_client": your response in Serbian, helpful and professional
- "action": one of "ask_owner" (if you need the owner's input), "suggest_reminder" (if it's a reminder-type request), "answer" (if you can answer directly), "nothing" (if no action needed)
- "internal_message": brief note on what was decided
- "severity": "critical", "warning", or "info"

Return ONLY valid JSON, no other text.'''

    def _parse_response(self, response: str) -> ClientResponse:
        json_match = re.search(r"\{.*\}", response, re.DOTALL)
        if not json_match:
            return ClientResponse(
                reply_to_client="Hvala na poruci. Proslediću je vlasniku.",
                action="ask_owner",
                internal_message="Could not parse LLM response",
                severity="info",
            )

        try:
            data = json.loads(json_match.group())
        except json.JSONDecodeError:
            return ClientResponse(
                reply_to_client="Hvala na poruci. Proslediću je vlasniku.",
                action="ask_owner",
                internal_message="Could not parse LLM response",
                severity="info",
            )

        return ClientResponse(
            reply_to_client=data.get("reply_to_client", "Hvala na poruci."),
            action=data.get("action", "nothing"),
            internal_message=data.get("internal_message", ""),
            severity=data.get("severity", "info"),
        )

    async def analyze_and_save(
        self, client_message: str, client_telegram_id: int | None = None
    ) -> ClientResponse:
        response = await self.run(client_message, client_telegram_id)

        await save_decision(
            self.sm,
            self.bot_id,
            response.action,
            response.internal_message,
            target="client",
            severity=response.severity,
        )

        if response.action == "ask_owner":
            await save_question(
                self.sm,
                self.bot_id,
                target="owner",
                question=response.reply_to_client,
            )

        return response
