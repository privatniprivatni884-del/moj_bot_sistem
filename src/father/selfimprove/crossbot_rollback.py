"""Rollback / revocation of propagated KB answers (SI-4-v2 §3.6)."""
from __future__ import annotations

from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.crossbot_audit import write_audit
from src.models.father import CrossBotKBEntry, CrossBotPropagationLog
from src.models.child import KnowledgeBase

__all__ = ["revoke_propagation"]


async def revoke_propagation(db_cfg, crossbot_kb_entry_id, revoked_by, reason=None) -> dict:
    sm = get_sessionmaker(db_cfg)
    revoked = 0
    async with sm() as session:
        log_entry = (await session.execute(
            select(CrossBotPropagationLog).where(
                CrossBotPropagationLog.crossbot_kb_entry_id == crossbot_kb_entry_id,
                CrossBotPropagationLog.status == "active",
            )
        )).scalar_one_or_none()
        entry = (await session.execute(
            select(CrossBotKBEntry).where(CrossBotKBEntry.id == crossbot_kb_entry_id)
        )).scalar_one_or_none()
        if entry:
            entry.propagation_active = False
        if log_entry:
            # Revoke only the specific target bots from this propagation
            target_bot_ids = log_entry.target_bot_ids or []
            for target_bot_id in target_bot_ids:
                # Find the propagated KB entry for this target bot
                rows = (await session.execute(
                    select(KnowledgeBase).where(
                        KnowledgeBase.answered.is_(True),
                        KnowledgeBase.cross_bot_source.is_(True),
                        KnowledgeBase.question.ilike(f"%{log_entry.question_text}%"),
                        KnowledgeBase.template == log_entry.template,
                    )
                )).scalars().all()
                for kg in rows:
                    kg.answered = False
                    revoked += 1
            log_entry.status = "revoked"
            from sqlalchemy import func
            log_entry.revoked_at = func.now()
            log_entry.revoked_by = revoked_by
            log_entry.revoke_reason = reason
        await session.commit()
    template = entry.template if entry else (log_entry.template if log_entry else None)
    await write_audit(actor_type="system", actor_id=revoked_by, action="propagation_revoked",
                      entity_type="crossbot_kb_entry", entity_id=crossbot_kb_entry_id,
                      template=template, reason=reason, db_cfg=db_cfg)
    return {"revoked": revoked}
