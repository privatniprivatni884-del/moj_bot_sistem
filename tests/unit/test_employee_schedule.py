from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import MessageHandler

from src.decorators.owner_check import require_owner
from src.handlers.employee_schedule import (
    _parse_time,
    cmd_employee_schedule,
    schedule_handler,
)


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 8855637769
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    return cfg


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _make_employee(eid: int = 1, name: str = "Marko") -> MagicMock:
    e = MagicMock()
    e.id = eid
    e.name = name
    e.is_active = True
    return e


def _make_schedule_entry(
    eid: int = 1, sid: int = 1, day: int = 0, start: str = "09:00", end: str = "17:00"
) -> MagicMock:
    e = MagicMock()
    e.id = sid
    e.employee_id = eid
    e.day_of_week = day
    e.start_time = start
    e.end_time = end
    return e


def _mock_session_with_owner(owner_result=True, scalar_result=None, first_result=None):
    session = AsyncMock()
    session.__aenter__.return_value = session

    owner_mock = MagicMock()
    owner_mock.scalar_one_or_none.return_value = MagicMock() if owner_result else None

    results = [owner_mock]
    if scalar_result is not None:
        m = MagicMock()
        m.scalars.return_value.all.return_value = scalar_result
        m.scalars.return_value.first.return_value = scalar_result[0] if scalar_result else None
        results.append(m)
    if first_result is not None:
        m = MagicMock()
        m.scalar_one_or_none.return_value = first_result
        results.append(m)

    session.execute = AsyncMock(side_effect=results)
    return session


class TestParseTime:
    def test_returns_none_when_no_colon(self):
        assert _parse_time("abc") is None
        assert _parse_time("") is None

    def test_returns_none_when_multiple_colons(self):
        assert _parse_time("09:00:00") is None

    def test_returns_time_when_valid(self):
        from datetime import time

        assert _parse_time("09:00") == time(9, 0)
        assert _parse_time("00:00") == time(0, 0)
        assert _parse_time("23:59") == time(23, 59)


class TestCmdEmployeeSchedule:
    # --- list (no args) ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_list_shows_employees(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        emp1 = _make_employee(1, "Marko")
        emp2 = _make_employee(2, "Milena")
        session = _mock_session_with_owner(scalar_result=[emp1, emp2])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "1. Marko" in args
        assert "2. Milena" in args

    # --- show schedule ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_show_schedule_with_entries(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1"]
        emp = _make_employee(1, "Marko")
        entry1 = _make_schedule_entry(1, 1, 0, "09:00", "17:00")
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = emp
        sched_mock = MagicMock()
        sched_mock.scalars.return_value.all.return_value = [entry1]
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, sched_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Marko" in args
        assert "pon" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_show_schedule_empty(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1"]
        emp = _make_employee(1, "Marko")
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = emp
        sched_mock = MagicMock()
        sched_mock.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, sched_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nema definisanog rasporeda" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_show_schedule_unknown_employee(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["999"]
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = None
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "ne postoji" in args

    # --- add subcommand ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_valid(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "09:00", "17:00"]
        emp = _make_employee(1, "Marko")
        session = _mock_session_with_owner(
            scalar_result=[emp],
        )
        session.add = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        session.add.assert_called_once()
        session.commit.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Dodato" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_invalid_day(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "xyz", "09:00", "17:00"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nepoznat dan" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_invalid_time(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "25:00", "17:00"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nevalidan format" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_start_after_end(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "17:00", "09:00"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Početak mora biti pre kraja" in args

    # --- remove subcommand ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_valid(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "remove", "3"]
        emp = _make_employee(1, "Marko")
        entry = _make_schedule_entry(1, 3, 0, "09:00", "17:00")
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = emp
        entry_mock = MagicMock()
        entry_mock.scalar_one_or_none.return_value = entry
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, entry_mock])
        session.delete = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        session.delete.assert_called_once()
        session.commit.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Obrisan" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_wrong_employee(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "remove", "3"]
        emp = _make_employee(1, "Marko")
        entry = _make_schedule_entry(2, 3, 0, "09:00", "17:00")
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = emp
        entry_mock = MagicMock()
        entry_mock.scalar_one_or_none.return_value = entry
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, entry_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "ne pripada" in args

    # --- auth ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_not_owner_rejected(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await require_owner(cmd_employee_schedule)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    # --- db not available ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_db_not_available(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    # --- list edge cases ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_list_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=False)
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    @patch("src.handlers.employee_schedule.load_config")
    async def test_list_no_employees(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(scalar_result=[])
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nema zaposlenih" in args

    # --- show schedule edge cases ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_invalid_employee_id(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["abc"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_show_schedule_owner_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1"]
        session = _mock_session_with_owner(owner_result=False)
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    # --- fallback ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_unknown_subcommand(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "unknown"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi" in args

    # --- add edge cases ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "09:00", "17:00"]
        session = _mock_session_with_owner(owner_result=False)
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_employee_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["999", "add", "pon", "09:00", "17:00"]
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = None
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock])
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "ne postoji" in args

    # --- remove edge cases ---

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_invalid_id(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "remove", "abc"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("ID unosa mora biti broj.")

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_owner_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "remove", "3"]
        session = _mock_session_with_owner(owner_result=False)
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_employee_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["999", "remove", "3"]
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = None
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock])
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "ne postoji" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_remove_entry_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "remove", "999"]
        emp = _make_employee(1, "Marko")
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock = MagicMock()
        emp_mock.scalars.return_value.first.return_value = emp
        entry_mock = MagicMock()
        entry_mock.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, entry_mock])
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "ne postoji" in args


class TestHandlerDefinition:
    def test_handler_registered(self):
        assert isinstance(schedule_handler, MessageHandler)
