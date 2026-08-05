from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


def now_aware(timezone: str = "Europe/Belgrade") -> datetime:
    return datetime.now(ZoneInfo(timezone))
