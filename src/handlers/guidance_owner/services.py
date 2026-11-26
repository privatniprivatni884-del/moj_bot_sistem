"""Business logic for owner guidance and onboarding flows."""

from __future__ import annotations

import logging
import toml
from datetime import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import load_config
from src.models.child import Employee, Location, Owner, Schedule, Service
from src.profile_loader import atomic_toml_write, merge_template_additive
from src.services.guidance import end_guidance, start_guidance
from src.services.onboarding import sync_config_to_db
from src.templates import list_templates, load_template

from .states import WizardStep

logger = logging.getLogger(__name__)


async def get_owner_from_config(
    session: AsyncSession, bot_id: str
) -> Owner | None:
    """Get owner from database using bot config."""
    cfg = load_config(bot_id)
    result = await session.execute(
        select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
    )
    return result.scalar_one_or_none()


async def save_services_to_db(
    session: AsyncSession, owner: Owner, services: list[dict[str, Any]]
) -> None:
    """Save services to database."""
    for svc in services:
        session.add(
            Service(
                owner_id=owner.id,
                name=svc["name"],
                duration_minutes=svc["duration"],
                price=svc["price"],
            )
        )
    await session.commit()


async def save_employee_to_db(
    session: AsyncSession, owner: Owner, name: str
) -> None:
    """Save employee to database."""
    session.add(Employee(owner_id=owner.id, name=name.title()))
    await session.commit()


async def save_hours_to_db(
    session: AsyncSession, owner: Owner, hours: list[tuple[str, str, str]]
) -> None:
    """Save schedule hours to database."""
    day_map = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}
    for h in hours:
        day_name, start_str, end_str = h
        session.add(
            Schedule(
                owner_id=owner.id,
                day_of_week=day_map[day_name],
                start_time=time.fromisoformat(start_str),
                end_time=time.fromisoformat(end_str),
            )
        )
    await session.commit()


async def save_location_to_db(
    session: AsyncSession, owner: Owner, name: str
) -> None:
    """Save location to database."""
    session.add(Location(owner_id=owner.id, name=name, address=name))
    await session.commit()


async def mark_onboarding_complete(
    session: AsyncSession, owner: Owner, bot_id: str
) -> None:
    """Mark onboarding as complete in database and config."""
    owner.onboarding_complete = True
    await session.commit()

    # Sync to config.toml
    config_path = Path(f"config/{bot_id}.toml")
    if not config_path.exists():
        config_path = Path("config/config.toml")
    raw = toml.load(config_path)
    raw.setdefault("owner", {})["onboarding_complete"] = True
    atomic_toml_write(config_path, raw)


async def apply_template_to_config(
    template_name: str, bot_id: str, sessionmaker
) -> bool:
    """Apply template to config and sync to database."""
    try:
        template_data = load_template(template_name)
    except FileNotFoundError:
        return False

    path = Path(f"config/{bot_id}.toml")
    if not path.exists():
        path = Path("config/config.toml")
    raw = toml.load(path)
    raw = merge_template_additive(template_data, raw)
    raw["bot"]["template"] = template_name
    atomic_toml_write(path, raw)

    if sessionmaker:
        async with sessionmaker() as db_session:
            await sync_config_to_db(load_config(bot_id), db_session)
    return True


async def get_available_templates() -> list[str]:
    """Get list of available templates."""
    return list_templates()


def validate_service_input(text: str) -> tuple[str, int, float] | None:
    """Validate and parse service input: 'Name duration price'."""
    parts = text.rsplit(" ", 2)
    if len(parts) != 3:
        return None
    name, dur_str, price_str = parts
    if not dur_str.isdigit():
        return None
    try:
        price = float(price_str)
    except ValueError:
        return None
    return name, int(dur_str), price


def validate_hours_input(text: str) -> tuple[str, str, str] | str | None:
    """Validate and parse hours input: 'day HH:MM HH:MM'.
    
    Returns:
        tuple(day, start_str, end_str) if valid
        "format" if invalid format
        "day" if invalid day
        "time" if invalid time format
        "order" if start >= end
        None for other errors
    """
    parts = text.split()
    if len(parts) != 3:
        return "format"
    day, start_str, end_str = parts
    valid_days = {"pon", "uto", "sre", "čet", "pet", "sub", "ned"}
    if day not in valid_days:
        return "day"
    try:
        start = time.fromisoformat(start_str)
        end = time.fromisoformat(end_str)
    except ValueError:
        return "time"
    if start >= end:
        return "order"
    return day, start_str, end_str


async def convert_price_to_base(price: float, bot_id: str) -> float:
    """Convert price to base currency."""
    from src.services.currency import convert_to_base

    cfg = load_config(bot_id)
    return await convert_to_base(price, cfg)