from __future__ import annotations

from enum import Enum


class UserScope(str, Enum):
    OWNER = "owner"
    CLIENT = "client"
    UNKNOWN = "unknown"


def resolve_scope(
    telegram_id: int,
    owner_id: int | None = None,
) -> UserScope:
    if owner_id is not None and telegram_id == owner_id:
        return UserScope.OWNER
    return UserScope.CLIENT
