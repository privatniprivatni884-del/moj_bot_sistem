from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

QUIET_HOURS_START = 22
QUIET_HOURS_END = 9

_TRANSLIT = str.maketrans(
    {
        "š": "s",
        "đ": "dj",
        "č": "c",
        "ć": "c",
        "ž": "z",
    }
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")


def normalize_question(text: str, max_len: int = 500) -> str:
    lowered = unicodedata.normalize("NFC", (text or "").lower())
    transliterated = lowered.translate(_TRANSLIT)
    stripped = _NON_ALNUM_RE.sub(" ", transliterated)
    normalized = " ".join(stripped.split())
    return normalized[:max_len]


def is_quiet_hours(
    now: datetime | None = None, start: int = QUIET_HOURS_START, end: int = QUIET_HOURS_END
) -> bool:
    current = now or datetime.now(timezone.utc)
    if isinstance(current, datetime) and current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    hour = current.hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end
