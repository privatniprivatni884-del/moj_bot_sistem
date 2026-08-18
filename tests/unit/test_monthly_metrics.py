from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from src.services.monthly_metrics import compute_monthly_metrics


def _scalar_result(value):
    r = MagicMock()
    r.return_value = value
    # session.scalar(...) -> value
    return value


class TestComputeMonthlyMetrics:
    async def test_aggregates_all_metrics_for_bot(self):
        # session.scalar -> question counts; session.execute -> BotEvent rows
        events = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_booked", {"client_telegram_id": 2}),
            ("frizer-1", "appointment_cancelled", {"client_telegram_id": 1}),
            ("frizer-1", "client_visit", {"client_telegram_id": 3}),
        ]
        ev_result = MagicMock()
        ev_result.all.return_value = [
            (b, t, json.dumps(p)) for b, t, p in events
        ]

        session = AsyncMock()
        session.scalar = AsyncMock(side_effect=[6, 4])  # total_q, answered_q
        session.execute = AsyncMock(return_value=ev_result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_monthly_metrics(
            sm, "frizer-1", date(2026, 8, 1), date(2026, 8, 31)
        )
        assert metrics == {
            "questions_total": 6,
            "questions_answered": 4,
            "clients_with_bookings": 2,
            "clients_with_cancellations": 1,
            "cancellation_rate": 0.5,
            "visited_not_booked": 1,
        }

    async def test_zero_metrics_when_no_events(self):
        ev_result = MagicMock()
        ev_result.all.return_value = []
        session = AsyncMock()
        session.scalar = AsyncMock(side_effect=[0, 0])
        session.execute = AsyncMock(return_value=ev_result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_monthly_metrics(
            sm, "frizer-1", date(2026, 8, 1), date(2026, 8, 31)
        )
        assert metrics["clients_with_bookings"] == 0
        assert metrics["cancellation_rate"] is None
        assert metrics["visited_not_booked"] == 0
        assert metrics["questions_total"] == 0
