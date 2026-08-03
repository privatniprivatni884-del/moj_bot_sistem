from __future__ import annotations

import csv
import json
from datetime import datetime, time, timezone
from io import StringIO
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.child import (
    Employee,
    EmployeeSchedule,
    EmployeeService,
    ImportLog,
    Promotion,
    PromotionService,
    Service,
)

try:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
except ImportError:
    AsyncSession = None  # type: ignore[assignment, misc]
    async_sessionmaker = None  # type: ignore[assignment, misc]

ImportError = dict[str, Any]

DISCOUNT_TYPE_TO_SR = {
    "percent": "procenat",
    "amount": "iznos",
    "fixed_price": "cena",
}


def merge_employee_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = row["name"]
        if name not in merged:
            merged[name] = {
                "name": name,
                "telegram_id": row.get("telegram_id"),
                "phone": row.get("phone", ""),
                "services": list(row.get("services", [])),
                "schedule": [],
            }
        else:
            existing = merged[name]
            if existing["telegram_id"] is None and row.get("telegram_id") is not None:
                existing["telegram_id"] = row["telegram_id"]
            if not existing["phone"] and row.get("phone"):
                existing["phone"] = row["phone"]
            for s in row.get("services", []):
                if s not in existing["services"]:
                    existing["services"].append(s)

        if row.get("day") is not None:
            merged[name]["schedule"].append(
                {
                    "day": row["day"],
                    "start_time": row.get("start_time", ""),
                    "end_time": row.get("end_time", ""),
                }
            )

    return list(merged.values())


def _day_time_sort_key(sched: Any) -> tuple:
    if isinstance(sched, dict):
        t = sched.get("start_time", "00:00")
        h, m = map(int, t.split(":")) if ":" in t else (0, 0)
        return (sched.get("day", 0), h, m)
    return (sched.day_of_week, sched.start_time.hour, sched.start_time.minute)


def import_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    mode: str = "merge",
    strict: bool = True,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"import_{len(rows)}_rows",
        format="csv",
        mode=mode,
        strict_mode=strict,
        status="pending",
    )
    session.add(log)
    session.flush()

    if mode == "replace":
        existing = (
            session.execute(select(Employee).where(Employee.owner_id == owner_id)).scalars().all()
        )
        for emp in existing:
            session.execute(
                EmployeeSchedule.__table__.delete().where(EmployeeSchedule.employee_id == emp.id)
            )
            session.execute(
                EmployeeService.__table__.delete().where(EmployeeService.employee_id == emp.id)
            )
            session.delete(emp)
        session.flush()

    known_services = (
        session.execute(select(Service).where(Service.owner_id == owner_id, Service.is_active))
        .scalars()
        .all()
    )
    known_names = {s.name.lower(): s for s in known_services}

    has_schedule_key = any("schedule" in r for r in rows)
    if has_schedule_key:
        merged = rows
    else:
        merged = merge_employee_rows(rows)
    log.total_rows = len(merged)

    errors: list[ImportError] = []
    employee_ids: list[int] = []
    schedule_ids: list[int] = []

    for emp_data in merged:
        svc_names = emp_data.get("services", [])
        if strict:
            for sn in svc_names:
                if sn.lower() not in known_names:
                    errors.append(
                        {
                            "row": 0,
                            "field": "services",
                            "value": sn,
                            "message": f"Usluga '{sn}' ne postoji u ponudi.",
                            "hint": "Proveri ponudu.",
                        }
                    )

        if errors:
            continue

        emp = Employee(
            owner_id=owner_id,
            name=emp_data["name"],
            telegram_id=emp_data.get("telegram_id"),
            phone=emp_data.get("phone", ""),
            is_active=True,
        )
        session.add(emp)
        session.flush()
        employee_ids.append(emp.id)

        for sched in sorted(emp_data.get("schedule", []), key=_day_time_sort_key):
            es = EmployeeSchedule(
                employee_id=emp.id,
                day_of_week=sched["day"],
                start_time=time(
                    int(sched["start_time"].split(":")[0]),
                    int(sched["start_time"].split(":")[1]),
                ),
                end_time=time(
                    int(sched["end_time"].split(":")[0]),
                    int(sched["end_time"].split(":")[1]),
                ),
            )
            session.add(es)
            session.flush()
            schedule_ids.append(es.id)

        for sn in svc_names:
            svc = known_names.get(sn.lower())
            if svc:
                esvc = EmployeeService(employee_id=emp.id, service_id=svc.id)
                session.add(esvc)

    session.flush()

    log.imported_employees = len(employee_ids)
    log.imported_schedules = len(schedule_ids)
    log.imported_employee_ids = json.dumps(employee_ids)
    log.imported_schedule_ids = json.dumps(schedule_ids)
    log.error_count = len(errors)
    log.errors_json = json.dumps(errors)
    log.status = "failed" if errors else "completed"
    session.flush()

    return log


