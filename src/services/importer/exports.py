from __future__ import annotations

import csv
import json
from io import StringIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.child import (
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Promotion,
    PromotionService,
    Service,
)
from src.services.importer.execute import _day_time_sort_key

try:
    from sqlalchemy.ext.asyncio import AsyncSession
except ImportError:
    AsyncSession = None  # type: ignore[assignment, misc]

DISCOUNT_TYPE_TO_SR = {
    "percent": "procenat",
    "amount": "iznos",
    "fixed_price": "cena",
}


def export_employees(session: Session, owner_id: int, fmt: str = "csv") -> str:
    emps = session.execute(select(Employee).where(Employee.owner_id == owner_id)).scalars().all()

    if not emps:
        return ""

    if fmt == "json":
        result = []
        for emp in emps:
            sched = (
                session.execute(
                    select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp.id)
                )
                .scalars()
                .all()
            )
            svcs = (
                session.execute(
                    select(Service.name)
                    .join(EmployeeService)
                    .where(EmployeeService.employee_id == emp.id)
                )
                .scalars()
                .all()
            )

            result.append(
                {
                    "name": emp.name,
                    "telegram_id": emp.telegram_id,
                    "phone": emp.phone,
                    "services": list(svcs),
                    "schedule": [
                        {
                            "day": s.day_of_week,
                            "start_time": s.start_time.strftime("%H:%M"),
                            "end_time": s.end_time.strftime("%H:%M"),
                        }
                        for s in sorted(sched, key=_day_time_sort_key)
                    ],
                }
            )
        return json.dumps(result, ensure_ascii=False, indent=2)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
    for emp in emps:
        sched = (
            session.execute(select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp.id))
            .scalars()
            .all()
        )
        svcs = (
            session.execute(
                select(Service.name)
                .join(EmployeeService)
                .where(EmployeeService.employee_id == emp.id)
            )
            .scalars()
            .all()
        )
        services_str = ",".join(svcs)

        for s in sorted(sched, key=_day_time_sort_key):
            writer.writerow(
                [
                    emp.name,
                    emp.telegram_id or "",
                    emp.phone,
                    s.day_of_week,
                    s.start_time.strftime("%H:%M"),
                    s.end_time.strftime("%H:%M"),
                    services_str,
                ]
            )

    return output.getvalue()


async def export_promotions(session: AsyncSession, owner_id: int) -> str:
    promos = (
        await session.execute(select(Promotion).where(Promotion.owner_id == owner_id))
    ).scalars().all()
    if not promos:
        return ""
    promo_ids = [p.id for p in promos]
    svc_rows = (
        await session.execute(
            select(PromotionService.promotion_id, Service.name)
            .join(Service, PromotionService.service_id == Service.id)
            .where(PromotionService.promotion_id.in_(promo_ids))
        )
    ).all()
    svc_by_promo: dict[int, list[str]] = {}
    for pid, sname in svc_rows:
        svc_by_promo.setdefault(pid, []).append(sname)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "start_date", "end_date", "discount_type", "discount_value", "services"])
    for p in promos:
        writer.writerow(
            [
                p.title,
                p.start_date.strftime("%d.%m.%Y"),
                p.end_date.strftime("%d.%m.%Y"),
                DISCOUNT_TYPE_TO_SR.get(p.discount_type, p.discount_type),
                str(p.discount_value),
                ",".join(svc_by_promo.get(p.id, [])),
            ]
        )
    return output.getvalue()


async def export_services(session: AsyncSession, owner_id: int) -> str:
    svcs = (
        await session.execute(
            select(Service).where(Service.owner_id == owner_id, Service.is_active)
        )
    ).scalars().all()
    if not svcs:
        return ""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "duration_minutes", "price"])
    for s in svcs:
        writer.writerow([s.name, s.duration_minutes, str(s.price)])
    return output.getvalue()
