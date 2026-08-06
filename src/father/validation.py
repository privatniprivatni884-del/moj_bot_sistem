from __future__ import annotations

import re

_BOT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def is_valid_bot_id(bot_id: str) -> bool:
    """Allowlist check for bot ids used in schema names (SQL-injection guard)."""
    if not isinstance(bot_id, str):
        return False
    return bool(_BOT_ID_RE.match(bot_id))
