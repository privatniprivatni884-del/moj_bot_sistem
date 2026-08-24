from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import Config
from src.models.child import Location, Owner, Schedule, Service

logger = logging.getLogger(__name__)


async def sync_config_to_db(cfg: Config, session: AsyncSession) -> Owner | None:
    telegram_id = cfg.bot.owner_id
    result = await session.execute(select(Owner).where(Owner.telegram_id == telegram_id))
    owner = result.scalar_one_or_none()

    if owner is None:
        owner = Owner(
            telegram_id=telegram_id,
            name=f"Owner {telegram_id}",
            timezone=cfg.bot.timezone,
            language=cfg.bot.language,
        )
        session.add(owner)
        await session.flush()

    await _sync_services(cfg, session, owner)
    await _sync_schedules(cfg, session, owner)
    await _sync_locations(cfg, session, owner)

    await session.commit()
    await session.refresh(owner)
    logger.info("Synced config to DB for owner %s", telegram_id)
    return owner


async def _sync_services(cfg: Config, session: AsyncSession, owner: Owner) -> None:
    result = await session.execute(select(Service.name).where(Service.owner_id == owner.id))
    existing = {row[0] for row in result.all()}

    for svc in cfg.bot.services:
        if svc.name not in existing:
            service = Service(
                owner_id=owner.id,
                name=svc.name,
                description=svc.description,
                duration_minutes=svc.duration_minutes,
                price=svc.price,
            )
            session.add(service)


async def _sync_schedules(cfg: Config, session: AsyncSession, owner: Owner) -> None:
    result = await session.execute(
        select(Schedule.day_of_week, Schedule.start_time, Schedule.end_time).where(
            Schedule.owner_id == owner.id
        )
    )
    existing = {(row[0], row[1], row[2]) for row in result.all()}

    for sch in cfg.bot.schedule:
        from datetime import time

        parts_start = sch.start_time.split(":")
        parts_end = sch.end_time.split(":")
        st = time(int(parts_start[0]), int(parts_start[1]))
        et = time(int(parts_end[0]), int(parts_end[1]))
        if (sch.day_of_week, st, et) not in existing:
            schedule = Schedule(
                owner_id=owner.id,
                day_of_week=sch.day_of_week,
                start_time=st,
                end_time=et,
            )
            session.add(schedule)


async def sync_locations_to_db(
    cfg: Config, session: AsyncSession, owner: Owner
) -> None:
    for loc_name, loc_data in cfg.bot.locations.items():
        result = await session.execute(
            select(Location).where(
                Location.owner_id == owner.id,
                Location.name == loc_name,
            )
        )
        existing_loc = result.scalar_one_or_none()
        if existing_loc:
            existing_loc.address = loc_data.get("address", "")
        else:
            session.add(
                Location(
                    owner_id=owner.id,
                    name=loc_name,
                    address=loc_data.get("address", ""),
                )
            )


async def _sync_locations(cfg: Config, session: AsyncSession, owner: Owner) -> None:
    await sync_locations_to_db(cfg, session, owner)


async def is_onboarding_complete(owner: Owner, session: AsyncSession) -> bool:
    """Proverava da li je onboarding završen (flag ili implicit)."""
    if owner.onboarding_complete:
        return True
    from sqlalchemy import select

    from src.models.child import Schedule, Service

    has_service = await session.execute(
        select(Service.id).where(Service.owner_id == owner.id).limit(1)
    )
    has_schedule = await session.execute(
        select(Schedule.id).where(Schedule.owner_id == owner.id).limit(1)
    )
    return has_service.scalar_one_or_none() is not None and has_schedule.scalar_one_or_none() is not None
