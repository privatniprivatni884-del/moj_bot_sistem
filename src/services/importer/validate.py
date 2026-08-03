from __future__ import annotations

import re
from datetime import date as _date
from datetime import datetime
from typing import Any

from sqlalchemy import select

from src.models.child import Service

try:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
except ImportError:
    AsyncSession = None  # type: ignore[assignment, misc]
    async_sessionmaker = None  # type: ignore[assignment, misc]

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

ImportError = dict[str, Any]

DISCOUNT_TYPES = {
    "procenat": "percent",
    "iznos": "amount",
    "cena": "fixed_price",
    "percent": "percent",
    "amount": "amount",
    "fixed_price": "fixed_price",
}


def _parse_date_any(val: str) -> _date | None:
    val = (val or "").strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_discount_type(val: str) -> str | None:
    return DISCOUNT_TYPES.get((val or "").strip().lower())


def _validate_time(val: str, field: str, row_idx: int) -> list[ImportError]:
    errors = []
    if not val:
        errors.append(
            {
                "row": row_idx,
                "field": field,
                "value": val,
                "message": "Vreme je obavezno.",
                "hint": "Unesi HH:MM format (npr. 09:00)",
            }
        )
    elif not TIME_RE.match(val):
        errors.append(
            {
                "row": row_idx,
                "field": field,
                "value": val,
                "message": "Format vremena mora biti HH:MM (00:00-23:59).",
                "hint": "Primer: 09:00 ili 17:30",
            }
        )
    return errors


def validate_service_rows(
    rows: list[dict[str, Any]],
    existing: list[Service],
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    existing_lower = {s.name.strip().lower() for s in existing}
    all_errors: list[ImportError] = []
    valid_rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[ImportError] = []

        name = (row.get("name") or "").strip()
        if not name:
            errors.append(
                {
                    "row": row_num,
                    "field": "name",
                    "value": row.get("name", ""),
                    "message": "Naziv je obavezan.",
                    "hint": "Unesi naziv usluge.",
                }
            )
        elif name.lower() in seen:
            errors.append(
                {
                    "row": row_num,
                    "field": "name",
                    "value": name,
                    "message": f"Usluga '{name}' se ponavlja u fajlu.",
                }
            )
        elif name.lower() in existing_lower:
            errors.append(
                {
                    "row": row_num,
                    "field": "name",
                    "value": name,
                    "message": f"Usluga '{name}' vec postoji u ponudi.",
                }
            )

        try:
            dur = int((row.get("duration_minutes") or "").strip())
            if dur <= 0:
                raise ValueError
        except ValueError:
            dur = 0
            errors.append(
                {
                    "row": row_num,
                    "field": "duration_minutes",
                    "value": row.get("duration_minutes", ""),
                    "message": "Trajanje mora biti ceo broj > 0.",
                    "hint": "Primer: 30, 45, 60.",
                }
            )

        try:
            price = float((row.get("price") or "").replace(",", "."))
            if price < 0:
                raise ValueError
        except ValueError:
            price = -1.0
            errors.append(
                {
                    "row": row_num,
                    "field": "price",
                    "value": row.get("price", ""),
                    "message": "Cena mora biti broj >= 0.",
                    "hint": "Primer: 15 ili 15,50.",
                }
            )

        if errors:
            all_errors.extend(errors)
        else:
            seen.add(name.lower())
            valid_rows.append(
                {"name": name, "duration_minutes": dur, "price": round(price, 2)}
            )

    return valid_rows, all_errors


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
            errors.append(
                {
                    "row": row_num,
                    "field": "name",
                    "value": row.get("name", ""),
                    "message": "Ime je obavezno.",
                    "hint": "Unesi ime zaposlenog.",
                }
            )

        tg = row.get("telegram_id")
        if tg is not None:
            tg_str = str(tg)
            if tg_str and not tg_str.lstrip("-").isdigit():
                errors.append(
                    {
                        "row": row_num,
                        "field": "telegram_id",
                        "value": str(tg),
                        "message": "Telegram ID mora biti broj.",
                        "hint": "Unesi brojčani ID (vidi u Telegram-u).",
                    }
                )

        day = row.get("day")
        if day is not None:
            try:
                day_int = int(day)
                if day_int < 0 or day_int > 6:
                    errors.append(
                        {
                            "row": row_num,
                            "field": "day",
                            "value": str(day),
                            "message": "Dan mora biti broj 0-6 (0=ponedeljak, 6=nedelja).",
                            "hint": "Koristi broj: 0=pon, 1=uto, 2=sre, 3=čet, 4=pet, 5=sub, 6=ned",
                        }
                    )
            except (ValueError, TypeError):
                errors.append(
                    {
                        "row": row_num,
                        "field": "day",
                        "value": str(day),
                        "message": "Dan mora biti broj.",
                        "hint": "Koristi broj 0-6.",
                    }
                )

        errors.extend(_validate_time(row.get("start_time", ""), "start_time", row_num))
        errors.extend(_validate_time(row.get("end_time", ""), "end_time", row_num))

        st = row.get("start_time", "")
        et = row.get("end_time", "")
        if st and et and TIME_RE.match(st) and TIME_RE.match(et):
            h1, m1 = map(int, st.split(":"))
            h2, m2 = map(int, et.split(":"))
            if h1 > h2 or (h1 == h2 and m1 >= m2):
                errors.append(
                    {
                        "row": row_num,
                        "field": "end_time",
                        "value": et,
                        "message": "Krajnje vreme mora biti posle početnog.",
                        "hint": f"start={st}, end={et} — zameni vrednosti.",
                    }
                )

        svc_list = row.get("services", [])
        if svc_list and known_set:
            for svc in svc_list:
                if svc.lower() not in known_set:
                    errors.append(
                        {
                            "row": row_num,
                            "field": "services",
                            "value": svc,
                            "message": f"Usluga '{svc}' ne postoji u ponudi.",
                            "hint": "Proveri ponudu.",
                        }
                    )

        if errors:
            all_errors.extend(errors)

    valid_rows = [r for i, r in enumerate(rows) if not any(e["row"] == i + 1 for e in all_errors)]

    return valid_rows, all_errors


async def validate_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker[AsyncSession],
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_id, Service.is_active)
        )
        known = result.scalars().all()
    return validate_import_rows(rows, known)


