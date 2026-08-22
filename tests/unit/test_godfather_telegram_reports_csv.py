from __future__ import annotations

import csv
import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.telegram.reports_csv import build_reports_csv, send_reports_csv


def _row(**overrides):
    base = {
        "report_date": "2026-08-22 10:00:00+00:00",
        "father_id": "father-glavni",
        "total_bots": 3,
        "active_bots": 2,
        "total_appointments": 12,
        "total_revenue": 15000.0,
        "total_clients": 8,
    }
    base.update(overrides)
    return base


class TestBuildReportsCsv:
    def test_starts_with_bom_and_has_header(self):
        out = build_reports_csv([_row()])
        assert out.startswith("\ufeff")
        first_line = out.lstrip("\ufeff").splitlines()[0]
        assert first_line == (
            "report_date,father_id,total_bots,active_bots,"
            "total_appointments,total_revenue,total_clients"
        )

    def test_empty_set_produces_header_only(self):
        out = build_reports_csv([])
        lines = out.splitlines()
        assert len(lines) == 1
        assert "report_date" in lines[0]

    def test_escapes_comma_and_quotes_in_values(self):
        out = build_reports_csv([_row(father_id='Father "Beograd", d.o.o.')])
        parsed = list(csv.reader(io.StringIO(out.lstrip("\ufeff"))))
        assert parsed[1][1] == 'Father "Beograd", d.o.o.'

    def test_row_count_matches_input(self):
        rows = [_row(father_id=f"f{i}") for i in range(5)]
        out = build_reports_csv(rows)
        assert len(out.splitlines()) == 6


class TestSendReportsCsv:
    @pytest.fixture
    def session_factory(self):
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute.return_value = result
        sm = AsyncMock()
        sm.__aenter__.return_value = session
        return MagicMock(return_value=sm)

    async def test_sends_document_via_reply_document(self, session_factory):
        mock_update = MagicMock()
        mock_update.callback_query = None
        mock_update.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=7)

        mock_update.message.reply_document.assert_awaited_once()
        kwargs = mock_update.message.reply_document.call_args[1]
        name = kwargs["filename"]
        assert name.startswith("reports_7d_")
        assert name.endswith(".csv")

    async def test_uses_callback_message_when_present(self, session_factory):
        mock_update = MagicMock()
        mock_update.callback_query.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=30)

        mock_update.callback_query.message.reply_document.assert_awaited_once()

    async def test_document_bytes_start_with_bom(self, session_factory):
        mock_update = MagicMock()
        mock_update.callback_query = None
        mock_update.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=30)

        kwargs = mock_update.message.reply_document.call_args[1]
        content = kwargs["document"]
        if isinstance(content, str):
            content = content.encode("utf-8")
        assert content.startswith(b"\xef\xbb\xbf")
