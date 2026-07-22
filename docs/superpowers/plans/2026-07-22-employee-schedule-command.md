# Employee Schedule Command Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `/raspored_zaposlenog` command with subcommands for managing employee working hours.

**Architecture:** Single `MessageHandler(filters.COMMAND)` dispatches based on `context.args`. Pattern matches `src/handlers/employees.py`. Uses `EmployeeSchedule` model (exists), `_get_owner_id` helper.

**Tech Stack:** python-telegram-bot, SQLAlchemy async, existing `EmployeeSchedule` model

## Global Constraints

- Owner ID in tests: `8855637769`
- Day mapping: pon=0, uto=1, sre=2, čet=3, pet=4, sub=5, ned=6
- `context.bot_data["_sessionmaker"]` for DB access
- `load_config(context.bot_data.get("_bot_id", "config"))` for config
- Only owner can use the command
- TDD: write test first, verify fail, implement, verify pass
- Ruff must pass: `.venv/bin/ruff check src/ tests/`
- Full suite: `.venv/bin/python -m pytest -q`

---
### Task 1: RED — Write all tests

**Files:**
- Create: `tests/unit/test_employee_schedule.py`

**Interfaces:**
- Consumes: nothing yet
- Produces: test functions for each behavior, fixtures matching existing patterns

- [ ] **Step 1: Write the test file**

```python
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
        # fourth execute: session.add + session.commit mock
        session.add = AsyncMock()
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
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nepoznat dan" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_invalid_time(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "25:00", "17:00"]
        await cmd_employee_schedule(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nevalidan format" in args

    @patch("src.handlers.employee_schedule.load_config")
    async def test_add_entry_start_after_end(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1", "add", "pon", "17:00", "09:00"]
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
        session.delete = AsyncMock()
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

```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_schedule.py -v`
Expected: ModuleNotFoundError / all FAIL

---

### Task 2: GREEN — Implement the handler

**Files:**
- Create: `src/handlers/employee_schedule.py`

**Interfaces:**
- Consumes: `EmployeeSchedule` model, `_get_owner_id` pattern
- Produces: `cmd_employee_schedule(update, context)` async function, `schedule_handler` MessageHandler instance

- [ ] **Step 1: Create handler file**

```python
from __future__ import annotations

import logging
from datetime import time

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import Employee, EmployeeSchedule, Owner

logger = logging.getLogger(__name__)

DAY_NAMES = {
    "pon": 0,
    "uto": 1,
    "sre": 2,
    "čet": 3,
    "pet": 4,
    "sub": 5,
    "ned": 6,
}

DAY_NAMES_REVERSE = {v: k for k, v in DAY_NAMES.items()}


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


def _parse_time(t: str) -> time | None:
    parts = t.split(":")
    if len(parts) != 2:
        return None
    try:
        return time(int(parts[0]), int(parts[1]))
    except (ValueError, TypeError):
        return None


