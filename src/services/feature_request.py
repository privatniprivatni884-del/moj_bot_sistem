from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.child import FeatureRequest, Owner

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def log_feature_request(
    sm: async_sessionmaker[AsyncSession],
    owner_telegram_id: int,
    request_type: str,
    description: str,
    bot_id: str | None = None,
) -> None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_telegram_id))
        owner = result.scalar_one_or_none()
        if not owner:
            logger.warning("Owner %s not found for FeatureRequest", owner_telegram_id)
            return

        fr = FeatureRequest(
            owner_id=owner.id,
            request_type=request_type,
            description=description,
        )
        session.add(fr)
        await session.commit()
        logger.info("Logged FeatureRequest: %s — %s", request_type, description[:100])
