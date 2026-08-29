"""Question normalization for proactive KB counter."""

from __future__ import annotations

import re

__all__ = ["normalize_question", "normalize_for_counter"]

# Map Serbian diacritics to ASCII (Latin script)
_DIACRITICS_MAP = str.maketrans({
    "š": "s", "Š": "S", "č": "c", "Č": "C", "ž": "z", "Ž": "Z",
    "đ": "d", "Đ": "D", "ć": "c", "Ć": "C",
})

# Serbian Cyrillic to Latin transliteration map
_CYRILLIC_TO_LATIN = str.maketrans({
    # Uppercase
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Ђ": "Đ", "Е": "E", "Ж": "Ž",
    "З": "Z", "И": "I", "Ј": "J", "К": "K", "Л": "L", "Љ": "Lj", "М": "M", "Н": "N",
    "Њ": "Nj", "О": "O", "П": "P", "Р": "R", "С": "S", "Т": "T", "Ћ": "Ć", "У": "U",
    "Ф": "F", "Х": "H", "Ц": "C", "Ч": "Č", "Џ": "Dž", "Ш": "Š",
    # Lowercase
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e", "ж": "ž",
    "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n",
    "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "ć", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "č", "џ": "dž", "ш": "š",
})

_PUNCTUATION_RE = re.compile(r"[?.,!;:]+")
_WHITESPACE_RE = re.compile(r"\s+")


def _transliterate_cyrillic(text: str) -> str:
    """Transliterate Serbian Cyrillic to Latin."""
    return text.translate(_CYRILLIC_TO_LATIN)


def normalize_question(text: str) -> str:
    """Normalize question text for comparison.

    - Lowercase
    - Transliterate Serbian Cyrillic to Latin
    - Remove diacritics (Serbian Latin)
    - Remove punctuation
    - Collapse whitespace
    - Strip
    """
    if not text:
        return ""
    s = text.lower()
    s = _transliterate_cyrillic(s)
    s = s.translate(_DIACRITICS_MAP)
    s = _PUNCTUATION_RE.sub(" ", s)
    s = _WHITESPACE_RE.sub(" ", s)
    return s.strip()


def normalize_for_counter(question: str, intent: str, language: str) -> str:
    """Create composite key for counter: language:intent:normalized_question"""
    normalized = normalize_question(question)
    return f"{language}:{intent}:{normalized}"
