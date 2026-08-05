"""Owner profile completeness checklist (owner + employees)."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import (
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Location,
    Owner,
    Schedule,
    Service,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

DONE = "✅"
TODO = "❌"


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def _count(session: AsyncSession, stmt) -> int:
    result = await session.execute(stmt)
    return result.scalar_one()


async def _build_owner_section(session: AsyncSession, owner: Owner, cfg) -> list[str]:
    lines = ["🏢 Vlasnikov profil (biznis):"]

    name = (owner.business_name or "").strip()
    lines.append(f"{DONE if name else TODO} Naziv firme/biznisa")
    if not name:
        lines.append("    → Koristite /setup ili /izmeni_profil")

    phone = (owner.phone or "").strip()
    lines.append(f"{DONE if phone else TODO} Telefon")
    if not phone:
        lines.append("    → /izmeni_profil telefon")

    email = (owner.email or "").strip()
    lines.append(f"{DONE if email else TODO} Email")
    if not email:
        lines.append("    → /izmeni_profil email")

    loc = (cfg.bot.location or "").strip()
    loc_count = await _count(session, select(func.count()).select_from(Location).where(
        Location.owner_id == owner.id, Location.is_active
    ))
    has_location = bool(loc or loc_count)
    lines.append(f"{DONE if has_location else TODO} Lokacija")
    if not has_location:
        lines.append("    → /setup za dodavanje lokacija")

    service_count = await _count(
        session,
        select(func.count()).select_from(Service).where(
            Service.owner_id == owner.id, Service.is_active
        ),
    )
    lines.append(f"{DONE if service_count else TODO} Usluge ({service_count})")
    if not service_count:
        lines.append("    → /dodaj_usluga ili /setup")

    schedule_count = await _count(
        session,
        select(func.count()).select_from(Schedule).where(
            Schedule.owner_id == owner.id, Schedule.is_active
        ),
    )
    has_schedule = bool(schedule_count or cfg.bot.schedule)
    lines.append(f"{DONE if has_schedule else TODO} Radno vreme / raspored")
    if not has_schedule:
        lines.append("    → /setup ili /raspored_zaposlenog")

    lines.append("")
    return lines


async def _build_employee_section(session: AsyncSession, owner: Owner) -> list[str]:
    result = await session.execute(
        select(Employee).where(Employee.owner_id == owner.id, Employee.is_active)
    )
    employees = result.scalars().all()

    if not employees:
        return ["👥 Zaposleni: nema registrovanih zaposlenih. → /dodaj_zaposlenog", ""]

    lines = [f"👥 Zaposleni ({len(employees)}):"]
    for e in employees:
        tg_ok = e.telegram_id is not None
        phone_ok = bool((e.phone or "").strip())
        sched_count = await _count(
            session,
            select(func.count()).select_from(EmployeeSchedule).where(
                EmployeeSchedule.employee_id == e.id
            ),
        )
        svc_count = await _count(
            session,
            select(func.count()).select_from(EmployeeService).where(
                EmployeeService.employee_id == e.id
            ),
        )
        lines.append(f"  • {e.name}:")
        lines.append(f"    {DONE if tg_ok else TODO} Povezan Telegram nalog")
        lines.append(f"    {DONE if phone_ok else TODO} Telefon")
        lines.append(f"    {DONE if sched_count else TODO} Raspored ({sched_count} {'dan' if sched_count == 1 else 'dana'})")
        lines.append(f"    {DONE if svc_count else TODO} Usluge ({svc_count})")
    lines.append("")
    return lines


async def cmd_profile_completeness(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))

    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        owner_lines = await _build_owner_section(session, owner_obj, cfg)
        emp_lines = await _build_employee_section(session, owner_obj)

    lines = ["📋 Popunjenost profila", ""] + owner_lines + emp_lines
    lines.append("Zaposleni koji je povezan preko pozivnog koda: /lista_zaposlenih")
    await update.message.reply_text("\n".join(lines))


profile_completeness_handler = CommandHandler("popunjenost", cmd_profile_completeness)
