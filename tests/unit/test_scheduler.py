from __future__ import annotations

from datetime import date, time

from src.services.scheduler import (
    DayOverride,
    ServiceConfig,
    Slot,
    WorkingHours,
    generate_slots,
    is_available,
    merge_working_hours,
)


class TestWorkingHours:
    def test_create(self):
        wh = WorkingHours(day_of_week=1, start=time(9), end=time(17))
        assert wh.day_of_week == 1
        assert wh.start == time(9)
        assert wh.end == time(17)

    def test_duration_minutes(self):
        wh = WorkingHours(day_of_week=1, start=time(9), end=time(17))
        assert wh.duration_minutes == 480


class TestServiceConfig:
    def test_create(self):
        sc = ServiceConfig(name="Šišanje", duration_minutes=30, price=15.0)
        assert sc.name == "Šišanje"
        assert sc.duration_minutes == 30


class TestMergeWorkingHours:
    def test_merges_overlapping(self):
        hours = [
            WorkingHours(1, time(9), time(12)),
            WorkingHours(1, time(11), time(17)),
        ]
        merged = merge_working_hours(hours)
        assert len(merged) == 1
        assert merged[0].start == time(9)
        assert merged[0].end == time(17)

    def test_keeps_non_overlapping(self):
        hours = [
            WorkingHours(1, time(9), time(12)),
            WorkingHours(2, time(9), time(17)),
        ]
        merged = merge_working_hours(hours)
        assert len(merged) == 2

    def test_same_day_no_overlap(self):
        hours = [
            WorkingHours(1, time(9), time(12)),
            WorkingHours(1, time(13), time(17)),
        ]
        merged = merge_working_hours(hours)
        assert len(merged) == 2


class TestIsAvailable:
    def test_working_hour_available(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(10),
                [],
                [
                    WorkingHours(1, time(9), time(17)),
                ],
            )
            is True
        )

    def test_outside_working_hours(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(8),
                [],
                [
                    WorkingHours(1, time(9), time(17)),
                ],
            )
            is False
        )

    def test_overlaps_existing(self):
        existing = [
            Slot(date(2026, 7, 21), time(10), time(11)),
        ]
        assert (
            is_available(
                date(2026, 7, 21),
                time(10, 30),
                existing,
                [
                    WorkingHours(1, time(9), time(17)),
                ],
            )
            is False
        )

    def test_no_overlap_existing(self):
        existing = [
            Slot(date(2026, 7, 21), time(10), time(11)),
        ]
        assert (
            is_available(
                date(2026, 7, 21),
                time(11),
                existing,
                [
                    WorkingHours(1, time(9), time(17)),
                ],
            )
            is True
        )

    def test_closed_day(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(10),
                [],
                [
                    WorkingHours(1, time(9), time(17)),
                ],
            )
            is True
        )

    def test_weekend(self):
        sat = date(2026, 7, 25)
        assert (
            is_available(
                sat,
                time(10),
                [],
                [
                    WorkingHours(0, time(9), time(17)),
                    WorkingHours(1, time(9), time(17)),
                    WorkingHours(2, time(9), time(17)),
                    WorkingHours(3, time(9), time(17)),
                    WorkingHours(4, time(9), time(17)),
                ],
            )
            is False
        )


class TestGenerateSlots:
    def test_generates_correct_count(self):
        service = ServiceConfig("Šišanje", 30)
        hours = [WorkingHours(1, time(9), time(17))]
        slots = generate_slots(date(2026, 7, 21), service, hours, [])
        assert len(slots) == 31
        assert slots[0].start == time(9)
        assert slots[-1].start == time(16, 30)

    def test_skips_existing_slots(self):
        service = ServiceConfig("Šišanje", 30)
        hours = [WorkingHours(1, time(9), time(13))]
        existing = [Slot(date(2026, 7, 21), time(10), time(10, 30))]
        slots = generate_slots(date(2026, 7, 21), service, hours, existing)
        starts = [s.start for s in slots]
        assert time(10) not in starts
        assert time(9) in starts

    def test_buffer_respected(self):
        service = ServiceConfig("Šišanje", 30, buffer_minutes=15)
        hours = [WorkingHours(1, time(9), time(11))]
        slots = generate_slots(date(2026, 7, 21), service, hours, [])
        assert len(slots) == 6
        assert slots[0].start == time(9)
        assert slots[-1].start == time(10, 15)


class TestOverrides:
    def test_closed_override_returns_false(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(10),
                [],
                [WorkingHours(1, time(9), time(17))],
                overrides=[DayOverride(date(2026, 7, 21), is_closed=True)],
            )
            is False
        )

    def test_override_working_hours(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(10),
                [],
                [WorkingHours(1, time(9), time(17))],
                overrides=[
                    DayOverride(date(2026, 7, 21), is_closed=False, start=time(10), end=time(14))
                ],
            )
            is True
        )

    def test_override_outside_hours(self):
        assert (
            is_available(
                date(2026, 7, 21),
                time(15),
                [],
                [WorkingHours(1, time(9), time(17))],
                overrides=[
                    DayOverride(date(2026, 7, 21), is_closed=False, start=time(10), end=time(14))
                ],
            )
            is False
        )

    def test_override_opens_closed_day(self):
        sat = date(2026, 7, 25)
        assert (
            is_available(
                sat,
                time(10),
                [],
                [WorkingHours(1, time(9), time(17))],
                overrides=[DayOverride(sat, is_closed=False, start=time(9), end=time(13))],
            )
            is True
        )

    def test_generate_slots_closed_override(self):
        slots = generate_slots(
            date(2026, 7, 21),
            ServiceConfig("Test", 30),
            [WorkingHours(1, time(9), time(17))],
            [],
            overrides=[DayOverride(date(2026, 7, 21), is_closed=True)],
        )
        assert slots == []

    def test_generate_slots_override_hours(self):
        slots = generate_slots(
            date(2026, 7, 21),
            ServiceConfig("Test", 30),
            [WorkingHours(1, time(9), time(17))],
            [],
            overrides=[
                DayOverride(date(2026, 7, 21), is_closed=False, start=time(10), end=time(12))
            ],
        )
        starts = [s.start for s in slots]
        assert time(10) in starts
        assert time(9) not in starts
        assert time(12) not in starts


class TestEmployeeAware:
    def test_employee_hours_used(self):
        svc = ServiceConfig("Šišanje", 30)
        owner_hours = [WorkingHours(1, time(9), time(17))]
        emp_hours = [WorkingHours(1, time(10), time(14))]
        slots = generate_slots(date(2026, 7, 21), svc, owner_hours, [], employee_hours=emp_hours)
        starts = [s.start for s in slots]
        assert time(9) not in starts
        assert time(10) in starts
        assert time(13, 30) in starts
        assert time(14) not in starts
