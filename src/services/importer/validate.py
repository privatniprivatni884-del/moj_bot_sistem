from __future__ import annotations

import re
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
