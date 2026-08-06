from __future__ import annotations

import json
from datetime import date, datetime, time, timezone

from sqlalchemy import select

from src.models.father import BotEvent

BOOKED_EVENT = "appointment_booked"
CANCELLED_EVENT = "appointment_cancelled"
BOOKED_CANCELLED_EVENTS = (BOOKED_EVENT, CANCELLED_EVENT)


def aggregate_client_metrics(rows: list[tuple[str, str, dict]]) -> dict:
    totals = {
        "bots": 0,
        "clients_with_bookings": 0,
        "clients_with_cancellations": 0,
        "total_bookings": 0,
        "total_cancellations": 0,
    }
    per_bot: dict[str, dict] = {}

    for bot_id, event_type, payload in rows:
        if event_type not in (BOOKED_EVENT, CANCELLED_EVENT):
            continue
        entry = per_bot.setdefault(
            bot_id,
            {
                "total_bookings": 0,
                "total_cancellations": 0,
                "booked_clients": set(),
                "cancelled_clients": set(),
            },
        )
        client_id = payload.get("client_telegram_id")
        if event_type == BOOKED_EVENT:
            entry["total_bookings"] += 1
            if client_id is not None:
                entry["booked_clients"].add(client_id)
        elif event_type == CANCELLED_EVENT:
            entry["total_cancellations"] += 1
            if client_id is not None:
                entry["cancelled_clients"].add(client_id)

    result = []
    for bot_id in sorted(per_bot):
        entry = per_bot[bot_id]
        booked = len(entry["booked_clients"])
        cancelled = len(entry["cancelled_clients"])
        result.append(
            {
                "bot_id": bot_id,
                "clients_with_bookings": booked,
                "clients_with_cancellations": cancelled,
                "total_bookings": entry["total_bookings"],
                "total_cancellations": entry["total_cancellations"],
                "cancellation_rate": round(cancelled / booked, 4) if booked else None,
            }
        )
        totals["clients_with_bookings"] += booked
        totals["clients_with_cancellations"] += cancelled
        totals["total_bookings"] += entry["total_bookings"]
        totals["total_cancellations"] += entry["total_cancellations"]

    totals["bots"] = len(result)
    return {"per_bot": result, "totals": totals}


def _parse_payload(payload_json: str) -> dict:
    if not payload_json:
        return {}
    try:
        data = json.loads(payload_json)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


async def compute_client_metrics(sm, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.event_type.in_(BOOKED_CANCELLED_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [(bot_id, event_type, _parse_payload(payload)) for bot_id, event_type, payload in result.all()]
    return aggregate_client_metrics(rows)
