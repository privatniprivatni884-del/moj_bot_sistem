from __future__ import annotations

import re
from typing import Final

from pydantic import BaseModel

from src.father.groq_client import chat_completion

NON_BUSINESS_PATTERNS: Final[list[re.Pattern]] = [
    re.compile(r, re.IGNORECASE)
    for r in [
        # Greetings / small talk
        r"\bhow are you\b",
        r"\bwhat'?s up\b",
        r"\bhow(?:'?s| is) it going\b",
        r"\b(?:zdravo|ćao|hej|cao|chao)\b",
        r"\bkako si\b",
        r"\bkako ste\b",
        r"\bšta ima\b",
        r"\bsta ima\b",
        r"\bhowdy\b",
        r"\bhey there\b",
        r"\bhi\b",
        r"\bhello\b",
        # Jokes / entertainment
        r"\btell me a joke\b",
        r"\bispričaj vic\b",
        r"\bispričaj šalu\b",
        r"\bmake me laugh\b",
        r"\bsing a song\b",
        r"\botpevaj pesmu\b",
        r"\bplay a game\b",
        r"\b(?:joke|vic)\s*[?:.!]*$",
        r"\bzabav[ia]j\b",
        # Personal questions
        r"\b(?:what(?:'s| is) your favorite|koji ti je omiljeni)\b.*\b(?:fil[mk]|movie)\b",
        r"\b(?:what(?:'s| is) your favorite|koja ti je omiljena)\b.*\bmusic",
        r"\b(?:what(?:'s| is) your favorite|koja ti je omiljena)\b.*\bpjesma",
        r"\b(?:what(?:'s| is) your favorite|koja ti je omiljena)\b.*\bp(?:ie|jesma)",
        r"\b(?:what(?:'s| is) your favorite|koji ti je omiljeni)\b.*\bfood",
        r"\b(?:what(?:'s| is) your favorite|koje ti je omiljeno)\b.*\bhrana",
        r"\bdo you have a girlfriend\b",
        r"\bdo you have a boyfriend\b",
        r"\b(?:ima[šs] li|imaš li) (?:devojku|djevojku|curu|momka)\b",
        r"\bkako se zove[šs]\b",
        r"\bwhat'?s your name\b",
        r"\bkoji si ti\b",
        r"\bwhat are you\b",
        r"\b(?:koliko|how old) (?:imaš|godina|are you)\b",
        r"\bgde živi[šs]\b",
        r"\bwhere do you live\b",
        r"\bwhat(?:'s| is) your (?:real )?name\b",
        # Off-topic
        r"\bwhat'?s the weather\b",
        r"\bweather forecast\b",
        r"\bkoji je danas datum\b",
        r"\bkoji dan je danas\b",
        r"\b(?:vreme|prognoza)\b",
        r"\bwhat (?:time|year) is it\b",
        r"\b(?:koliko|which) (?:sati|je sati)\b",
        r"\b(?:tell|give) me a (?:fact|trivia)\b",
        r"\bwhat'?s (?:new|happening)\b",
        r"\bnews\b\s*(?:today|danas)",
        r"\b(?:recite|reci|tell)\s+mi\s+(?:nešto|neku)\b.*\b(?:zanimljiv|činjenic)",
        # Noise
        r"^asdf$",
        r"^test$",
        r"^123$",
        r"^aaa+$",
        r"^asdfgh$",
        r"^qwerty$",
        r"^lorem ipsum",
        r"^dfghj+$",
    ]
]

NON_BUSINESS_RESPONSE: Final[str] = "Pitajte me samo poslovna pitanja."


class FilterResult(BaseModel):
    is_business: bool
    source: str  # "pre_filter" | "llm_classifier"
    response_message: str  # canned response if non-business, empty if business


def _pre_filter(message: str) -> FilterResult | None:
    for pattern in NON_BUSINESS_PATTERNS:
        if pattern.search(message):
            return FilterResult(
                is_business=False,
                source="pre_filter",
                response_message=NON_BUSINESS_RESPONSE,
            )
    return None


def _build_classification_prompt(message: str) -> tuple[str, str]:
    system_prompt = (
        "You are a business scope classifier for a small business Telegram bot. "
        "Classify the user's message as either BUSINESS or NON_BUSINESS."
    )
    user_prompt = (
        "BUSINESS messages are about: services and pricing, appointments and scheduling, "
        "contact with the business owner, business hours and location, any work-related inquiry.\n\n"
        "NON_BUSINESS messages are about: personal questions to the bot, jokes, entertainment, "
        "games, general knowledge questions, anything not related to the business.\n\n"
        f'Message: "{message}"\n'
        "Classification (BUSINESS or NON_BUSINESS):"
    )
    return system_prompt, user_prompt


async def _llm_classifier(message: str) -> FilterResult:
    system_prompt, user_prompt = _build_classification_prompt(message)
    classification = await chat_completion(
        system_prompt=system_prompt,
        user_message=user_prompt,
        temperature=0.1,
    )
    classification = classification.strip().upper()
    is_business = bool(re.search(r"\bBUSINESS\b", classification))
    return FilterResult(
        is_business=is_business,
        source="llm_classifier",
        response_message="" if is_business else NON_BUSINESS_RESPONSE,
    )


async def check_scope(message_text: str) -> FilterResult:
    result = _pre_filter(message_text)
    if result is not None:
        return result
    return await _llm_classifier(message_text)
