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
        day_str = cleaned.get("day", "").strip()
        services_str = cleaned.get("services", "").strip()
        parsed = {
            "name": cleaned.get("name", "").strip(),
            "telegram_id": cleaned.get("telegram_id", "").strip() or None,
            "phone": cleaned.get("phone", "").strip(),
            "day": int(day_str) if day_str.isdigit() else day_str,
            "start_time": cleaned.get("start_time", "").strip(),
            "end_time": cleaned.get("end_time", "").strip(),
            "services": [s.strip() for s in services_str.split(",") if s.strip()]
            if services_str
            else [],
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
