from __future__ import annotations

import csv
import json
import re
import secrets
from datetime import UTC, date, datetime, time
from io import StringIO
from typing import TYPE_CHECKING, Any, TypedDict

from sqlalchemy import delete, select

from src.models.child import Appointment, Employee, ImportAppointmentLog, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
VALID_STATUSES = {"confirmed", "cancelled"}


class ImportAppointmentRow(TypedDict, total=False):
    client_name: str
    client_phone: str | None
    client_telegram_id: int | None
    service_name: str
    employee_name: str | None
    date: str
    start_time: str
    end_time: str
    location: str | None
    extra_data: dict
    status: str


def parse_appointment_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        row = {k.strip(): (v.strip() if v else "") for k, v in row.items()}
        extra = row.get("extra_data", "").strip()
        parsed_extra = {}
        if extra:
            try:
                parsed_extra = json.loads(extra)
            except (json.JSONDecodeError, ValueError):
                parsed_extra = {}
        tg_id = row.get("client_telegram_id", "").strip()
        parsed = {
            "client_name": row.get("client_name", "").strip(),
            "client_phone": row.get("client_phone", "").strip() or None,
            "client_telegram_id": int(tg_id)
            if tg_id and tg_id.isdigit()
            else (tg_id if tg_id else None),
            "service_name": row.get("service_name", "").strip(),
            "employee_name": row.get("employee_name", "").strip() or None,
            "date": row.get("date", "").strip(),
            "start_time": row.get("start_time", "").strip(),
            "end_time": row.get("end_time", "").strip(),
            "location": row.get("location", "").strip() or None,
            "extra_data": parsed_extra,
            "status": row.get("status", "confirmed").strip().lower(),
        }
        rows.append(parsed)
    return rows


def parse_appointment_json(content: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise ValueError("Nevalidan JSON format.")
    if not isinstance(data, list):
        raise ValueError("JSON mora biti niz objekata.")
    rows = []
    for item in data:
        extra = item.get("extra_data") or {}
        tg_id = item.get("client_telegram_id")
        rows.append(
            {
                "client_name": item.get("client_name", ""),
                "client_phone": item.get("client_phone") or None,
                "client_telegram_id": int(tg_id)
                if isinstance(tg_id, (int, str)) and str(tg_id).isdigit()
                else None,
                "service_name": item.get("service_name", ""),
                "employee_name": item.get("employee_name") or None,
                "date": item.get("date", ""),
                "start_time": item.get("start_time", ""),
                "end_time": item.get("end_time", ""),
                "location": item.get("location") or None,
                "extra_data": extra if isinstance(extra, dict) else {},
                "status": item.get("status", "confirmed").lower(),
            }
        )
    return rows


async def validate_appointment_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
) -> tuple[list[dict[str, Any]], list[dict], list[dict]]:
    all_errors: list[dict] = []
    all_conflicts: list[dict] = []

    async with sm() as session:
        svc_result = await session.execute(select(Service).where(Service.owner_id == owner_id))
        services = {r.name.lower(): r for r in svc_result.scalars().all()}
        emp_result = await session.execute(select(Employee).where(Employee.owner_id == owner_id))
        employees = {r.name.lower(): r for r in emp_result.scalars().all()}

        for idx, row in enumerate(rows):
            row_num = idx + 1
            errors: list[dict] = []

            if not row.get("client_name"):
                errors.append(
                    {
                        "row": row_num,
                        "field": "client_name",
                        "value": row.get("client_name", ""),
                        "message": "Ime klijenta je obavezno.",
                    }
                )

            svc_name = row.get("service_name", "").lower()
            if not svc_name:
                errors.append(
                    {
                        "row": row_num,
                        "field": "service_name",
                        "value": row.get("service_name", ""),
                        "message": "Naziv usluge je obavezan.",
                    }
                )
            elif svc_name not in services:
                errors.append(
                    {
                        "row": row_num,
                        "field": "service_name",
                        "value": row.get("service_name", ""),
                        "message": f"Usluga '{row['service_name']}' ne postoji u ponudi.",
                    }
                )

            emp_name = row.get("employee_name")
            if emp_name and emp_name.lower() not in employees:
                errors.append(
                    {
                        "row": row_num,
                        "field": "employee_name",
                        "value": emp_name,
                        "message": f"Zaposleni '{emp_name}' ne postoji.",
                    }
                )

            d = row.get("date", "")
            if not d or not DATE_RE.match(d):
                errors.append(
                    {
                        "row": row_num,
                        "field": "date",
                        "value": d,
                        "message": "Nevalidan datum. Koristi YYYY-MM-DD.",
                    }
                )

            st = row.get("start_time", "")
            et = row.get("end_time", "")
            if not TIME_RE.match(st):
                errors.append(
                    {
                        "row": row_num,
                        "field": "start_time",
                        "value": st,
                        "message": "Nevalidno početno vreme. Koristi HH:MM.",
                    }
                )
            if not TIME_RE.match(et):
                errors.append(
                    {
                        "row": row_num,
                        "field": "end_time",
                        "value": et,
                        "message": "Nevalidno krajnje vreme. Koristi HH:MM.",
                    }
                )
            if TIME_RE.match(st) and TIME_RE.match(et):
                h1, m1 = map(int, st.split(":"))
                h2, m2 = map(int, et.split(":"))
                if h1 > h2 or (h1 == h2 and m1 >= m2):
                    errors.append(
                        {
                            "row": row_num,
                            "field": "end_time",
                            "value": et,
                            "message": "Krajnje vreme mora biti posle početnog.",
                        }
                    )

            status = row.get("status", "confirmed")
            if status not in VALID_STATUSES:
                errors.append(
                    {
                        "row": row_num,
                        "field": "status",
                        "value": status,
                        "message": "Status mora biti 'confirmed' ili 'cancelled'.",
                    }
                )

            tg = row.get("client_telegram_id")
            if tg is not None:
                try:
                    int(tg)
                except (ValueError, TypeError):
                    errors.append(
                        {
                            "row": row_num,
                            "field": "client_telegram_id",
                            "value": str(tg),
                            "message": "Telegram ID mora biti broj.",
                        }
                    )

            if errors:
                all_errors.extend(errors)
                continue

            svc = services.get(svc_name)
            if svc and DATE_RE.match(d) and TIME_RE.match(st):
                year, month, day_num = map(int, d.split("-"))
                h, m = map(int, st.split(":"))
                dt_start = datetime(year, month, day_num, h, m)
                existing = await session.execute(
                    select(Appointment).where(
                        Appointment.owner_id == owner_id,
                        Appointment.service_id == svc.id,
                        Appointment.start_time == dt_start,
                        Appointment.status == "confirmed",
                    )
                )
                if existing.scalar_one_or_none():
                    all_conflicts.append(
                        {
                            "row": row_num,
                            "message": f"Termin za {row['client_name']} — {row['service_name']} {d} u {st} već postoji.",
                        }
                    )

        valid_rows = [
            r for i, r in enumerate(rows) if not any(e["row"] == i + 1 for e in all_errors)
        ]

    return valid_rows, all_errors, all_conflicts


