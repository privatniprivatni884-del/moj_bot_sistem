from __future__ import annotations

import csv
import io
import json

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.handlers.bulk_import.core import _get_owner_id
from src.models.child import Employee, EmployeeSchedule, EmployeeService, Service


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    fmt = "csv"
    etype = "employees"
    if context.args:
        if context.args[0].lower() in ("json", "csv"):
            fmt = context.args[0].lower()
        else:
            etype = context.args[0].lower()
        if len(context.args) > 1 and context.args[1].lower() in ("json", "csv"):
            fmt = context.args[1].lower()

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    from src.handlers.bulk_import import _get_owner_db_id

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if etype == "promotions":
        from src.handlers.bulk_import import export_promotions

        async with sm() as session:
            content = await export_promotions(session, owner_id)
        if not content:
            await update.message.reply_text("Nema promocija za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_promotions.csv",
            caption="Eksportovanih promocija",
        )
        return

    if etype == "services":
        from src.handlers.bulk_import import export_services

        async with sm() as session:
            content = await export_services(session, owner_id)
        if not content:
            await update.message.reply_text("Nema usluga za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_services.csv",
            caption="Eksportovanih usluga",
        )
        return

    async with sm() as session:
        employees = await session.execute(
            select(Employee).where(Employee.owner_id == owner_id, Employee.is_active)
        )
        emps = employees.scalars().all()

        if not emps:
            await update.message.reply_text("Nema zaposlenih za export.")
            return

        emp_ids = [e.id for e in emps]

        sched_result = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id.in_(emp_ids))
        )
        all_schedules = sched_result.scalars().all()

        svc_result = await session.execute(
            select(EmployeeService.employee_id, Service.name)
            .join(Service, EmployeeService.service_id == Service.id)
            .where(EmployeeService.employee_id.in_(emp_ids))
        )
        svc_rows = svc_result.all()

        sched_by_emp: dict[int, list] = {}
        for s in all_schedules:
            sched_by_emp.setdefault(s.employee_id, []).append(s)

        svc_by_emp: dict[int, list[str]] = {}
        for emp_id, svc_name in svc_rows:
            svc_by_emp.setdefault(emp_id, []).append(svc_name)

        all_rows = []
        for emp in emps:
            schedules = sched_by_emp.get(emp.id, [])
            svc_names = svc_by_emp.get(emp.id, [])

            if not schedules:
                all_rows.append(
                    {
                        "name": emp.name,
                        "telegram_id": emp.telegram_id,
                        "phone": emp.phone,
                        "day": "",
                        "start_time": "",
                        "end_time": "",
                        "services": svc_names,
                    }
                )
            else:
                for s in schedules:
                    all_rows.append(
                        {
                            "name": emp.name,
                            "telegram_id": emp.telegram_id,
                            "phone": emp.phone,
                            "day": s.day_of_week,
                            "start_time": s.start_time.strftime("%H:%M"),
                            "end_time": s.end_time.strftime("%H:%M"),
                            "services": svc_names,
                        }
                    )

    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"]
        )
        for r in all_rows:
            tg = str(r["telegram_id"]) if r["telegram_id"] else ""
            svc = ",".join(r["services"])
            writer.writerow(
                [r["name"], tg, r["phone"], r["day"], r["start_time"], r["end_time"], svc]
            )
        content = output.getvalue().encode("utf-8")
        fname = "export_employees.csv"
    else:
        grouped: dict[str, dict] = {}
        for r in all_rows:
            name = r["name"]
            if name not in grouped:
                grouped[name] = {
                    "name": name,
                    "telegram_id": r["telegram_id"],
                    "phone": r["phone"],
                    "services": r["services"],
                    "schedule": [],
                }
            if r["day"] != "":
                grouped[name]["schedule"].append(
                    {
                        "day": r["day"],
                        "start_time": r["start_time"],
                        "end_time": r["end_time"],
                    }
                )
        content = json.dumps(list(grouped.values()), indent=2, ensure_ascii=False).encode("utf-8")
        fname = "export_employees.json"

    await update.message.reply_document(
        document=io.BytesIO(content),
        filename=fname,
        caption=f"Exportovanih zaposlenih: {len(all_rows)}",
    )
