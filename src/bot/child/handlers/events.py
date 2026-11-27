from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.models.child import Employee

logger = logging.getLogger(__name__)


def _send_event_to_father(bot_id: str, event_type: str, data: dict):
    """Lazy import of send_event_to_father to allow patching in tests."""
    from src.bot.child.handlers import send_event_to_father as _send_event_to_father
    return _send_event_to_father(bot_id, event_type, data)


async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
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

    await _send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def _send_client_visit_event(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id is None:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    if context.user_data.get("_client_visit_date") == today:
        return
    context.user_data["_client_visit_date"] = today
    await _send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "client_visit",
        {
            "client_telegram_id": user.id,
            "client_name": user.first_name or "",
            "date": today,
        },
    )