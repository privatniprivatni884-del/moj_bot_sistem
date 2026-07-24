from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.models.father import AIInsight, AIDecision, BotQuestion, BotRegistry


async def get_owners_with_changes(sm: async_sessionmaker) -> list[dict]:
    async with sm() as session:
        stmt = select(
            BotRegistry.bot_id,
            BotRegistry.owner_telegram_id,
            BotRegistry.template,
        ).where(BotRegistry.is_active.is_(True))
        rows = await session.execute(stmt)
        return [
            {
                "bot_id": row.bot_id,
                "owner_telegram_id": row.owner_telegram_id,
                "template": row.template,
            }
            for row in rows
        ]


async def get_clients_with_changes(sm: async_sessionmaker) -> list[dict]:
    async with sm() as session:
        stmt = select(BotRegistry.bot_id, BotRegistry.owner_telegram_id)
        rows = await session.execute(stmt)
        return [
            {
                "bot_id": row.bot_id,
                "owner_telegram_id": row.owner_telegram_id,
            }
            for row in rows
        ]


async def save_insight(
    sm: async_sessionmaker,
    bot_id: str,
    content: str,
    insight_type: str,
    severity: str = "info",
    metadata_json: str = "{}",
) -> int:
    async with sm() as session:
        obj = AIInsight(
            bot_id=bot_id,
            content=content,
            insight_type=insight_type,
            severity=severity,
            metadata_json=metadata_json,
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj.id


async def save_decision(
    sm: async_sessionmaker,
    bot_id: str,
    action: str,
    message: str,
    target: str = "",
    severity: str = "info",
) -> int:
    async with sm() as session:
        obj = AIDecision(
            bot_id=bot_id,
            action=action,
            message=message,
            target=target,
            severity=severity,
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj.id


async def save_question(
    sm: async_sessionmaker,
    bot_id: str,
    target: str,
    question: str,
) -> int:
    async with sm() as session:
        obj = BotQuestion(
            bot_id=bot_id,
            target=target,
            question=question,
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj.id


async def update_decision_feedback(
    sm: async_sessionmaker,
    decision_id: int,
    was_helpful: bool,
) -> None:
    async with sm() as session:
        stmt = (
            update(AIDecision)
            .where(AIDecision.id == decision_id)
            .values(was_helpful=was_helpful)
        )
        await session.execute(stmt)
        await session.commit()
