from __future__ import annotations

import logging
from datetime import time

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import Employee, EmployeeSchedule, Owner

logger = logging.getLogger(__name__)

DAY_NAMES = {
    "pon": 0,
    "uto": 1,
    "sre": 2,
    "čet": 3,
    "pet": 4,
    "sub": 5,
    "ned": 6,
}

DAY_NAMES_REVERSE = {v: k for k, v in DAY_NAMES.items()}


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


def _parse_time(t: str) -> time | None:
    parts = t.split(":")
    if len(parts) != 2:
        return None
    try:
        return time(int(parts[0]), int(parts[1]))
    except (ValueError, TypeError):
        return None


async def cmd_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    args = context.args or []

    if not args:
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            result = await session.execute(
                select(Employee).where(Employee.owner_id == owner_obj.id, Employee.is_active)
            )
            employees = result.scalars().all()
        if not employees:
            await update.message.reply_text("Nema zaposlenih.")
            return
        lines = [f"{e.id}. {e.name}" for e in employees]
        await update.message.reply_text("Spisak zaposlenih:\n" + "\n".join(lines))
        return

    employee_id_str = args[0]
    if not employee_id_str.isdigit():
        await update.message.reply_text(
            "Koristi: /raspored_zaposlenog <id> [add <dan> HH:MM HH:MM | remove <entry_id>]"
        )
        return
    employee_id = int(employee_id_str)

    if len(args) == 1:
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(
                    Employee.id == employee_id,
                    Employee.owner_id == owner_obj.id,
                    Employee.is_active,
                )
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            sched_result = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == employee_id)
            )
            entries = sched_result.scalars().all()
        if not entries:
            await update.message.reply_text(
                f"Raspored za {emp.name}:\nNema definisanog rasporeda — koristi se globalni raspored."
            )
            return
        lines = [f"Raspored za {emp.name}:"]
        for e in entries:
            day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
            start_s = (
                e.start_time.strftime("%H:%M")
                if hasattr(e.start_time, "strftime")
                else str(e.start_time)
            )
            end_s = (
                e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
            )
            lines.append(f"  {day_name}: {start_s} — {end_s}")
        await update.message.reply_text("\n".join(lines))
        return

    if len(args) >= 5 and args[1] == "add":
        day_str = args[2]
        start_str = args[3]
        end_str = args[4]

        day_num = DAY_NAMES.get(day_str.lower())
        if day_num is None:
            await update.message.reply_text(
                "Nepoznat dan. Dozvoljeni: pon, uto, sre, čet, pet, sub, ned"
            )
            return

        start = _parse_time(start_str)
        end = _parse_time(end_str)
        if start is None or end is None:
            await update.message.reply_text("Nevalidan format vremena. Koristi HH:MM (npr. 09:00).")
            return

        if start >= end:
            await update.message.reply_text("Početak mora biti pre kraja.")
            return

        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(
                    Employee.id == employee_id,
                    Employee.owner_id == owner_obj.id,
                    Employee.is_active,
                )
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            entry = EmployeeSchedule(
                employee_id=employee_id,
                day_of_week=day_num,
                start_time=start,
                end_time=end,
            )
            session.add(entry)
            await session.commit()

        day_name = DAY_NAMES_REVERSE.get(day_num, str(day_num))
        await update.message.reply_text(
            f"Dodato radno vreme: {day_name} {start_str} — {end_str} za {emp.name}."
        )
        return

    if len(args) == 3 and args[1] == "remove":
        entry_id_str = args[2]
        if not entry_id_str.isdigit():
            await update.message.reply_text("ID unosa mora biti broj.")
            return
        entry_id = int(entry_id_str)

        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(
                    Employee.id == employee_id,
                    Employee.owner_id == owner_obj.id,
                    Employee.is_active,
                )
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            entry_result = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.id == entry_id)
            )
            entry = entry_result.scalar_one_or_none()
            if not entry:
                await update.message.reply_text(f"Unos sa ID {entry_id} ne postoji.")
                return
            if entry.employee_id != employee_id:
                await update.message.reply_text(
                    f"Unos sa ID {entry_id} ne pripada ovom zaposlenom."
                )
                return
            day_name = DAY_NAMES_REVERSE.get(entry.day_of_week, str(entry.day_of_week))
            start_s = (
                entry.start_time.strftime("%H:%M")
                if hasattr(entry.start_time, "strftime")
                else str(entry.start_time)
            )
            end_s = (
                entry.end_time.strftime("%H:%M")
                if hasattr(entry.end_time, "strftime")
                else str(entry.end_time)
            )
            session.delete(entry)
            await session.commit()

        await update.message.reply_text(
            f"Obrisan unos {entry_id} ({day_name} {start_s} — {end_s})."
        )
        return

    await update.message.reply_text(
        "Koristi: /raspored_zaposlenog <id> [add <dan> HH:MM HH:MM | remove <entry_id>]"
    )


schedule_handler = MessageHandler(
    filters.COMMAND & filters.Regex(r"^/raspored_zaposlenog"), cmd_employee_schedule
)
