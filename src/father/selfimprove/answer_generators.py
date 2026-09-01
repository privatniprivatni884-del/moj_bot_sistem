"""Answer generation strategies for proactive KB."""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from src.father.groq_client import chat_completion
from src.father.selfimprove.normalize import _DIACRITICS_MAP

logger = logging.getLogger(__name__)


@dataclass
class AnswerResult:
    answer: str | None
    confidence: float
    source: str
    metadata: dict = field(default_factory=dict)


def empty_result() -> AnswerResult:
    return AnswerResult(answer=None, confidence=0.0, source="empty", metadata={})


class AnswerGenerator(ABC):
    @abstractmethod
    def generate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        """Generate answer for question given intent and business context.

        Returns AnswerResult with answer=None if cannot generate (fallback to next strategy).
        """
        pass

    async def agenerate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        """Async version for LLM generator. Default calls sync generate."""
        result = self.generate(question, intent, business_context)
        if isinstance(result, str):
            return AnswerResult(answer=result, confidence=0.5, source="legacy", metadata={})
        return result


class ContextAnswerGenerator(AnswerGenerator):
    """Extract answer from business context (services, locations, schedule)."""

    _SERVICE_DETAILS_RE = re.compile(r"(\w+(?:\s+\w+)*)\s+(\d+)\s*RSD\s*(?:(\d+)min)?", re.IGNORECASE)
    _LOCATION_RE = re.compile(r"Lokacija[:\s]+([^\n]+)", re.IGNORECASE)
    _SCHEDULE_RE = re.compile(r"Radno vreme[:\s]+([^\n]+)", re.IGNORECASE)

    def generate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        if intent == "price":
            return self._extract_price(question, business_context)
        elif intent == "location":
            return self._extract_location(business_context)
        elif intent == "schedule":
            return self._extract_schedule(business_context)
        return empty_result()

    def _extract_price(self, question: str, context: str) -> AnswerResult:
        service_match = re.search(r"koliko\s+(?:kosta|košta|cena)\s+(\w+(?:\s+\w+)*)", question, re.IGNORECASE)
        if not service_match:
            return empty_result()
        service_name = service_match.group(1).strip().lower().translate(_DIACRITICS_MAP)

        best = None
        for match in self._SERVICE_DETAILS_RE.finditer(context):
            name = match.group(1).strip().lower().translate(_DIACRITICS_MAP)
            if service_name in name or name in service_name:
                partial_fields = []
                if not match.group(3):
                    partial_fields.append("duration")
                answer = f"Usluga {match.group(1).strip()} kosta {match.group(2)} RSD"
                if match.group(3):
                    answer += f", trajanje {match.group(3)} min"
                best = AnswerResult(
                    answer=answer,
                    confidence=0.7 if partial_fields else 0.95,
                    source="context",
                    metadata={"partial_fields": partial_fields},
                )
                break
        return best if best else empty_result()

    def _extract_location(self, context: str) -> AnswerResult:
        match = self._LOCATION_RE.search(context)
        if match:
            return AnswerResult(
                answer=f"Naša lokacija: {match.group(1).strip()}",
                confidence=0.95,
                source="context",
                metadata={},
            )
        return empty_result()

    def _extract_schedule(self, context: str) -> AnswerResult:
        match = self._SCHEDULE_RE.search(context)
        if match:
            return AnswerResult(
                answer=f"Radno vreme: {match.group(1).strip()}",
                confidence=0.95,
                source="context",
                metadata={"partial_fields": []},
            )
        return empty_result()


class LLMAnswerGenerator(AnswerGenerator):
    """LLM fallback for answer generation."""

    def __init__(self):
        self._system_prompt = (
            "Ti si asistent koji generiše kratke, precizne odgovore za Knowledge Base. "
            "Odgovori na srpskom jeziku. Koristi samo podatke iz konteksta. "
            "Ako ne znaš odgovor, vrati 'NE_ZNAM'."
        )

    def generate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        # Sync version not supported for LLM
        raise NotImplementedError("Use agenerate for LLMAnswerGenerator")

    async def agenerate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        try:
            prompt = f"Kontekst:\n{business_context}\n\nPitanje: {question}\nIntencija: {intent}"
            response = await chat_completion(self._system_prompt, prompt, temperature=0.1)
            if not response or response.strip().upper() == "NE_ZNAM":
                return empty_result()
            return AnswerResult(answer=response.strip(), confidence=0.7, source="llm", metadata={})
        except Exception as e:
            logger.warning("LLM answer generation failed: %s", e)
            return empty_result()


class EmptyPlaceholderGenerator(AnswerGenerator):
    """Returns AnswerResult with answer=None — creates KB entry with answered=False."""

    def generate(self, question: str, intent: str, business_context: str) -> AnswerResult:
        return empty_result()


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


__all__ = [
    "AnswerGenerator",
    "AnswerResult",
    "ContextAnswerGenerator",
    "LLMAnswerGenerator",
    "EmptyPlaceholderGenerator",
    "empty_result",
    "get_generator",
]
