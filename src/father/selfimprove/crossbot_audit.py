"""Central audit log for cross-bot actions (SI-4-v2 §3.12)."""
from __future__ import annotations

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import CrossBotAuditLog

__all__ = ["write_audit"]


async def write_audit(*, actor_type: str, actor_id: str, action: str,
                      entity_type: str, entity_id=None, bot_id=None,
                      template=None, before=None, after=None, reason=None,
                      db_cfg: DatabaseConfig | None = None,
                      session=None) -> None:
    if session is not None:
        session.add(CrossBotAuditLog(
            actor_type=actor_type, actor_id=actor_id, action=action,
            entity_type=entity_type, entity_id=entity_id, bot_id=bot_id,
            template=template, before=before, after=after, reason=reason,
        ))
        await session.commit()
    else:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            session.add(CrossBotAuditLog(
                actor_type=actor_type, actor_id=actor_id, action=action,
                entity_type=entity_type, entity_id=entity_id, bot_id=bot_id,
                template=template, before=before, after=after, reason=reason,
            ))
            await session.commit()
