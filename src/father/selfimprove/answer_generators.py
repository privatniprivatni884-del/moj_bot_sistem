"""Answer generation strategies for proactive KB."""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod

from src.father.groq_client import chat_completion
from src.father.selfimprove.normalize import _DIACRITICS_MAP

logger = logging.getLogger(__name__)

__all__ = [
    "AnswerGenerator",
    "ContextAnswerGenerator",
    "LLMAnswerGenerator",
    "EmptyPlaceholderGenerator",
    "get_generator",
]


class AnswerGenerator(ABC):
    @abstractmethod
    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        """Generate answer for question given intent and business context.

        Returns None if cannot generate (fallback to next strategy).
        """
        pass

    async def agenerate(self, question: str, intent: str, business_context: str) -> str | None:
        """Async version for LLM generator. Default calls sync generate."""
        return self.generate(question, intent, business_context)


class ContextAnswerGenerator(AnswerGenerator):
    """Extract answer from business context (services, locations, schedule)."""

    _SERVICE_PRICE_RE = re.compile(r"(\w+(?:\s+\w+)*)\s+(\d+)\s*RSD\s+(\d+)min", re.IGNORECASE)
    _LOCATION_RE = re.compile(r"Lokacija[:\s]+([^\n]+)", re.IGNORECASE)
    _SCHEDULE_RE = re.compile(r"Radno vreme[:\s]+([^\n]+)", re.IGNORECASE)

    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        if intent == "price":
            return self._extract_price(question, business_context)
        elif intent == "location":
            return self._extract_location(business_context)
        elif intent == "schedule":
            return self._extract_schedule(business_context)
        return None

    def _extract_price(self, question: str, context: str) -> str | None:
        # Extract service name from question
        service_match = re.search(r"koliko\s+(?:kosta|košta|cena)\s+(\w+(?:\s+\w+)*)", question, re.IGNORECASE)
        if not service_match:
            return None
        service_name = service_match.group(1).strip().lower()
        # Normalize diacritics for comparison
        service_name = service_name.translate(_DIACRITICS_MAP)

        # Find in context
        for match in self._SERVICE_PRICE_RE.finditer(context):
            name = match.group(1).strip().lower()
            name = name.translate(_DIACRITICS_MAP)
            price = match.group(2)
            duration = match.group(3)
            if service_name in name or name in service_name:
                return f"Usluga {match.group(1).strip()} kosta {price} RSD, trajanje {duration} min"
        return None

    def _extract_location(self, context: str) -> str | None:
        match = self._LOCATION_RE.search(context)
        if match:
            return f"Naša lokacija: {match.group(1).strip()}"
        return None

    def _extract_schedule(self, context: str) -> str | None:
        match = self._SCHEDULE_RE.search(context)
        if match:
            return f"Radno vreme: {match.group(1).strip()}"
        return None


class LLMAnswerGenerator(AnswerGenerator):
    """LLM fallback for answer generation."""

    def __init__(self):
        self._system_prompt = (
            "Ti si asistent koji generiše kratke, precizne odgovore za Knowledge Base. "
            "Odgovori na srpskom jeziku. Koristi samo podatke iz konteksta. "
            "Ako ne znaš odgovor, vrati 'NE_ZNAM'."
        )

    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        # Sync version not supported for LLM
        raise NotImplementedError("Use agenerate for LLMAnswerGenerator")

    async def agenerate(self, question: str, intent: str, business_context: str) -> str | None:
        try:
            prompt = f"Kontekst:\n{business_context}\n\nPitanje: {question}\nIntencija: {intent}"
            response = await chat_completion(self._system_prompt, prompt, temperature=0.1)
            if not response or response.strip().upper() == "NE_ZNAM":
                return None
            return response.strip()
        except Exception as e:
            logger.warning("LLM answer generation failed: %s", e)
            return None


class EmptyPlaceholderGenerator(AnswerGenerator):
    """Returns None — creates KB entry with answered=False."""

    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        return None


def get_generator(strategy: str) -> AnswerGenerator:
    """Parse strategy string like 'context,llm,empty' and return first generator.

    The pipeline chaining is handled by proactive_kb.py.
    """
    strategy = strategy.lower().strip()
    if "context" in strategy:
        return ContextAnswerGenerator()
    elif "llm" in strategy:
        return LLMAnswerGenerator()
    else:
        return EmptyPlaceholderGenerator()
