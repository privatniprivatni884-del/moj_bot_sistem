# src/father/botops/guidance.py
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Literal, Optional

from src.father.botops.model_router import ModelRouter
from src.models.child import KnowledgeBase

logger = logging.getLogger(__name__)


class ActionType(str, Enum):
    AUTO_FIX = "auto_fix"
    BUTTON = "button"
    COMMAND = "command"
    KB_UPDATE = "kb_update"
    ESCALATE = "escalate"


@dataclass
class GuidanceAction:
    type: ActionType
    label: str
    payload: dict
    auto_execute: bool = False


@dataclass
class GuidanceResponse:
    answer: str
    answer_type: Literal["answer", "unknown", "out_of_domain", "partial"]
    actions: List[GuidanceAction] = field(default_factory=list)
    kb_update: Optional[dict] = None
    escalate: bool = False
    confidence: float = 1.0
    context_used: str = ""


class GuidanceEngine:
    """Generates structured guidance responses for fallback scenarios."""

    # System prompt for guidance generation
    GUIDANCE_SYSTEM_PROMPT = """Ti si BotOps Guidance Engine - generišeš strukturovane odgovore za child botove kada ne znaju odgovor.

Tvoj zadatak:
1. Analiziraj pitanje korisnika i kontekst biznisa
2. Generiši strukturan JSON odgovor sa:
   - type: "answer" | "unknown" | "out_of_domain" | "partial"
   - text: odgovor na srpskom
   - actions: niz akcija (svaka sa type, label, payload, auto_execute)
   - kb_update: opcionalno, ako odgovor treba da se sačuva u KB

Tipovi akcija:
- auto_fix: automatski se izvršava (npr. promeni cenu, dodaj uslugu)
- button: dugme koje korisnik klikne (npr. otvori podešavanja)
- command: komanda za izvršenje (npr. /setup)
- kb_update: označava da se odgovor čuva u Knowledge Base
- escalate: eskaliraj na ljudsku podršku

Pravila:
- Ako pitanje ima rešenje u kontekstu -> type="answer" sa actionima
- Ako pitanje nije u domenu (rakete, vreme na Marsu) -> type="out_of_domain", escalate=true
- Ako ne znaš odgovor -> type="unknown"
- Za actionable zahteve (promeni cenu, dodaj uslugu) -> dodaj auto_fix akciju
- Za navigacijske zahteve (gde je podešavanje) -> dodaj button komandu
- Uvek vraćaj VAŽAN JSON bez dodatnog teksta"""

    def __init__(self, model_router: ModelRouter, config: dict):
        self.router = model_router
        self.config = config
        self.max_steps = config.get("max_steps", 3)
        self.require_kb_match_score = config.get("require_kb_match_score", 0.7)
        self.include_actions = config.get("include_actions", True)

    def _build_user_message(
        self,
        question: str,
        context: str,
        role: str,
        kb_match: Optional[KnowledgeBase] = None,
    ) -> str:
        """Build user message for LLM."""
        kb_info = ""
        if kb_match:
            kb_info = f"\n\nKB POGODAK (confidence: high):\nPitanje: {kb_match.question}\nOdgovor: {kb_match.answer}"

        role_context = {
            "owner": "VLASNIK salona - može da menja sve podešavanja",
            "employee": "RADNIK - vidi svoj raspored i usluge",
            "client": "KLIJENT - želi da zakaze termin",
        }.get(role, "KORISNIK")

        return f"""Korisnik ({role_context}) pita: "{question}"

KONTEKST BIZNISA:
{context}{kb_info}

Generiši JSON odgovor:"""

    def _parse_llm_response(self, raw_response: str) -> dict:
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
                "type": "unknown",
                "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!",
                "actions": []
            }

    def _build_response(self, parsed: dict, kb_match: Optional[KnowledgeBase] = None) -> GuidanceResponse:
        """Build GuidanceResponse from parsed LLM output."""
        answer_type = parsed.get("type", "unknown")
        answer_text = parsed.get("text", "Nemam te informacije...")

        actions = []
        for action_data in parsed.get("actions", []):
            try:
                action_type = ActionType(action_data.get("type", "button"))
                # AUTO_FIX actions should auto-execute by default
                auto_execute = action_data.get("auto_execute", action_type == ActionType.AUTO_FIX)
                actions.append(GuidanceAction(
                    type=action_type,
                    label=action_data.get("label", "Akcija"),
                    payload=action_data.get("payload", {}),
                    auto_execute=auto_execute
                ))
            except ValueError:
                logger.warning("Unknown action type: %s", action_data.get("type"))
                continue

        return GuidanceResponse(
            answer=answer_text,
            answer_type=answer_type,
            actions=actions,
            kb_update=parsed.get("kb_update"),
            escalate=answer_type in ("unknown", "out_of_domain"),
            confidence=1.0 if kb_match else 0.8,
            context_used=""  # Could track context length
        )

    async def generate_guidance(
        self,
        bot_id: str,
        question: str,
        context: str,
        role: str,
        kb_match: Optional[KnowledgeBase] = None,
    ) -> GuidanceResponse:
        """Generate structured guidance for fallback."""
        # If we have a high-confidence KB match, use it directly
        if kb_match and kb_match.usage_count >= 3:
            return GuidanceResponse(
                answer=kb_match.answer,
                answer_type="answer",
                actions=[],
                kb_update=None,
                escalate=False,
                confidence=1.0,
                context_used="kb_match"
            )

        # Build prompt and call LLM
        user_message = self._build_user_message(question, context, role, kb_match)

        try:
            raw_response, usage = await self.router.chat_completion(
                system_prompt=self.GUIDANCE_SYSTEM_PROMPT,
                user_message=user_message,
                temperature=0.1,
                agent_role="guidance_engine",
                deadline_seconds=15.0,
            )

            parsed = self._parse_llm_response(raw_response)
            return self._build_response(parsed, kb_match)

        except Exception:
            logger.exception("Guidance generation failed for bot %s", bot_id)
            return GuidanceResponse(
                answer="Trenutno ne mogu da generišem vodič. Molim vas pokušajte kasnije.",
                answer_type="unknown",
                actions=[],
                escalate=True,
                confidence=0.0,
            )
