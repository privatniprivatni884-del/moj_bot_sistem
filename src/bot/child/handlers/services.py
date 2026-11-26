from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.models.child import Employee, Owner, Schedule, Service

logger = logging.getLogger(__name__)


async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Check if onboarding is complete; if not, start wizard."""
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return

        # 1. Brza provera: DB flag
        if owner.onboarding_complete:
            return

        # 2. Fallback implicit: usluge + radno vreme
        has_service = await session.execute(
            select(Service.id).where(Service.owner_id == owner_id).limit(1)
        )
        has_schedule = await session.execute(
            select(Schedule.id).where(Schedule.owner_id == owner_id).limit(1)
        )
        if has_service.scalar_one_or_none() is not None and has_schedule.scalar_one_or_none() is not None:
            owner.onboarding_complete = True
            await session.commit()
            return

        # 3. Pokreće wizard
        from src.handlers.guidance_owner import start_owner_wizard

        await start_owner_wizard(update, context)


async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
    """Activate employee invite code and link telegram_id."""
    sm = context.bot_data.get("_sessionmaker")
    user = update.effective_user
    if not sm or not user:
        return

    async with sm() as session:
        result = await session.execute(select(Employee).where(Employee.invite_code == code))
        emp = result.scalar_one_or_none()
        if not emp:
            logger.warning("Unknown or used employee invite code: %s", code)
            return
        if emp.telegram_id is None:
            emp.telegram_id = user.id
        emp.invite_code = None
        await session.commit()
        employee_name = emp.name

    from src.bot.child.handlers import send_event_to_father

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def _send_client_visit_event(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send client visit event to father bot (once per day per user)."""
    user = update.effective_user
    if not user or user.id is None:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    if context.user_data and context.user_data.get("_client_visit_date") == today:
        return
    if context.user_data:
        context.user_data["_client_visit_date"] = today
    from src.bot.child.handlers import send_event_to_father

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "client_visit",
        {
            "client_telegram_id": user.id,
            "client_name": user.first_name or "",
            "date": today,
        },
    )