async def cmd_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    args = context.args or []

    # --- list employees ---
    if not args:
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            result = await session.execute(
                select(Employee).where(Employee.owner_id == owner_obj.id, Employee.is_active)
            )
            employees = result.scalars().all()
        if not employees:
            await update.message.reply_text("Nema zaposlenih.")
            return
        lines = [f"{e.id}. {e.name}" for e in employees]
        await update.message.reply_text("Spisak zaposlenih:\n" + "\n".join(lines))
        return

    employee_id_str = args[0]
    if not employee_id_str.isdigit():
        await update.message.reply_text("Koristi: /raspored_zaposlenog <id> [add <dan> HH:MM HH:MM | remove <entry_id>]")
        return
    employee_id = int(employee_id_str)

    # --- show schedule ---
    if len(args) == 1:
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(Employee.id == employee_id, Employee.owner_id == owner_obj.id, Employee.is_active)
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            sched_result = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == employee_id)
            )
            entries = sched_result.scalars().all()
        if not entries:
            await update.message.reply_text(
                f"Raspored za {emp.name}:\nNema definisanog rasporeda — koristi se globalni raspored."
            )
            return
        lines = [f"Raspored za {emp.name}:"]
        for e in entries:
            day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
            lines.append(f"  {day_name}: {e.start_time.strftime('%H:%M') if hasattr(e.start_time, 'strftime') else e.start_time} — {e.end_time.strftime('%H:%M') if hasattr(e.end_time, 'strftime') else e.end_time}")
        await update.message.reply_text("\n".join(lines))
        return

    # --- add subcommand ---
    if len(args) >= 5 and args[1] == "add":
        day_str = args[2]
        start_str = args[3]
        end_str = args[4]

        day_num = DAY_NAMES.get(day_str.lower())
        if day_num is None:
            await update.message.reply_text("Nepoznat dan. Dozvoljeni: pon, uto, sre, čet, pet, sub, ned")
            return

        start = _parse_time(start_str)
        end = _parse_time(end_str)
        if start is None or end is None:
            await update.message.reply_text("Nevalidan format vremena. Koristi HH:MM (npr. 09:00).")
            return

        if start >= end:
            await update.message.reply_text("Početak mora biti pre kraja.")
            return

        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(Employee.id == employee_id, Employee.owner_id == owner_obj.id, Employee.is_active)
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            entry = EmployeeSchedule(
                employee_id=employee_id,
                day_of_week=day_num,
                start_time=start,
                end_time=end,
            )
            session.add(entry)
            await session.commit()

        day_name = DAY_NAMES_REVERSE.get(day_num, str(day_num))
        await update.message.reply_text(
            f"Dodato radno vreme: {day_name} {start_str} — {end_str} za {emp.name}."
        )
        return

    # --- remove subcommand ---
    if len(args) == 3 and args[1] == "remove":
        entry_id_str = args[2]
        if not entry_id_str.isdigit():
            await update.message.reply_text("ID unosa mora biti broj.")
            return
        entry_id = int(entry_id_str)

        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await update.message.reply_text("Greška: vlasnik nije pronađen.")
                return
            emp_result = await session.execute(
                select(Employee).where(Employee.id == employee_id, Employee.owner_id == owner_obj.id, Employee.is_active)
            )
            emp = emp_result.scalars().first()
            if not emp:
                await update.message.reply_text(f"Zaposleni sa ID {employee_id} ne postoji.")
                return
            entry_result = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.id == entry_id)
            )
            entry = entry_result.scalar_one_or_none()
            if not entry:
                await update.message.reply_text(f"Unos sa ID {entry_id} ne postoji.")
                return
            if entry.employee_id != employee_id:
                await update.message.reply_text(f"Unos sa ID {entry_id} ne pripada ovom zaposlenom.")
                return
            day_name = DAY_NAMES_REVERSE.get(entry.day_of_week, str(entry.day_of_week))
            start_str = entry.start_time.strftime("%H:%M") if hasattr(entry.start_time, "strftime") else str(entry.start_time)
            end_str = entry.end_time.strftime("%H:%M") if hasattr(entry.end_time, "strftime") else str(entry.end_time)
            session.delete(entry)
            await session.commit()

        await update.message.reply_text(
            f"Obrisan unos {entry_id} ({day_name} {start_str} — {end_str})."
        )
        return

    await update.message.reply_text("Koristi: /raspored_zaposlenog <id> [add <dan> HH:MM HH:MM | remove <entry_id>]")


schedule_handler = MessageHandler(filters.COMMAND & filters.Regex(r"^/raspored_zaposlenog"), cmd_employee_schedule)
```

- [ ] **Step 2: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_schedule.py -v`
Expected: ALL PASS

---

### Task 3: Register handler and verify suite

**Files:**
- Modify: `src/bot/child.py`

- [ ] **Step 1: Import and register the handler**

In `src/bot/child.py`:

Add import:
```python
from src.handlers.employee_schedule import schedule_handler
```

Add registration after `list_employees_handler`:
```python
    app.add_handler(schedule_handler)
```

- [ ] **Step 2: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: ALL PASS

- [ ] **Step 3: Run ruff**

Run: `.venv/bin/ruff check src/ tests/`
Expected: "All checks passed!"

- [ ] **Step 4: Update context.md**

Mark `/raspored_zaposlenog` as done in the checklist.
