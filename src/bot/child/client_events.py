"""Client/employee event-i ka father-u (debt-sweep Task 7: izdvojeno iz
handlers.py — kohezivna odgovornost; kućno size pravilo ≤400 linija).

Potpisi NE PROMIJENJENI; handlers.py RE-EXPORT-uje oba imena
(backward compat površina, `# noqa: F401` pattern kao owner_views).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.models.child import Employee
from src.services.registry_client import send_event_to_father

logger = logging.getLogger(__name__)


async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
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

    await send_event_to_father(
        bot_id,
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def _send_client_visit_event(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    user = update.effective_user
    if not user or user.id is None:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    if context.user_data and context.user_data.get("_client_visit_date") == today:
        return
    if context.user_data:
        context.user_data["_client_visit_date"] = today
    await send_event_to_father(
        bot_id,
        "client_visit",
        {
            "client_telegram_id": user.id,
            "client_name": user.first_name or "",
            "date": today,
        },
    )
