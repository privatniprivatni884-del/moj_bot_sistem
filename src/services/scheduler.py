from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass
class WorkingHours:
    day_of_week: int
    start: time
    end: time

    @property
    def duration_minutes(self) -> int:
        start_min = self.start.hour * 60 + self.start.minute
        end_min = self.end.hour * 60 + self.end.minute
        return end_min - start_min


@dataclass
class ServiceConfig:
    name: str
    duration_minutes: int
    price: float = 0.0
    buffer_minutes: int = 0


@dataclass
class Slot:
    day: date
    start: time
    end: time


@dataclass
class DayOverride:
    date: date
    is_closed: bool = True
    start: time | None = None
    end: time | None = None


def merge_working_hours(hours: list[WorkingHours]) -> list[WorkingHours]:
    grouped: dict[int, list[WorkingHours]] = {}
    for h in hours:
        grouped.setdefault(h.day_of_week, []).append(h)

    result = []
    for day, entries in grouped.items():
        sorted_h = sorted(entries, key=lambda x: x.start)
        merged = [sorted_h[0]]
        for h in sorted_h[1:]:
            if h.start <= merged[-1].end:
                merged[-1] = WorkingHours(
                    day,
                    merged[-1].start,
                    max(merged[-1].end, h.end),
                )
            else:
                merged.append(h)
        result.extend(merged)
    return result


def is_available(
    day: date,
    start: time,
    existing: list[Slot],
    hours: list[WorkingHours],
    overrides: list[DayOverride] | None = None,
    duration_minutes: int = 30,
    employee_hours: list[WorkingHours] | None = None,
) -> bool:
    hours = employee_hours if employee_hours is not None else hours
    for ov in overrides or []:
        if ov.date == day:
            if ov.is_closed:
                return False
            hours_for_day = [WorkingHours(day.weekday(), ov.start, ov.end)] if ov.start else []
            if not hours_for_day:
                return False
            wh = merge_working_hours(hours_for_day)
            return _check_slot(day, start, duration_minutes, existing, wh)

    day_hours = [h for h in hours if h.day_of_week == day.weekday()]
    if not day_hours:
        return False
    merged = merge_working_hours(day_hours)
    return _check_slot(day, start, duration_minutes, existing, merged)


def _check_slot(
    day: date,
    start: time,
    duration_minutes: int,
    existing: list[Slot],
    merged: list[WorkingHours],
) -> bool:
    slot_end = _add_time(start, duration_minutes)
    in_hours = any(h.start <= start and slot_end <= h.end for h in merged)
    if not in_hours:
        return False
    for ex in existing:
        if ex.day != day:
            continue
        if start < ex.end and slot_end > ex.start:
            return False
    return True


def generate_slots(
    day: date,
    service: ServiceConfig,
    hours: list[WorkingHours],
    existing: list[Slot],
    overrides: list[DayOverride] | None = None,
    step_minutes: int = 15,
    employee_hours: list[WorkingHours] | None = None,
) -> list[Slot]:
    step = timedelta(minutes=step_minutes)
    total = service.duration_minutes + service.buffer_minutes
    effective_hours = employee_hours if employee_hours is not None else hours

    for ov in overrides or []:
        if ov.date == day:
            if ov.is_closed:
                return []
            day_hours = [WorkingHours(day.weekday(), ov.start, ov.end)] if ov.start else []
            merged = merge_working_hours(day_hours)
            return _generate(day, service, merged, existing, step, total)

    day_hours = [h for h in effective_hours if h.day_of_week == day.weekday()]
    merged = merge_working_hours(day_hours)
    return _generate(day, service, merged, existing, step, total)


def _generate(
    day: date,
    service: ServiceConfig,
    merged: list[WorkingHours],
    existing: list[Slot],
    step: timedelta,
    total_minutes: int,
) -> list[Slot]:
    slots: list[Slot] = []
    for wh in merged:
        cursor = datetime.combine(day, wh.start)
        end_boundary = datetime.combine(day, wh.end)
        while cursor + timedelta(minutes=total_minutes) <= end_boundary:
            slot_start = cursor.time()
            slot_end = (cursor + timedelta(minutes=total_minutes)).time()
            candidate = Slot(day, slot_start, slot_end)
            if is_available(day, slot_start, existing, merged, duration_minutes=total_minutes):
                slots.append(candidate)
            cursor += step
    return slots


def _add_time(t: time, minutes: int) -> time:
    dt = datetime.combine(date.min, t) + timedelta(minutes=minutes)
    return dt.time()