def validate_promotion_rows(
    rows: list[dict[str, Any]],
    known_services: list[Service],
    today: _date | None = None,
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    today = today or _date.today()
    known_set = {s.name.strip().lower() for s in known_services}
    all_errors: list[ImportError] = []
    valid_rows: list[dict[str, Any]] = []

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[ImportError] = []

        title = (row.get("title") or "").strip()
        if not title:
            errors.append({"row": row_num, "field": "title", "value": row.get("title", ""),
                           "message": "Naslov je obavezan.", "hint": "Unesi naslov promocije."})

        start = _parse_date_any(row.get("start_date", ""))
        if start is None:
            errors.append({"row": row_num, "field": "start_date", "value": row.get("start_date", ""),
                           "message": "Neispravan datum početka.", "hint": "Format DD.MM.YYYY ili YYYY-MM-DD."})
        elif start < today:
            errors.append({"row": row_num, "field": "start_date", "value": row.get("start_date", ""),
                           "message": "Početak promocije ne može biti u prošlosti."})

        end = _parse_date_any(row.get("end_date", ""))
        if end is None:
            errors.append({"row": row_num, "field": "end_date", "value": row.get("end_date", ""),
                           "message": "Neispravan datum kraja.", "hint": "Format DD.MM.YYYY ili YYYY-MM-DD."})
        elif start is not None and end < start:
            errors.append({"row": row_num, "field": "end_date", "value": row.get("end_date", ""),
                           "message": "Kraj mora biti posle početka.", "hint": f"start={start}, end={end} — zameni vrednosti."})

        d_type = _normalize_discount_type(row.get("discount_type", ""))
        if d_type is None:
            errors.append({"row": row_num, "field": "discount_type", "value": row.get("discount_type", ""),
                           "message": "Nepoznat tip umanjenja.", "hint": "Dozvoljeno: procenat, iznos, cena (ili percent, amount, fixed_price)."})

        try:
            d_value = float((row.get("discount_value") or "").replace(",", "."))
        except ValueError:
            d_value = -1.0
        if d_value < 0 or (d_type == "percent" and d_value > 100):
            errors.append({"row": row_num, "field": "discount_value", "value": row.get("discount_value", ""),
                           "message": "Neispravna vrednost umanjenja.", "hint": "Broj >= 0; za procenat 0-100."})

        services_str = (row.get("services") or "").strip()
        services = [s.strip() for s in services_str.split(",") if s.strip()] if services_str else []
        if not services:
            errors.append({"row": row_num, "field": "services", "value": services_str,
                           "message": "Navedi bar jednu uslugu.", "hint": "Usluge razdvoji zarezom."})
        for s in services:
            if s.lower() not in known_set:
                errors.append({"row": row_num, "field": "services", "value": s,
                               "message": f"Usluga '{s}' ne postoji u ponudi.",
                               "hint": "Proveri ponudu usluga."})

        if errors:
            all_errors.extend(errors)
        else:
            valid_rows.append({
                "title": title,
                "start_date": start,
                "end_date": end,
                "discount_type": d_type,
                "discount_value": round(d_value, 2),
                "services": services,
            })

    return valid_rows, all_errors
