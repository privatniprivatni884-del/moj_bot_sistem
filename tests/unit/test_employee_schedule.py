from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import MessageHandler

from src.handlers.employee_schedule import cmd_employee_schedule, schedule_handler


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


def _make_employee(eid: int = 1, name: str = "Marko") -> MagicMock:
    e = MagicMock()
    e.id = eid
    e.name = name
    e.is_active = True
    return e


def _make_schedule_entry(eid: int = 1, sid: int = 1, day: int = 0, start: str = "09:00", end: str = "17:00") -> MagicMock:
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
    owner_mock.scalar_one_or_none.return_value = (
        MagicMock() if owner_result else None
    )

    results = [owner_mock]
    if scalar_result is not None:
        m = MagicMock()
        m.scalars.return_value.all.return_value = scalar_result
        m.scalars.return_value.first.return_value = (
            scalar_result[0] if scalar_result else None
        )
        results.append(m)
    if first_result is not None:
        m = MagicMock()
        m.scalar_one_or_none.return_value = first_result
        results.append(m)

    session.execute = AsyncMock(side_effect=results)
    return session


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
    async def test_show_schedule_unknown_employee(self, mock_load, mock_update, mock_context, mock_cfg):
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
    async def test_remove_entry_wrong_employee(self, mock_load, mock_update, mock_context, mock_cfg):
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
        await cmd_employee_schedule(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestHandlerDefinition:
    def test_handler_registered(self):
        assert isinstance(schedule_handler, MessageHandler)
