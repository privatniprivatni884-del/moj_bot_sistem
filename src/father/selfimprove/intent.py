"""Intent detection for client questions — regex-first, deterministic."""

from __future__ import annotations

import os
import re

__all__ = ["detect_intent", "language_detect"]

# Regex patterns — order matters (first match wins)
_PRICE_PATTERNS = [
    re.compile(r"koliko\s+(ko[šs]ta|iznosi|je|stoji)", re.IGNORECASE),
    re.compile(r"cena\b", re.IGNORECASE),
    re.compile(r"price\b", re.IGNORECASE),
    re.compile(r"how much", re.IGNORECASE),
    re.compile(r"koliko\s+je", re.IGNORECASE),
]

_LOCATION_PATTERNS = [
    re.compile(r"gde\s+(se\s+)?nalazi(te)?", re.IGNORECASE),
    re.compile(r"koja\s+je\s+adresa", re.IGNORECASE),
    re.compile(r"adresa\b", re.IGNORECASE),
    re.compile(r"where\s+(are\s+you|is|located)", re.IGNORECASE),
    re.compile(r"lokacija\b", re.IGNORECASE),
]

_SCHEDULE_PATTERNS = [
    re.compile(r"kada\s+radi(te)?", re.IGNORECASE),
    re.compile(r"radno\s+vreme", re.IGNORECASE),
    re.compile(r"od\s+kad\s+do\s+kad", re.IGNORECASE),
    re.compile(r"(opening|business)\s+hours", re.IGNORECASE),
    re.compile(r"kad\s+otvarate", re.IGNORECASE),
    re.compile(r"kad\s+zatvarate", re.IGNORECASE),
]

_CYRILLIC_RE = re.compile(r"[абвгдђежзијклљмнњопрстћуфхцчџш]", re.IGNORECASE)


def detect_intent(text: str) -> str:
    """Detect client question intent from text.

    Returns one of: 'price', 'location', 'schedule', 'other'
    """
    for pattern in _PRICE_PATTERNS:
        if pattern.search(text):
            return "price"
    for pattern in _LOCATION_PATTERNS:
        if pattern.search(text):
            return "location"
    for pattern in _SCHEDULE_PATTERNS:
        if pattern.search(text):
            return "schedule"
    return "other"


def language_detect(text: str) -> str:
    """Detect language of client question. Returns 'sr' for Cyrillic,
    else the PROACTIVE_KB_DEFAULT_LANGUAGE env default (default 'sr')."""
    if _CYRILLIC_RE.search(text):
        return "sr"
    return os.environ.get("PROACTIVE_KB_DEFAULT_LANGUAGE", "sr")
