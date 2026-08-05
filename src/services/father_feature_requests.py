from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.father import FeatureRequest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def upsert_feature_request(
    session: AsyncSession,
    child_bot_id: str,
    request_type: str,
    description: str,
    created_at: datetime | None = None,
) -> None:
    result = await session.execute(
        select(FeatureRequest).where(
            FeatureRequest.child_bot_id == child_bot_id,
            FeatureRequest.request_type == request_type,
        )
    )
    existing = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)

    if existing:
        existing.times_requested += 1
        if created_at and created_at > existing.last_requested_at:
            existing.last_requested_at = created_at
        else:
            existing.last_requested_at = now
    else:
        first = created_at or now
        fr = FeatureRequest(
            child_bot_id=child_bot_id,
            request_type=request_type,
            description=description,
            times_requested=1,
            first_requested_at=first,
            last_requested_at=first,
        )
        session.add(fr)
