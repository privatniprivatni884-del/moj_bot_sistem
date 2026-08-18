from __future__ import annotations

from datetime import date, datetime, time, timezone

from sqlalchemy import select

from src.models.father import BotEvent

VISIT_EVENT = "client_visit"
BOOKED_EVENT = "appointment_booked"
RELEVANT_EVENTS = (VISIT_EVENT, BOOKED_EVENT)


def _parse_payload(raw: str) -> dict:
    import json

    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def aggregate_visit_metrics(rows: list[tuple[str, str, dict]]) -> dict:
    per_bot: dict[str, dict] = {}

    for bot_id, event_type, payload in rows:
        if event_type not in RELEVANT_EVENTS:
            continue
        entry = per_bot.setdefault(
            bot_id,
            {"visited": set(), "booked": set()},
        )
        client_id = payload.get("client_telegram_id")
        if client_id is None:
            continue
        if event_type == VISIT_EVENT:
            entry["visited"].add(client_id)
        elif event_type == BOOKED_EVENT:
            entry["booked"].add(client_id)

    result = []
    for bot_id in sorted(per_bot):
        entry = per_bot[bot_id]
        visited = entry["visited"]
        booked = entry["booked"]
        result.append(
            {
                "bot_id": bot_id,
                "visited_clients": len(visited),
                "booked_clients": len(booked),
                "visited_not_booked": len(visited - booked),
            }
        )

    totals = {
        "bots": len(result),
        "visited_clients": sum(e["visited_clients"] for e in result),
        "visited_not_booked": sum(e["visited_not_booked"] for e in result),
    }
    return {"per_bot": result, "totals": totals}


async def compute_visit_metrics(sm, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.event_type.in_(RELEVANT_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [
            (bot_id, event_type, _parse_payload(payload))
            for bot_id, event_type, payload in result.all()
        ]
    return aggregate_visit_metrics(rows)
