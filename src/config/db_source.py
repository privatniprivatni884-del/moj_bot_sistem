"""DB→Config assembly (F2.2): bot config iz DB, ne iz toml-a.

Spec: docs/superpowers/specs/2026-12-22-token-db-first-design.md (F2).
Izvor: `father.bot_registry` (token_encrypted, template, owner_telegram_id)
+ child šema bota (Owner/Service/Schedule/Location). Task 9 (load_config
cache) ovo koristi umesto toml-a; None = nema redova → pozivalac bira
fallback (toml uz WARNING u task 9).

Dizajn napomene:
- DGR-12: eksplicitan izbor kolona za registry (nikad SELECT *); ORM select
  za child entitete (SQLAlchemy renders explicit column list).
- DGR-48: registry engine je nov po pozivu (bez deljenog loop-a).
- child_session postavlja search_path po bot-šemi → izolacija botova
  (review focus #5) garatovana mehanizmom, ne ovim kodom.
"""
from __future__ import annotations

import logging
from datetime import time as dtime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import BotConfig, Config, DatabaseConfig, ScheduleItem, ServiceItem
from src.database import child_session
from src.models.child import Location, Owner, Schedule, Service
from src.models.father import BotRegistry

logger = logging.getLogger(__name__)


def _hhmm(t: dtime) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


async def _fetch_registry(bot_id: str, db_cfg: DatabaseConfig):
    """(token_encrypted, template, owner_telegram_id) iz father.bot_registry ili None."""
    engine = create_async_engine(db_cfg.url)
    try:
        sm = async_sessionmaker(engine, expire_on_commit=False)
        async with sm() as session:
            row = (
                await session.execute(
                    select(
                        BotRegistry.token_encrypted,
                        BotRegistry.template,
                        BotRegistry.owner_telegram_id,
                    ).where(BotRegistry.bot_id == bot_id)
                )
            ).first()
            return tuple(row) if row else None
    finally:
        await engine.dispose()


async def assemble_bot_config(bot_id: str, db_cfg: DatabaseConfig) -> Config | None:
    """Asembluje Config iz DB za bot_id; None ako nema registry/Owner reda."""
    registry = await _fetch_registry(bot_id, db_cfg)
    if registry is None:
        logger.warning(
            "assemble_bot_config: BotRegistry red ne postoji za bot_id=%s", bot_id
        )
        return None
    token_encrypted, template, registry_owner_tg = registry

    async with child_session(db_cfg, bot_id) as session:
        owner = (
            await session.execute(
                select(Owner).where(Owner.telegram_id == registry_owner_tg)
            )
        ).scalar_one_or_none()
        if owner is None:
            logger.warning(
                "assemble_bot_config: Owner red ne postoji za bot_id=%s"
                " (telegram_id=%s)",
                bot_id,
                registry_owner_tg,
            )
            return None
        services = (
            await session.execute(
                select(Service)
                .where(Service.owner_id == owner.id, Service.is_active.is_(True))
                .order_by(Service.name)
            )
        ).scalars().all()
        schedules = (
            await session.execute(
                select(Schedule)
                .where(Schedule.owner_id == owner.id, Schedule.is_active.is_(True))
                .order_by(Schedule.day_of_week, Schedule.start_time)
            )
        ).scalars().all()
        locations = (
            await session.execute(
                select(Location)
                .where(Location.owner_id == owner.id, Location.is_active.is_(True))
                .order_by(Location.name)
            )
        ).scalars().all()

    first_address = next((loc.address for loc in locations if loc.address), "")
    bot = BotConfig(
        token_encrypted=token_encrypted,
        owner_id=owner.telegram_id,
        owner_telegram_id=owner.telegram_id,
        template=template or "",
        timezone=owner.timezone,
        language=owner.language,
        booking_type=owner.booking_type,
        buffer_minutes=owner.buffer_minutes,
        booking_horizon_days=owner.booking_horizon_days,
        cancel_deadline_min=owner.cancel_deadline_min,
        base_currency=owner.base_currency,
        display_currency=owner.display_currency,
        location=first_address,
        services=[
            ServiceItem(
                name=s.name,
                description=s.description,
                duration_minutes=s.duration_minutes,
                price=s.price,
            )
            for s in services
        ],
        schedule=[
            ScheduleItem(
                day_of_week=x.day_of_week,
                start_time=_hhmm(x.start_time),
                end_time=_hhmm(x.end_time),
            )
            for x in schedules
        ],
        locations={loc.name: {"address": loc.address} for loc in locations},
    )
    return Config(bot=bot, database=db_cfg)
