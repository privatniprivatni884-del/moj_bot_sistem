from __future__ import annotations

from sqlalchemy import select

from src.models.child import OwnerNotification


async def record_undelivered(sm, owner_id: int, bot_id: str, text: str) -> None:
    async with sm() as session:
        session.add(
            OwnerNotification(owner_id=owner_id, bot_id=bot_id, text=text)
        )
        await session.commit()


async def flush_undelivered(sm, owner_id: int, bot, cfg) -> int:
    async with sm() as session:
        result = await session.execute(
            select(OwnerNotification)
            .where(
                OwnerNotification.owner_id == owner_id,
                OwnerNotification.delivered_at.is_(None),
            )
            .order_by(OwnerNotification.created_at.asc())
        )
        pending = result.scalars().all()
        if not pending:
            return 0
        # Anti-duplikat: markiraj delivered_at PRE slanja, da konkurentan flush
        # ne pokupi iste poruke. Ako slanje padne, ostaju označene (pošalju se
        # samo jednom; sledeći pokušaj se ne ponavlja).
        for n in pending:
            n.delivered_at = _now()
        await session.commit()
        try:
            await bot.send_message(
                chat_id=cfg.bot.owner_id,
                text=f"📬 Dok ste bili nedostupni, propustili ste {len(pending)} poruku/a:",
            )
            for n in pending:
                await bot.send_message(chat_id=cfg.bot.owner_id, text=n.text)
            return len(pending)
        except Exception:
            return 0


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)
