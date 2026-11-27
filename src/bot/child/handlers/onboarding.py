from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.models.child import Owner, Schedule, Service
from src.services.guidance import resolve_role

logger = logging.getLogger(__name__)


async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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


async def on_start_wizard_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Callback za 'Počni podešavanje' dugme na welcome ekranu."""
    query = update.callback_query
    await query.answer()
    from src.handlers.guidance_owner import start_owner_wizard
    await start_owner_wizard(update, context)