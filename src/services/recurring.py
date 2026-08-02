from __future__ import annotations

from datetime import date, timedelta


def generate_dates(
    appointment_date: date,
    day_of_week: int,
    end_date: date,
    from_date: date | None = None,
) -> list[date]:
    result: list[date] = []
    start = max(from_date, appointment_date) if from_date else appointment_date
    current = start

    days_ahead = (day_of_week - current.weekday()) % 7
    if days_ahead:
        current += timedelta(days=days_ahead)
    elif from_date and current > appointment_date and current.weekday() == day_of_week:
        current += timedelta(days=7)

    while current <= end_date:
        result.append(current)
        current += timedelta(days=7)

    return result


def generate_all_dates(
    appointment_date: date,
    day_of_week: int,
    end_date: date,
) -> list[date]:
    return generate_dates(appointment_date, day_of_week, end_date, from_date=appointment_date)
