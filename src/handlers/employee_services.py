from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

from src.config import load_config
from src.handlers.employees import _get_owner_id
from src.models.child import Employee, EmployeeService, Owner, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def cmd_add_employee_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if len(args) != 2:
        await update.message.reply_text(
            "Koristite: /dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>"
        )
        return

    try:
        emp_id = int(args[0])
        svc_id = int(args[1])
    except ValueError:
        await update.message.reply_text("ID-evi moraju biti brojevi.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_tg_id = _get_owner_id(context)
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen u bazi.")
            return

        result = await session.execute(
            select(Employee).where(
                Employee.id == emp_id,
                Employee.owner_id == owner_obj.id,
                Employee.is_active,
            )
        )
        emp = result.scalar_one_or_none()
        if not emp:
            await update.message.reply_text(f"Zaposleni sa ID {emp_id} nije pronađen.")
            return

        result = await session.execute(
            select(Service).where(
                Service.id == svc_id,
                Service.owner_id == owner_obj.id,
                Service.is_active,
            )
        )
        svc = result.scalar_one_or_none()
        if not svc:
            await update.message.reply_text(f"Usluga sa ID {svc_id} nije pronađena.")
            return

        result = await session.execute(
            select(EmployeeService).where(
                EmployeeService.employee_id == emp_id,
                EmployeeService.service_id == svc_id,
            )
        )
        if result.scalar_one_or_none():
            await update.message.reply_text(
                f"Zaposleni '{emp.name}' već pruža uslugu '{svc.name}'."
            )
            return

        session.add(EmployeeService(employee_id=emp_id, service_id=svc_id))
        await session.commit()

    await update.message.reply_text(f"Usluga '{svc.name}' je dodata zaposlenom '{emp.name}'.")


cmd_add_employee_service_handler = CommandHandler("dodaj_uslugu_zaposlenom", cmd_add_employee_service)


async def cmd_link_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    owner_tg_id = load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id
    if not user or user.id != owner_tg_id:
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    session = sm()
    try:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
        result = await session.execute(
            select(Employee).where(
                Employee.owner_id == owner_obj.id, Employee.is_active
            )
        )
        employees = result.scalars().all()
    finally:
        await session.close()

    if not employees:
        await update.message.reply_text("Nemate registrovanih zaposlenih.")
        return

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(e.name, callback_data=f"esvc:emp:{e.id}")]
            for e in employees
        ]
    )
    await update.message.reply_text("Izaberite zaposlenog:", reply_markup=kb)


async def handle_employee_service_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    owner_tg_id = load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id
    if query.from_user.id != owner_tg_id:
        await query.answer("Samo vlasnik može da koristi ovaj meni.", show_alert=True)
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    session = sm()
    try:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        if data.startswith("esvc:emp:"):
            emp_id = int(data.split(":")[2])
            emp = await session.execute(
                select(Employee).where(
                    Employee.id == emp_id, Employee.owner_id == owner_obj.id
                )
            )
            emp_obj = emp.scalar_one_or_none()
            if not emp_obj:
                await query.edit_message_text("Zaposleni nije pronađen.")
                return
            services = await session.execute(
                select(Service).where(
                    Service.owner_id == owner_obj.id, Service.is_active
                )
            )
            services_list = services.scalars().all()
            linked = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == emp_id)
            )
            linked_ids = {ls.service_id for ls in linked.scalars().all()}
            buttons = []
            for s in services_list:
                mark = "✅ " if s.id in linked_ids else ""
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{mark}{s.name}",
                            callback_data=f"esvc:toggle:{emp_id}:{s.id}",
                        )
                    ]
                )
            buttons.append(
                [InlineKeyboardButton("🔙 Nazad", callback_data="esvc:list")]
            )
            await query.edit_message_text(
                f"Usluge za {emp_obj.name}:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return

        if data.startswith("esvc:toggle:"):
            _, _, emp_id_str, svc_id_str = data.split(":")
            emp_id = int(emp_id_str)
            svc_id = int(svc_id_str)
            emp = await session.execute(
                select(Employee).where(
                    Employee.id == emp_id, Employee.owner_id == owner_obj.id
                )
            )
            svc = await session.execute(
                select(Service).where(
                    Service.id == svc_id, Service.owner_id == owner_obj.id
                )
            )
            emp_obj = emp.scalar_one_or_none()
            svc_obj = svc.scalar_one_or_none()
            if not emp_obj or not svc_obj:
                await query.edit_message_text("Zaposleni ili usluga nije pronađena.")
                return
            existing = await session.execute(
                select(EmployeeService).where(
                    EmployeeService.employee_id == emp_id,
                    EmployeeService.service_id == svc_id,
                )
            )
            existing_row = existing.scalar_one_or_none()
            if existing_row:
                await session.delete(existing_row)
            else:
                session.add(EmployeeService(employee_id=emp_id, service_id=svc_id))
            await session.commit()

            services = await session.execute(
                select(Service).where(
                    Service.owner_id == owner_obj.id, Service.is_active
                )
            )
            services_list = services.scalars().all()
            linked = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == emp_id)
            )
            linked_ids = {ls.service_id for ls in linked.scalars().all()}
            buttons = []
            for s in services_list:
                mark = "✅ " if s.id in linked_ids else ""
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{mark}{s.name}",
                            callback_data=f"esvc:toggle:{emp_id}:{s.id}",
                        )
                    ]
                )
            buttons.append(
                [InlineKeyboardButton("🔙 Nazad", callback_data="esvc:list")]
            )
            await query.edit_message_text(
                f"Usluge za {emp_obj.name}:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return

        if data == "esvc:list":
            result = await session.execute(
                select(Employee).where(
                    Employee.owner_id == owner_obj.id, Employee.is_active
                )
            )
            employees = result.scalars().all()
            if not employees:
                await query.edit_message_text("Nemate registrovanih zaposlenih.")
                return
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(e.name, callback_data=f"esvc:emp:{e.id}")]
                    for e in employees
                ]
            )
            await query.edit_message_text("Izaberite zaposlenog:", reply_markup=kb)
            return
    finally:
        await session.close()


cmd_link_services_handler = CommandHandler("povezi_usluge", cmd_link_services)
employee_service_callback_handler = CallbackQueryHandler(
    handle_employee_service_callback, pattern=r"^esvc:"
)