async def import_appointments(
    valid_rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
    log_id: int | None = None,
) -> tuple[list[int], list[dict]]:
    async with sm() as session:
        svc_result = await session.execute(select(Service).where(Service.owner_id == owner_id))
        services = {r.name.lower(): r for r in svc_result.scalars().all()}
        emp_result = await session.execute(select(Employee).where(Employee.owner_id == owner_id))
        employees = {r.name.lower(): r for r in emp_result.scalars().all()}

        created_ids: list[int] = []
        errors: list[dict] = []

        for row in valid_rows:
            svc = services.get(row["service_name"].lower())
            if svc is None:
                errors.append(
                    {
                        "row": 0,
                        "field": "service_name",
                        "value": row.get("service_name", ""),
                        "message": f"Usluga '{row.get('service_name', '')}' ne postoji.",
                    }
                )
                continue

            emp = None
            emp_name = row.get("employee_name")
            if emp_name:
                emp = employees.get(emp_name.lower())

            appointment = Appointment(
                owner_id=owner_id,
                service_id=svc.id,
                employee_id=emp.id if emp else None,
                client_telegram_id=row.get("client_telegram_id"),
                client_name=row["client_name"],
                client_phone=row.get("client_phone", ""),
                appointment_date=date.fromisoformat(row["date"]),
                start_time=time.fromisoformat(row["start_time"]),
                end_time=time.fromisoformat(row["end_time"]),
                status=row.get("status", "confirmed"),
                cancellation_code=secrets.token_hex(32),
                location=row.get("location", ""),
                notes=json.dumps(row.get("extra_data", {}), ensure_ascii=False),
            )
            session.add(appointment)
            await session.flush()
            created_ids.append(appointment.id)

        if log_id is not None:
            log_result = await session.execute(
                select(ImportAppointmentLog).where(ImportAppointmentLog.id == log_id)
            )
            log_entry = log_result.scalar_one_or_none()
            if log_entry:
                log_entry.imported_appointment_ids = ",".join(str(i) for i in created_ids)
                log_entry.imported_appointments = len(created_ids)
                log_entry.status = "completed"

        await session.commit()
        return created_ids, errors


async def undo_import(
    log_id: int,
    sm: async_sessionmaker,
) -> int:
    async with sm() as session:
        log_result = await session.execute(
            select(ImportAppointmentLog).where(ImportAppointmentLog.id == log_id)
        )
        log_entry = log_result.scalar_one_or_none()
        if log_entry is None or log_entry.reverted_at is not None:
            return 0

        ids_str = log_entry.imported_appointment_ids
        if not ids_str:
            return 0

        ids = [int(x.strip()) for x in ids_str.split(",") if x.strip()]
        if not ids:
            return 0

        result = await session.execute(delete(Appointment).where(Appointment.id.in_(ids)))
        count = result.rowcount

        log_entry.reverted_at = datetime.now(UTC).replace(tzinfo=None)
        log_entry.status = "reverted"

        await session.commit()
        return count
