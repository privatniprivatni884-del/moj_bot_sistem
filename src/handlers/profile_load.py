"""Owner command to load a business template profile into the running bot."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import toml
from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Owner
from src.profile_loader import atomic_toml_write, merge_template_additive
from src.services.onboarding import sync_config_to_db
from src.templates import list_templates, load_template

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _config_path(bot_id: str) -> Path:
    path = Path(f"config/{bot_id}.toml")
    if not path.exists():
        path = Path("config/config.toml")
    return path


async def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def cmd_profile_load(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != await _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    if not context.args:
        names = ", ".join(list_templates())
        await update.message.reply_text(
            "Unesite naziv profila: /profil <naziv>\n"
            f"Dostupni profili: {names}"
        )
        return

    name = context.args[0]
    try:
        template_data = load_template(name)
    except FileNotFoundError:
        await update.message.reply_text(
            f"Profil '{name}' ne postoji.\nDostupni: {', '.join(list_templates())}"
        )
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    path = _config_path(context.bot_data.get("_bot_id", "config"))
    try:
        raw = toml.load(path)
    except Exception:
        logger.exception("Failed to read config %s", path)
        await update.message.reply_text("Greška: ne mogu da pročitam konfiguraciju.")
        return
    if "bot" not in raw:
        await update.message.reply_text("Greška: neispravan config.")
        return

    services_before = len(raw["bot"].get("services", []))
    schedule_before = len(raw["bot"].get("schedule", []))
    locations_before = len(raw["bot"].get("locations", {}))

    raw = merge_template_additive(template_data, raw)
    raw["bot"]["template"] = name
    atomic_toml_write(path, raw)

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    added_services = len(cfg.bot.services) - services_before
    added_schedule = len(cfg.bot.schedule) - schedule_before
    added_locations = len(cfg.bot.locations) - locations_before

    async with sm() as session:
        result = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner = result.scalar_one_or_none()
        if not owner:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
        await sync_config_to_db(cfg, session)

    await update.message.reply_text(
        f"✅ Profil '{name}' učitan.\n\n"
        f"Dodato usluga: {added_services}\n"
        f"Dodato raspored dana: {added_schedule}\n"
        f"Dodato lokacija: {added_locations}\n\n"
        "Postojeće usluge/raspored nisu menjani."
    )


profile_load_handler = CommandHandler("profil", cmd_profile_load)
