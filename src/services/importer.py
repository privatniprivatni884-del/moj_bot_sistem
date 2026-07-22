from __future__ import annotations

import csv
import json
import re
from datetime import time
from io import StringIO
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.child import (
    Employee,
    EmployeeSchedule,
    EmployeeService,
    ImportLog,
    Service,
)

try:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
except ImportError:
    AsyncSession = None  # type: ignore[assignment, misc]
    async_sessionmaker = None  # type: ignore[assignment, misc]

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

ImportError = dict[str, Any]


def parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        cleaned = {k.strip(): v.strip() if v else "" for k, v in row.items() if k is not None}
        day_str = cleaned.get("day", "").strip()
        services_str = cleaned.get("services", "").strip()
        parsed = {
            "name": cleaned.get("name", "").strip(),
            "telegram_id": cleaned.get("telegram_id", "").strip() or None,
            "phone": cleaned.get("phone", "").strip(),
            "day": int(day_str) if day_str.isdigit() else day_str,
            "start_time": cleaned.get("start_time", "").strip(),
            "end_time": cleaned.get("end_time", "").strip(),
            "services": [s.strip() for s in services_str.split(",") if s.strip()] if services_str else [],
        }
        rows.append(parsed)
    return rows


def parse_json(content: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise ValueError("Nevalidan JSON format.")
    if not isinstance(data, list):
        raise ValueError("JSON mora biti niz objekata.")
    rows = []
    for item in data:
        services = item.get("services") or []
        schedule = item.get("schedule") or []
        if not schedule:
            rows.append({
                "name": item.get("name", ""),
                "telegram_id": item.get("telegram_id"),
                "phone": item.get("phone", ""),
                "day": None,
                "start_time": None,
                "end_time": None,
                "services": services if isinstance(services, list) else [],
            })
        else:
            for sched in schedule:
                rows.append({
                    "name": item.get("name", ""),
                    "telegram_id": item.get("telegram_id"),
                    "phone": item.get("phone", ""),
                    "day": sched.get("day"),
                    "start_time": sched.get("start_time"),
                    "end_time": sched.get("end_time"),
                    "services": services if isinstance(services, list) else [],
                })
    return rows


def _validate_time(val: str, field: str, row_idx: int) -> list[ImportError]:
    errors = []
    if not val:
        errors.append({
            "row": row_idx, "field": field, "value": val,
            "message": "Vreme je obavezno.",
            "hint": "Unesi HH:MM format (npr. 09:00)",
        })
    elif not TIME_RE.match(val):
        errors.append({
            "row": row_idx, "field": field, "value": val,
            "message": "Format vremena mora biti HH:MM (00:00-23:59).",
            "hint": "Primer: 09:00 ili 17:30",
        })
    return errors


def validate_import_rows(
    rows: list[dict[str, Any]],
    known_services: list[Service],
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    known_set = {s.name.lower() for s in known_services}
    all_errors: list[ImportError] = []

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[ImportError] = []

        if not row.get("name"):
            errors.append({
                "row": row_num, "field": "name", "value": row.get("name", ""),
                "message": "Ime je obavezno.",
                "hint": "Unesi ime zaposlenog.",
            })

        tg = row.get("telegram_id")
        if tg is not None:
            tg_str = str(tg)
            if tg_str and not tg_str.lstrip("-").isdigit():
                errors.append({
                    "row": row_num, "field": "telegram_id", "value": str(tg),
                    "message": "Telegram ID mora biti broj.",
                    "hint": "Unesi brojčani ID (vidi u Telegram-u).",
                })

        day = row.get("day")
        if day is not None:
            try:
                day_int = int(day)
                if day_int < 0 or day_int > 6:
                    errors.append({
                        "row": row_num, "field": "day", "value": str(day),
                        "message": "Dan mora biti broj 0-6 (0=ponedeljak, 6=nedelja).",
                        "hint": "Koristi broj: 0=pon, 1=uto, 2=sre, 3=čet, 4=pet, 5=sub, 6=ned",
                    })
            except (ValueError, TypeError):
                errors.append({
                    "row": row_num, "field": "day", "value": str(day),
                    "message": "Dan mora biti broj.",
                    "hint": "Koristi broj 0-6.",
                })

        errors.extend(_validate_time(row.get("start_time", ""), "start_time", row_num))
        errors.extend(_validate_time(row.get("end_time", ""), "end_time", row_num))

        st = row.get("start_time", "")
        et = row.get("end_time", "")
        if st and et and TIME_RE.match(st) and TIME_RE.match(et):
            h1, m1 = map(int, st.split(":"))
            h2, m2 = map(int, et.split(":"))
            if h1 > h2 or (h1 == h2 and m1 >= m2):
                errors.append({
                    "row": row_num, "field": "end_time", "value": et,
                    "message": "Krajnje vreme mora biti posle početnog.",
                    "hint": f"start={st}, end={et} — zameni vrednosti.",
                })

        svc_list = row.get("services", [])
        if svc_list and known_set:
            for svc in svc_list:
                if svc.lower() not in known_set:
                    errors.append({
                        "row": row_num, "field": "services", "value": svc,
                        "message": f"Usluga '{svc}' ne postoji u ponudi.",
                        "hint": "Proveri ponudu.",
                    })

        if errors:
            all_errors.extend(errors)

    valid_rows = [r for i, r in enumerate(rows) if not any(
        e["row"] == i + 1 for e in all_errors
    )]

    return valid_rows, all_errors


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
            merged[name]["schedule"].append({
                "day": row["day"],
                "start_time": row.get("start_time", ""),
                "end_time": row.get("end_time", ""),
            })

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
        existing = session.execute(
            select(Employee).where(Employee.owner_id == owner_id)
        ).scalars().all()
        for emp in existing:
            session.execute(
                EmployeeSchedule.__table__.delete().where(
                    EmployeeSchedule.employee_id == emp.id
                )
            )
            session.execute(
                EmployeeService.__table__.delete().where(
                    EmployeeService.employee_id == emp.id
                )
            )
            session.delete(emp)
        session.flush()

    known_services = session.execute(
        select(Service).where(
            Service.owner_id == owner_id, Service.is_active
        )
    ).scalars().all()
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
                    errors.append({
                        "row": 0, "field": "services", "value": sn,
                        "message": f"Usluga '{sn}' ne postoji u ponudi.",
                        "hint": "Proveri ponudu.",
                    })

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

    emp_ids = json.loads(log.imported_employee_ids) if log.imported_employee_ids else []

    for eid in emp_ids:
        emp = session.get(Employee, eid)
        if emp:
            session.execute(
                EmployeeSchedule.__table__.delete().where(
                    EmployeeSchedule.employee_id == emp.id
                )
            )
            session.execute(
                EmployeeService.__table__.delete().where(
                    EmployeeService.employee_id == emp.id
                )
            )
            session.delete(emp)

    from datetime import datetime, timezone
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()

    return len(emp_ids)


def export_employees(session: Session, owner_id: int, fmt: str = "csv") -> str:
    emps = session.execute(
        select(Employee).where(Employee.owner_id == owner_id)
    ).scalars().all()

    if not emps:
        return ""

    if fmt == "json":
        result = []
        for emp in emps:
            sched = session.execute(
                select(EmployeeSchedule).where(
                    EmployeeSchedule.employee_id == emp.id
                )
            ).scalars().all()
            svcs = session.execute(
                select(Service.name).join(EmployeeService).where(
                    EmployeeService.employee_id == emp.id
                )
            ).scalars().all()

            result.append({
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
            })
        return json.dumps(result, ensure_ascii=False, indent=2)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
    for emp in emps:
        sched = session.execute(
            select(EmployeeSchedule).where(
                EmployeeSchedule.employee_id == emp.id
            )
        ).scalars().all()
        svcs = session.execute(
            select(Service.name).join(EmployeeService).where(
                EmployeeService.employee_id == emp.id
            )
        ).scalars().all()
        services_str = ",".join(svcs)

        for s in sorted(sched, key=_day_time_sort_key):
            writer.writerow([
                emp.name,
                emp.telegram_id or "",
                emp.phone,
                s.day_of_week,
                s.start_time.strftime("%H:%M"),
                s.end_time.strftime("%H:%M"),
                services_str,
            ])

    return output.getvalue()


async def validate_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker[AsyncSession],
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    async with sm() as session:
        result = await session.execute(
            select(Service).where(
                Service.owner_id == owner_id, Service.is_active
            )
        )
        known = result.scalars().all()
    return validate_import_rows(rows, known)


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
        # Reload log within session
        session.add(log)
        count = undo_import(session, log)
        await session.commit()
        return count
