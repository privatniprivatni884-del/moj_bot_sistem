from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from src.father.visit_metrics import (
    aggregate_visit_metrics,
    compute_visit_metrics,
)


def _rows_sample():
    return [
        ("frizer-1", "client_visit", {"client_telegram_id": 1}),
        ("frizer-1", "client_visit", {"client_telegram_id": 1}),
        ("frizer-1", "client_visit", {"client_telegram_id": 2}),
        ("frizer-1", "appointment_booked", {"client_telegram_id": 2}),
        ("frizer-2", "client_visit", {"client_telegram_id": 9}),
    ]


class TestAggregateVisitMetrics:
    def test_empty_rows(self):
        metrics = aggregate_visit_metrics([])
        assert metrics["per_bot"] == []
        assert metrics["totals"] == {
            "bots": 0,
            "visited_clients": 0,
            "visited_not_booked": 0,
        }

    def test_visited_minus_booked_per_bot(self):
        metrics = aggregate_visit_metrics(_rows_sample())
        assert metrics["per_bot"] == [
            {
                "bot_id": "frizer-1",
                "visited_clients": 2,
                "booked_clients": 1,
                "visited_not_booked": 1,
            },
            {
                "bot_id": "frizer-2",
                "visited_clients": 1,
                "booked_clients": 0,
                "visited_not_booked": 1,
            },
        ]
        totals = metrics["totals"]
        assert totals["visited_clients"] == 3
        assert totals["visited_not_booked"] == 2

    def test_ignores_other_event_types(self):
        rows = [("frizer-1", "new_booking", {"client_telegram_id": 1})]
        metrics = aggregate_visit_metrics(rows)
        assert metrics["per_bot"] == []


class TestComputeVisitMetrics:
    async def test_queries_events_and_aggregates(self):
        rows = _rows_sample()
        result = MagicMock()
        result.all.return_value = [
            (bot_id, event_type, json.dumps(payload))
            for bot_id, event_type, payload in rows
        ]
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_visit_metrics(sm, date(2026, 8, 1), date(2026, 8, 18))
        assert metrics["totals"]["visited_not_booked"] == 2
