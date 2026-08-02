from datetime import date

from src.services.recurring import generate_all_dates, generate_dates


class TestGenerateDates:
    def test_same_day(self) -> None:
        result = generate_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=0,
            end_date=date(2026, 8, 10),
        )
        assert result == [
            date(2026, 7, 27),
            date(2026, 8, 3),
            date(2026, 8, 10),
        ]

    def test_from_date_mid_series(self) -> None:
        result = generate_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=0,
            end_date=date(2026, 8, 17),
            from_date=date(2026, 8, 5),
        )
        assert result == [
            date(2026, 8, 10),
            date(2026, 8, 17),
        ]

    def test_no_dates_before_appointment(self) -> None:
        result = generate_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=0,
            end_date=date(2026, 7, 20),
        )
        assert result == []

    def test_day_of_week_tuesday(self) -> None:
        result = generate_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=1,
            end_date=date(2026, 8, 11),
        )
        assert result == [
            date(2026, 7, 28),
            date(2026, 8, 4),
            date(2026, 8, 11),
        ]

    def test_generate_all_same_as_no_from(self) -> None:
        result_all = generate_all_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=0,
            end_date=date(2026, 8, 10),
        )
        result_from = generate_dates(
            appointment_date=date(2026, 7, 27),
            day_of_week=0,
            end_date=date(2026, 8, 10),
        )
        assert result_all == result_from
        assert result_all == [
            date(2026, 7, 27),
            date(2026, 8, 3),
            date(2026, 8, 10),
        ]
