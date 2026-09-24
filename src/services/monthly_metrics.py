from __future__ import annotations

from datetime import date, datetime, time, timezone

from sqlalchemy import func, select

from src.father.client_metrics import (
    _parse_payload,
    aggregate_client_metrics,
)
from src.father.visit_metrics import aggregate_visit_metrics
from src.models.father import BotEvent, BotQuestion

ALL_EVENTS = (
    "appointment_booked",
    "appointment_cancelled",
    "client_visit",
)


def _per_bot_entry(per_bot: list[dict], bot_id: str) -> dict | None:
    for entry in per_bot:
        if entry["bot_id"] == bot_id:
            return entry
    return None


async def compute_monthly_metrics(sm, bot_id: str, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        questions_total = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )
        questions_answered = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.answered.is_(True),
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )

        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.bot_id == bot_id,
                BotEvent.event_type.in_(ALL_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [
            (b, t, _parse_payload(p))
            for b, t, p in result.all()
        ]

    client_entry = _per_bot_entry(aggregate_client_metrics(rows)["per_bot"], bot_id)
    visit_entry = _per_bot_entry(aggregate_visit_metrics(rows)["per_bot"], bot_id)

    return {
        "questions_total": int(questions_total),
        "questions_answered": int(questions_answered),
        "clients_with_bookings": client_entry["clients_with_bookings"] if client_entry else 0,
        "clients_with_cancellations": client_entry["clients_with_cancellations"] if client_entry else 0,
        "cancellation_rate": client_entry["cancellation_rate"] if client_entry else None,
        "visited_not_booked": visit_entry["visited_not_booked"] if visit_entry else 0,
        "visited_clients": visit_entry["visited_clients"] if visit_entry else 0,
        "booked_clients": visit_entry["booked_clients"] if visit_entry else 0,
    }
