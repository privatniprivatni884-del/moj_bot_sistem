from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request

from src.father.client_metrics import (
    _parse_payload,
    aggregate_client_metrics,
    compute_client_metrics,
)


class TestAggregateClientMetrics:
    def test_empty_rows(self):
        metrics = aggregate_client_metrics([])
        assert metrics["totals"]["bots"] == 0
        assert metrics["per_bot"] == []

    def test_counts_distinct_booked_clients_per_bot(self):
        rows = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_booked", {"client_telegram_id": 2}),
        ]
        metrics = aggregate_client_metrics(rows)
        assert metrics["per_bot"] == [
            {
                "bot_id": "frizer-1",
                "clients_with_bookings": 2,
                "clients_with_cancellations": 0,
                "total_bookings": 3,
                "total_cancellations": 0,
                "cancellation_rate": 0.0,
            }
        ]
        totals = metrics["totals"]
        assert totals["clients_with_bookings"] == 2
        assert totals["total_bookings"] == 3

    def test_counts_cancelled_clients_separately(self):
        rows = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_cancelled", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_cancelled", {"client_telegram_id": 2}),
        ]
        metrics = aggregate_client_metrics(rows)
        entry = metrics["per_bot"][0]
        assert entry["clients_with_bookings"] == 1
        assert entry["clients_with_cancellations"] == 2
        assert entry["total_bookings"] == 1
        assert entry["total_cancellations"] == 2
        assert entry["cancellation_rate"] == 2.0

    def test_aggregates_multiple_bots_independently(self):
        rows = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-2", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-2", "appointment_cancelled", {"client_telegram_id": 1}),
        ]
        metrics = aggregate_client_metrics(rows)
        assert [e["bot_id"] for e in metrics["per_bot"]] == ["frizer-1", "frizer-2"]
        assert metrics["totals"]["bots"] == 2
        assert metrics["totals"]["clients_with_bookings"] == 2
        assert metrics["totals"]["clients_with_cancellations"] == 1

    def test_ignores_events_without_client_id_for_client_counts(self):
        rows = [
            ("frizer-1", "appointment_booked", {}),
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
        ]
        metrics = aggregate_client_metrics(rows)
        entry = metrics["per_bot"][0]
        assert entry["total_bookings"] == 2
        assert entry["clients_with_bookings"] == 1

    def test_cancellation_rate_none_when_no_bookings(self):
        rows = [("frizer-1", "appointment_cancelled", {"client_telegram_id": 1})]
        metrics = aggregate_client_metrics(rows)
        assert metrics["per_bot"][0]["cancellation_rate"] is None

    def test_unknown_event_types_are_ignored(self):
        rows = [("frizer-1", "unknown_event", {"client_telegram_id": 1})]
        metrics = aggregate_client_metrics(rows)
        assert metrics["per_bot"] == []
        assert metrics["totals"]["total_bookings"] == 0

    def test_industry_agnostic_payload_shape(self):
        rows = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1, "service": "Sisanje"}),
            ("stom-1", "appointment_booked", {"client_telegram_id": 5, "service": "Pregled"}),
        ]
        metrics = aggregate_client_metrics(rows)
        assert {e["bot_id"] for e in metrics["per_bot"]} == {"frizer-1", "stom-1"}


class TestParsePayload:
    def test_valid_json_dict(self):
        assert _parse_payload('{"client_telegram_id": 1}') == {"client_telegram_id": 1}

    def test_empty_string(self):
        assert _parse_payload("") == {}

    def test_invalid_json(self):
        assert _parse_payload("not-json") == {}

    def test_non_dict_json(self):
        assert _parse_payload("[1, 2]") == {}

    def test_none(self):
        assert _parse_payload(None) == {}


class TestComputeClientMetrics:
    def _mock_sessionmaker(self, rows):
        execute_result = MagicMock()
        execute_result.all.return_value = rows
        session = AsyncMock()
        session.execute.return_value = execute_result
        ctx = AsyncMock()
        ctx.__aenter__.return_value = session
        ctx.__aexit__.return_value = None
        sm = MagicMock()
        sm.return_value = ctx
        return sm, session

    async def test_queries_events_in_range(self):
        rows = [
            ("frizer-1", "appointment_booked", json.dumps({"client_telegram_id": 1})),
            ("frizer-1", "appointment_cancelled", json.dumps({"client_telegram_id": 1})),
        ]
        sm, session = self._mock_sessionmaker(rows)
        metrics = await compute_client_metrics(sm, date(2026, 8, 1), date(2026, 8, 31))
        assert session.execute.await_count == 1
        assert metrics["per_bot"][0]["clients_with_bookings"] == 1
        assert metrics["per_bot"][0]["clients_with_cancellations"] == 1

    async def test_parses_malformed_payload_gracefully(self):
        rows = [("frizer-1", "appointment_booked", "{broken")]
        sm, _ = self._mock_sessionmaker(rows)
        metrics = await compute_client_metrics(sm, date(2026, 8, 1), date(2026, 8, 31))
        assert metrics["per_bot"][0]["total_bookings"] == 1
        assert metrics["per_bot"][0]["clients_with_bookings"] == 0


class TestClientMetricsRoute:
    @patch("src.father.routes.client_metrics.compute_client_metrics")
    @patch("src.father.routes.client_metrics.get_sessionmaker")
    async def test_returns_metrics_with_dates(self, mock_sm, mock_compute):
        from src.father.routes.client_metrics import client_metrics

        mock_compute.return_value = {"per_bot": [], "totals": {"bots": 0}}
        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics?start=2026-08-01&end=2026-08-31",
            headers={"X-API-Key": "valid-key"},
            app={"db_cfg": MagicMock()},
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client_metrics(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["start"] == "2026-08-01"
        assert body["end"] == "2026-08-31"
        mock_compute.assert_awaited_once()

    @patch("src.father.routes.client_metrics.get_sessionmaker")
    async def test_unauthorized_without_key(self, mock_sm):
        from src.father.routes.client_metrics import client_metrics

        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics",
            headers={},
            app={"db_cfg": MagicMock()},
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client_metrics(request)
        assert resp.status == 401

    async def test_invalid_start_date_returns_400(self):
        from src.father.routes.client_metrics import client_metrics

        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics?start=not-a-date",
            headers={"X-API-Key": "valid-key"},
            app={"db_cfg": MagicMock()},
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client_metrics(request)
        assert resp.status == 400

    async def test_end_before_start_returns_400(self):
        from src.father.routes.client_metrics import client_metrics

        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics?start=2026-08-31&end=2026-08-01",
            headers={"X-API-Key": "valid-key"},
            app={"db_cfg": MagicMock()},
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client_metrics(request)
        assert resp.status == 400

    async def test_db_not_configured_returns_500(self):
        from src.father.routes.client_metrics import client_metrics

        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics",
            headers={"X-API-Key": "valid-key"},
            app={},
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client_metrics(request)
        assert resp.status == 500

    async def test_defaults_to_current_month(self):
        from src.father.routes.client_metrics import client_metrics

        request = make_mocked_request(
            method="GET",
            path="/api/client-metrics",
            headers={"X-API-Key": "valid-key"},
            app={"db_cfg": MagicMock()},
        )
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.father.routes.client_metrics.compute_client_metrics") as mock_compute,
            patch("src.father.routes.client_metrics.get_sessionmaker"),
        ):
            mock_compute.return_value = {"per_bot": [], "totals": {"bots": 0}}
            resp = await client_metrics(request)
        body = json.loads(resp.body)
        assert body["start"].endswith("-01")
        assert body["end"] >= body["start"]
