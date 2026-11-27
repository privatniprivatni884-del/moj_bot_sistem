from __future__ import annotations

from datetime import time
from pathlib import Path

import toml
from sqlalchemy import select
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Employee, Location, Owner, Schedule, Service
from src.profile_loader import atomic_toml_write, merge_template_additive
from src.services.onboarding import sync_config_to_db
from src.templates import load_template


async def save_services(
    sm, bot_id: str, owner_id: int, services: list[dict]
) -> None:
    """Save services to database."""
    if not sm or not services:
        return
    cfg = load_config(bot_id)
    async with sm() as db_session:
        for svc in services:
            db_session.add(
                Service(
                    owner_id=owner_id,
                    name=svc["name"],
                    duration_minutes=svc["duration"],
                    price=svc["price"],
                )
            )
        await db_session.commit()


async def save_employee(sm, bot_id: str, owner_id: int, name: str) -> None:
    """Save employee to database."""
    if not sm:
        return
    cfg = load_config(bot_id)
    async with sm() as db_session:
        db_session.add(
            Employee(
                owner_id=owner_id,
                name=name.title(),
            )
        )
        await db_session.commit()


async def save_hours(
    sm, bot_id: str, owner_id: int, hours: list[tuple[str, str, str]]
) -> None:
    """Save working hours to database."""
    if not sm or not hours:
        return
    cfg = load_config(bot_id)
    day_map = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}
    async with sm() as db_session:
        for h in hours:
            day_name, start_str, end_str = h
            db_session.add(
                Schedule(
                    owner_id=owner_id,
                    day_of_week=day_map[day_name],
                    start_time=time.fromisoformat(start_str),
                    end_time=time.fromisoformat(end_str),
                )
            )
        await db_session.commit()


async def save_location(sm, bot_id: str, owner_id: int, name: str) -> None:
    """Save location to database."""
    if not sm:
        return
    cfg = load_config(bot_id)
    async with sm() as db_session:
        db_session.add(
            Location(
                owner_id=owner_id,
                name=name,
                address=name,
            )
        )
        await db_session.commit()


async def apply_template(
    sm, bot_id: str, template_name: str
) -> None:
    """Apply template to config and sync to database."""
    if not sm:
        return
    template_data = load_template(template_name)
    path = Path(f"config/{bot_id}.toml")
    if not path.exists():
        path = Path("config/config.toml")
    raw = toml.load(path)
    raw = merge_template_additive(template_data, raw)
    raw["bot"]["template"] = template_name
    atomic_toml_write(path, raw)
    async with sm() as db_session:
        await sync_config_to_db(load_config(bot_id), db_session)


async def complete_onboarding(sm, bot_id: str, owner_id: int) -> None:
    """Mark onboarding as complete in database and config."""
    if not sm:
        return
    async with sm() as db_session:
        result = await db_session.execute(
            select(Owner).where(Owner.id == owner_id)
        )
        owner = result.scalar_one_or_none()
        if owner:
            owner.onboarding_complete = True
            await db_session.commit()

            # Sync to config.toml
            config_path = Path(f"config/{bot_id}.toml")
            if not config_path.exists():
                config_path = Path("config/config.toml")
            raw = toml.load(config_path)
            raw.setdefault("owner", {})["onboarding_complete"] = True
            atomic_toml_write(config_path, raw)


async def get_owner_id(sm, bot_id: str) -> int | None:
    """Get owner ID from database."""
    if not sm:
        return None
    cfg = load_config(bot_id)
    async with sm() as db_session:
        result = await db_session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner = result.scalar_one_or_none()
        return owner.id if owner else None