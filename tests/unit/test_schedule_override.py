from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.handlers.schedule_override import (
    cmd_delete_override,
    cmd_list_overrides,
    cmd_modify_day,
    cmd_non_working_day,
    cmd_non_working_period,
    cmd_working_day,
    delete_override_handler,
    list_overrides_handler,
    modify_day_handler,
    non_working_day_handler,
    non_working_period_handler,
    working_day_handler,
)


def _make_session(execute_result_rows: list | None = None):
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = execute_result_rows or []
    mock_result.scalar_one_or_none.return_value = execute_result_rows[0] if execute_result_rows else None
    mock_execute = AsyncMock(return_value=mock_result)
    mock_session = MagicMock(spec=AsyncSession)
    mock_session.execute = mock_execute
    return mock_session


def _make_sessionmaker(mock_session):
    sm = MagicMock()
    sm.return_value.__aenter__.return_value = mock_session
    return sm


def _make_context(mock_session):
    cfg = MagicMock()
    cfg.bot.owner_id = 123
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "config", "_sessionmaker": _make_sessionmaker(mock_session), "_owner_db_id": 1}
    return cfg, ctx


def _make_update(owner_id: int = 123):
    update = MagicMock()
    update.effective_user.id = owner_id
    update.message.text = ""
    update.message.reply_text = AsyncMock()
    return update


class TestHandlersDefined:
    def test_all_handlers_exported(self):
        assert "neradni_dan" in non_working_day_handler.commands
        assert "neradni_period" in non_working_period_handler.commands
        assert "radni_dan" in working_day_handler.commands
        assert "izmeni_dan" in modify_day_handler.commands
        assert "raspored_override" in list_overrides_handler.commands
        assert "obrisi_izuzetak" in delete_override_handler.commands


class TestNonWorkingDay:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_rejects_no_args(self):
        update = _make_update()
        self.ctx.args = []
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "Koristite" in text

    async def test_rejects_past_date(self):
        update = _make_update()
        self.ctx.args = ["2020-01-01"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "prošlost" in text

    async def test_creates_override(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "neradni dan" in text

    async def test_updates_existing_override(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        mock_existing = MagicMock()
        session = _make_session([mock_existing])
        _, ctx = _make_context(session)
        ctx.args = ["2026-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, ctx)
        session.add.assert_not_called()
        assert mock_existing.is_closed is True


class TestNonWorkingPeriod:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = _make_session([MagicMock()])
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "2026-08-17"]

    async def test_creates_multiple_overrides(self):
        update = _make_update()
        session = _make_session(None)
        self.session = session
        _, ctx = _make_context(session)
        ctx.args = ["2026-08-15", "2026-08-17"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, ctx)
        assert session.add.call_count >= 3
        text = update.message.reply_text.call_args[0][0]
        assert "dana" in text


class TestWorkingDay:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "10:00", "15:00"]

    async def test_creates_working_day(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "radni dan" in text


class TestModifyDay:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "08:00", "13:00"]

    async def test_modifies_day(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "izmenjeno" in text.lower()


class TestListOverrides:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.cfg_no_ov, self.ctx_no_ov = _make_context(_make_session([]))
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = True
        mock_ov.reason = "praznik"
        self.cfg_ov, self.ctx_ov = _make_context(_make_session([mock_ov]))

    async def test_shows_no_overrides(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg_no_ov):
            await cmd_list_overrides(update, self.ctx_no_ov)
        update.message.reply_text.assert_awaited_once_with(
            "Nema definisanih izuzetaka rasporeda."
        )

    async def test_shows_overrides(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg_ov):
            await cmd_list_overrides(update, self.ctx_ov)
        text = update.message.reply_text.call_args[0][0]
        assert "15.08.2026" in text
        assert "NE RADI" in text
        assert "praznik" in text


class TestDeleteOverride:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15"]

    async def test_deletes_override(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        self.session.execute.assert_awaited_once()
        text = update.message.reply_text.call_args[0][0]
        assert "obrisan" in text.lower()