def undo_import(session: Session, log: ImportLog) -> int:
    if log.reverted_at is not None:
        return 0

    if log.imported_promotion_ids:
        target = getattr(session, "sync_session", session)
        return undo_import_promotions(target, log)

    if log.imported_service_ids:
        target = getattr(session, "sync_session", session)
        return undo_import_services(target, log)

    emp_ids = json.loads(log.imported_employee_ids) if log.imported_employee_ids else []

    for eid in emp_ids:
        emp = session.get(Employee, eid)
        if emp:
            session.execute(
                EmployeeSchedule.__table__.delete().where(EmployeeSchedule.employee_id == emp.id)
            )
            session.execute(
                EmployeeService.__table__.delete().where(EmployeeService.employee_id == emp.id)
            )
            session.delete(emp)

    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()

    return len(emp_ids)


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


def import_promotion_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"promotions_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    known = {
        s.name.strip().lower(): s
        for s in session.execute(
            select(Service).where(Service.owner_id == owner_id, Service.is_active)
        ).scalars().all()
    }

    promo_ids: list[int] = []
    for row in rows:
        promo = Promotion(
            owner_id=owner_id,
            title=row["title"],
            description="",
            start_date=row["start_date"],
            end_date=row["end_date"],
            discount_type=row["discount_type"],
            discount_value=row["discount_value"],
            is_active=True,
        )
        session.add(promo)
        session.flush()
        promo_ids.append(promo.id)
        for svc_name in row["services"]:
            svc = known.get(svc_name.strip().lower())
            if svc:
                session.add(PromotionService(promotion_id=promo.id, service_id=svc.id))

    log.imported_promotions = len(promo_ids)
    log.imported_promotion_ids = json.dumps(promo_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_promotions(session: Session, log: ImportLog) -> int:
    ids = json.loads(log.imported_promotion_ids) if log.imported_promotion_ids else []
    for pid in ids:
        session.execute(PromotionService.__table__.delete().where(PromotionService.promotion_id == pid))
        promo = session.get(Promotion, pid)
        if promo:
            session.delete(promo)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)


def import_service_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"services_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    service_ids: list[int] = []
    for row in rows:
        svc = Service(
            owner_id=owner_id,
            name=row["name"],
            description="",
            duration_minutes=row["duration_minutes"],
            price=row["price"],
            is_active=True,
        )
        session.add(svc)
        session.flush()
        service_ids.append(svc.id)

    log.imported_services = len(service_ids)
    log.imported_service_ids = json.dumps(service_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_services(session: Session, log: ImportLog) -> int:
    if log.reverted_at is not None:
        return 0

    ids = json.loads(log.imported_service_ids) if log.imported_service_ids else []
    for sid in ids:
        svc = session.get(Service, sid)
        if svc:
            session.delete(svc)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)


async def import_rows_async(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker[AsyncSession],
    mode: str = "merge",
    strict: bool = True,
    filename: str = "",
) -> ImportLog:
    async with sm() as session:
        log = import_rows(session, rows, owner_id, mode=mode, strict=strict, filename=filename)
        await session.commit()
        return log


async def undo_import_async(
    log: ImportLog,
    sm: async_sessionmaker[AsyncSession],
) -> int:
    async with sm() as session:
        session.add(log)
        count = undo_import(session, log)
        await session.commit()
        return count
