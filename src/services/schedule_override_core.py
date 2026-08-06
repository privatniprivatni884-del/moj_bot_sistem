from __future__ import annotations

from datetime import date, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.child import Owner, ScheduleOverride

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _parse_date(raw: str) -> date | None:
    try:
        parts = raw.split("-")
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        parts = raw.split(".")
        if len(parts) == 3:
            return date(int(parts[2]), int(parts[1]), int(parts[0]))
    except (ValueError, IndexError):
        pass
    return None


def _parse_time(raw: str) -> time | None:
    try:
        parts = raw.split(":")
        if len(parts) == 2:
            return time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        pass
    return None


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def _apply_period(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    start_date: date,
    end_date: date,
    reason: str,
) -> int:
    count = 0
    async with sm() as session:
        current = start_date
        while current <= end_date:
            existing = await session.execute(
                select(ScheduleOverride).where(
                    ScheduleOverride.owner_id == owner_id,
                    ScheduleOverride.override_date == current,
                )
            )
            existing_ov = existing.scalar_one_or_none()
            if existing_ov:
                existing_ov.is_closed = True
                existing_ov.start_time = None
                existing_ov.end_time = None
                existing_ov.reason = reason
            else:
                session.add(
                    ScheduleOverride(
                        owner_id=owner_id,
                        override_date=current,
                        is_closed=True,
                        reason=reason,
                    )
                )
            count += 1
            current += timedelta(days=1)
        await session.commit()
    return count


async def _set_working_day(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    d: date,
    start_t: time,
    end_t: time,
) -> None:
    async with sm() as session:
        existing = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        existing_ov = existing.scalar_one_or_none()
        if existing_ov:
            existing_ov.is_closed = False
            existing_ov.start_time = start_t
            existing_ov.end_time = end_t
        else:
            session.add(
                ScheduleOverride(
                    owner_id=owner_id,
                    override_date=d,
                    is_closed=False,
                    start_time=start_t,
                    end_time=end_t,
                )
            )
        await session.commit()
