from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def cfg():
    return MagicMock()


@pytest.fixture
def mock_db():
    res = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=res)
    session.commit = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock(return_value=cm)
    with patch("src.godfather.services.get_sessionmaker", return_value=sm):
        yield sm, cm, session, res


class TestExportExperimentsCsv:
    async def test_returns_csv_string_with_headers_and_rows(self, mock_db, cfg):
        from src.godfather.services import export_experiments_csv
        from src.models.father import Experiment

        mock_exp1 = MagicMock(spec=Experiment)
        mock_exp1.id = 1
        mock_exp1.name = "exp1"
        mock_exp1.template = "tpl1"
        mock_exp1.status = "running"
        mock_exp1.variant_type = "price"
        mock_exp1.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        mock_exp1.concluded_at = None

        mock_exp2 = MagicMock(spec=Experiment)
        mock_exp2.id = 2
        mock_exp2.name = "exp2"
        mock_exp2.template = "tpl2"
        mock_exp2.status = "draft"
        mock_exp2.variant_type = "model"
        mock_exp2.created_at = datetime(2026, 1, 2, tzinfo=timezone.utc)
        mock_exp2.concluded_at = datetime(2026, 1, 3, tzinfo=timezone.utc)

        with patch("src.godfather.services.list_experiments", new=AsyncMock(return_value=[mock_exp1, mock_exp2])):
            result = await export_experiments_csv("bot1", cfg)
            reader = csv.reader(io.StringIO(result))
            rows = list(reader)
            assert rows[0] == ["id", "name", "template", "status", "variant_type", "created_at", "concluded_at"]
            assert rows[1][0] == "1"
            assert rows[1][1] == "exp1"
            assert rows[2][0] == "2"
            assert rows[2][1] == "exp2"


class TestExportBanditCsv:
    async def test_formats_bandit_allocation_history_as_csv(self, mock_db, cfg):
        from src.godfather.services import export_bandit_csv

        mock_history = {
            "experiment_id": 1,
            "variants": [
                {"variant_id": 1, "name": "control", "allocations": [
                    {"date": "2026-09-01", "probability": 0.5, "alpha": 10.0, "beta": 8.0, "method": "thompson_binary"},
                    {"date": "2026-09-02", "probability": 0.52, "alpha": 11.0, "beta": 7.5, "method": "thompson_binary"},
                ]},
                {"variant_id": 2, "name": "treatment", "allocations": [
                    {"date": "2026-09-01", "probability": 0.48, "alpha": 9.0, "beta": 9.0, "method": "thompson_binary"},
                ]},
            ]
        }

        with patch("src.godfather.services.get_bandit_allocation_history", new=AsyncMock(return_value=mock_history)):
            result = await export_bandit_csv(1, cfg)
            reader = csv.reader(io.StringIO(result))
            rows = list(reader)
            assert rows[0] == ["experiment_id", "variant_id", "variant_name", "date", "probability", "alpha", "beta", "method"]
            assert len(rows) == 4


class TestExportSequentialCsv:
    async def test_formats_sequential_test_history_as_csv(self, mock_db, cfg):
        from src.godfather.services import export_sequential_csv

        mock_history = {
            "experiment_id": 1,
            "looks": [
                {"look": 1, "date": "2026-09-01", "variant_id": 1, "variant_name": "control", "p_value": 0.03, "upper_bound": 2.18, "lower_bound": -2.18, "stopped": False, "method": "pocock", "alpha_spent": 0.029, "window_days": 7},
                {"look": 2, "date": "2026-09-08", "variant_id": 1, "variant_name": "control", "p_value": 0.02, "upper_bound": 2.18, "lower_bound": -2.18, "stopped": True, "method": "pocock", "alpha_spent": 0.029, "window_days": 14},
            ]
        }

        with patch("src.godfather.services.get_sequential_test_history", new=AsyncMock(return_value=mock_history)):
            result = await export_sequential_csv(1, cfg)
            reader = csv.reader(io.StringIO(result))
            rows = list(reader)
            assert rows[0] == ["experiment_id", "look", "date", "variant_id", "variant_name", "p_value", "upper_bound", "lower_bound", "stopped", "method", "alpha_spent", "window_days"]
            assert len(rows) == 3


class TestExportGuardrailsCsv:
    async def test_formats_guardrail_events_as_csv(self, mock_db, cfg):
        from src.godfather.services import export_guardrails_csv

        mock_events = {
            "experiment_id": 1,
            "events": [
                {"timestamp": "2026-09-01T10:00:00Z", "guardrail": "max_cost", "triggered": True, "value": 100.0, "threshold": 50.0},
                {"timestamp": "2026-09-02T10:00:00Z", "guardrail": "min_conversions", "triggered": False, "value": 10, "threshold": 5},
            ],
            "note": "Guardrail events are not currently persisted."
        }

        with patch("src.godfather.services.get_guardrail_events", new=AsyncMock(return_value=mock_events)):
            result = await export_guardrails_csv(1, cfg)
            reader = csv.reader(io.StringIO(result))
            rows = list(reader)
            assert rows[0] == ["experiment_id", "timestamp", "guardrail", "triggered", "value", "threshold", "note"]
            assert len(rows) == 3
