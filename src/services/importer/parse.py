from __future__ import annotations

import csv
import json
from io import StringIO
from typing import Any


def parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        cleaned = {k.strip(): v.strip() if v else "" for k, v in row.items() if k is not None}
        rows.append(cleaned)
    return rows


def normalize_employee_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        day_val = row.get("day")
        if isinstance(day_val, str):
            day_str = day_val.strip()
        elif isinstance(day_val, int):
            day_str = day_val
        else:
            day_str = ""
        services_val = row.get("services") or ""
        if isinstance(services_val, str):
            services_str = services_val.strip()
            services = (
                [s.strip() for s in services_str.split(",") if s.strip()]
                if services_str
                else []
            )
        elif isinstance(services_val, list):
            services = [s.strip() if isinstance(s, str) else s for s in services_val]
        else:
            services = []
        normalized.append(
            {
                "name": (row.get("name") or "").strip(),
                "telegram_id": (row.get("telegram_id") or "").strip() or None,
                "phone": (row.get("phone") or "").strip(),
                "day": int(day_str) if isinstance(day_str, str) and day_str.isdigit() else day_str,
                "start_time": (row.get("start_time") or "").strip(),
                "end_time": (row.get("end_time") or "").strip(),
                "services": services,
            }
        )
    return normalized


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
            rows.append(
                {
                    "name": item.get("name", ""),
                    "telegram_id": item.get("telegram_id"),
                    "phone": item.get("phone", ""),
                    "day": None,
                    "start_time": None,
                    "end_time": None,
                    "services": services if isinstance(services, list) else [],
                }
            )
        else:
            for sched in schedule:
                rows.append(
                    {
                        "name": item.get("name", ""),
                        "telegram_id": item.get("telegram_id"),
                        "phone": item.get("phone", ""),
                        "day": sched.get("day"),
                        "start_time": sched.get("start_time"),
                        "end_time": sched.get("end_time"),
                        "services": services if isinstance(services, list) else [],
                    }
                )
    return rows
