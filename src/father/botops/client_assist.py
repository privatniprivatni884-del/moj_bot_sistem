# src/father/botops/client_assist.py
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class ClientStep:
    order: int
    text: str
    action_button: Optional[dict] = None  # {label, action, payload}
    auto_fix: bool = False


@dataclass
class ClientAssistResponse:
    steps: List[ClientStep]
    escalation_path: str
    session_id: str


class ClientAssist:
    """Client Assist - helps clients (bot owners) with step-by-step guidance."""

    def __init__(self, model_router: Any, config: dict):
        self.router = model_router
        self.config = config
        self.max_steps = config.get("max_steps_per_question", 5)
        self.auto_fix_actions = config.get("auto_fix_actions", [])

    async def process_question(
        self,
        client_id: str,
        bot_id: str,
        question: str,
        context: dict = None,
    ) -> 'ClientAssistResponse':
        """Process client question, return guided steps."""
        context = context or {}

        system_prompt = self._build_system_prompt()
        user_message = self._build_user_message(client_id, bot_id, question, context)

        raw_response, _ = await self.router.chat_completion(
            system_prompt=system_prompt,
            user_message=user_message,
            temperature=0.1,
            agent_role="client_assist",
        )

        parsed = self._parse_response(raw_response)
        return self._build_response(parsed)

    def _build_system_prompt(self) -> str:
        auto_fix_list = ", ".join(self.auto_fix_actions) if self.auto_fix_actions else "none"
        return f"""Ti si Client Assist - pomažeš vlasnicima salona da upravljaju svojim botovima.

Tvoj zadatak:
1. Analiziraj pitanje klijenta
2. Generiši korak-po-korak vodič SA dugmićima za auto-fix
3. Vrati JSON sa strukturiraním koracima

Format odgovora (JSON):
{{
    "steps": [
        {{
            "order": 1,
            "text": "Opis koraka",
            "action_button": {{"label": "Dugme", "action": "akcija", "payload": {{}}}},
            "auto_fix": false
        }}
    ],
    "escalation_path": "Ako ne uspete, kontaktirajte podršku: /support"
}}

Pravila:
- Maksimalno {self.max_steps} koraka
- Za akcije koje može sistem da uradi automatski (auto_fix): postavi auto_fix=true
- Dozvoljene auto_fix akcije: {auto_fix_list}
- Za navigacijske akcije (gde je dugme) postavi action_button
- Ako ne znaš odgovor, vrati prazan niz koraka i escalation_path
- Uvek vraćaj VAŽAN JSON bez dodatnog teksta"""

    def _build_user_message(self, client_id: str, bot_id: str, question: str, context: dict) -> str:
        ctx_str = json.dumps(context, ensure_ascii=False) if context else "{}"
        return f"""Klijent: {client_id}
Bot: {bot_id}
Pitanje: "{question}"
Kontekst: {ctx_str}

Generiši JSON odgovor:"""

    def _parse_response(self, raw_response: str) -> dict:
        """Parse LLM response, handling malformed JSON."""
        try:
            return json.loads(raw_response)
        except json.JSONDecodeError:
            # Try to extract JSON from markdown code blocks
            import re
            match = re.search(r'```json\s*(.*?)\s*```', raw_response, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    pass
            # Fallback
            logger.warning("Failed to parse LLM response: %s", raw_response[:200])
            return {
                "steps": [],
                "escalation_path": "Došlo je do greške. Pokušajte ponovo ili kontaktirajte podršku."
            }

    def _build_response(self, parsed: dict) -> 'ClientAssistResponse':
        """Build ClientAssistResponse from parsed LLM output."""
        steps = []
        for step_data in parsed.get("steps", []):
            try:
                steps.append(ClientStep(
                    order=step_data.get("order", len(steps) + 1),
                    text=step_data.get("text", ""),
                    action_button=step_data.get("action_button"),
                    auto_fix=step_data.get("auto_fix", False)
                ))
            except Exception as e:
                logger.warning("Failed to parse step: %s", e)
                continue

        return ClientAssistResponse(
            steps=steps,
            escalation_path=parsed.get("escalation_path", "Ako ne uspete, kontaktirajte podršku: /support"),
            session_id=str(uuid.uuid4())[:8],
        )
