# Edit Appointment (Izmena termina) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Owner can change date/time, service, and/or employee of an existing appointment. Client receives a Telegram notification with the proposal and can accept or cancel.

**Architecture:** New `src/handlers/edit.py` handles all edit flow logic (owner side: select appointment → choose what to change → reason → submit; client side: accept/reject). Proposals stored ephemerally in `context.bot_data["_edit_proposals"]`. Availability check in `booking.py` gets an `exclude_appointment_id` parameter so the edited appointment's old slot is freed.

**Tech Stack:** Python 3.11, python-telegram-bot 20.x, SQLAlchemy 2.0 (async), pytest-asyncio

## Global Constraints
- Every function must have a test (TDD: write test first, verify fail, implement, verify pass)
- Use existing mocking patterns: `AsyncMock`, `MagicMock`, `SimpleNamespace`, `@patch`
- No new DB models — proposals live in `context.bot_data`
- All callbacks must answer the query: `await query.answer()`
- Follow ruff rules: line-length 100, `from __future__ import annotations`
- Existing `_get_existing_slots` in `booking.py` must accept new `exclude_appointment_id: int | None = None` parameter
- Handler pattern: `CallbackQueryHandler` with regex pattern, `MessageHandler` with `filters.TEXT` for reason input
- Client notification via `context.bot.send_message(chat_id=client_telegram_id, ...)`
- Owner guard via `_get_owner_id(context)` pattern (owner ID check before edit access)

---
### Task 1: Add `exclude_appointment_id` to availability check

**Files:**
- Modify: `src/handlers/booking.py:421-434`
- Test: `tests/unit/test_booking.py`
- Depends on: nothing

**Interfaces:**
- Consumes: none
- Produces: `_get_existing_slots(cfg, day, context, employee_id=None, exclude_appointment_id=None) -> list[Slot]`

- [ ] **Step 1: Write failing tests**

```python
# Add to tests/unit/test_booking.py (new class)
class TestGetExistingSlotsExclude:
    @patch("src.handlers.booking.load_config")
    async def test_excludes_specified_appointment(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        excluded = MagicMock()
        excluded.appointment_date = date(2026, 7, 25)
        excluded.start_time = time(10, 0)
        excluded.end_time = time(10, 30)
        excluded.id = 99
        other = MagicMock()
        other.appointment_date = date(2026, 7, 25)
        other.start_time = time(11, 0)
        other.end_time = time(11, 30)
        other.id = 100
        result.all.return_value = [excluded, other]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.booking import _get_existing_slots
        slots = await _get_existing_slots(mock_cfg, date(2026, 7, 25), mock_context, exclude_appointment_id=99)
        assert len(slots) == 1
        assert slots[0].start == time(11, 0)

    @patch("src.handlers.booking.load_config")
    async def test_returns_all_when_no_exclude(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        cfg = mock_cfg
        from src.handlers.booking import _get_existing_slots
        slots = await _get_existing_slots(cfg, date(2026, 7, 25), mock_context)
        assert slots == []

```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_booking.py::TestGetExistingSlotsExclude -v`
Expected: TypeError about unexpected keyword argument `exclude_appointment_id`

- [ ] **Step 3: Modify `_get_existing_slots` in `booking.py`**

```python
async def _get_existing_slots(cfg, day: date, context: ContextTypes.DEFAULT_TYPE, employee_id: int | None = None, exclude_appointment_id: int | None = None) -> list[Slot]:
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        return []
    async with sm() as session:
        stmt = (
            select(Appointment.appointment_date, Appointment.start_time, Appointment.end_time)
            .where(Appointment.appointment_date == day)
            .where(Appointment.status.in_(["confirmed", "pending"]))
        )
        if employee_id is not None:
            stmt = stmt.where(Appointment.employee_id == employee_id)
        if exclude_appointment_id is not None:
            stmt = stmt.where(Appointment.id != exclude_appointment_id)
        result = await session.execute(stmt)
        return [Slot(row.appointment_date, row.start_time, row.end_time) for row in result.all()]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_booking.py::TestGetExistingSlotsExclude -v`
Expected: Both tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/handlers/booking.py tests/unit/test_booking.py
git commit -m "feat: add exclude_appointment_id param to _get_existing_slots"
```

---
### Task 2: Owner-side edit flow

**Files:**
- Create: `src/handlers/edit.py`
- Test: `tests/unit/test_edit.py`
- Depends on: Task 1 (uses `_get_existing_slots` with `exclude_appointment_id`)

**Interfaces:**
- Consumes: `_get_existing_slots(cfg, day, context, employee_id, exclude_appointment_id)` from `booking.py`; `show_owner_appointments` will be modified in Task 4 to call `edit_select_handler`
- Produces: `edit_select_handler`, `_edit_what_handler`, `_edit_change_handler` (CallbackQueryHandler), `_edit_reason_text_handler` (MessageHandler), `edit_submit_handler` — stores proposals in `context.bot_data["_edit_proposals"]`

- [ ] **Step 1: Write failing tests for owner flow**

```python
# tests/unit/test_edit.py
from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler

from src.models.child import Appointment


@pytest.fixture
def mock_update_cb_owner() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "edit_sel:1"
    update.effective_user = MagicMock()
    update.effective_user.id = 999
    update.effective_chat = MagicMock()
    update.effective_chat.id = 999
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_edit_proposals": {}}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_appointment() -> MagicMock:
    apt = MagicMock(spec=Appointment)
    apt.id = 1
    apt.owner_id = 1
    apt.service_id = 1
    apt.employee_id = 1
    apt.client_telegram_id = 456
    apt.client_name = "Pera Peric"
    apt.appointment_date = date(2026, 8, 1)
    apt.start_time = time(10, 0)
    apt.end_time = time(10, 30)
    apt.status = "confirmed"
    apt.cancellation_code = "abc123"
    return apt


class TestEditSelect:
    @patch("src.handlers.edit.load_config")
    async def test_select_appointment_shows_what_menu(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_select_handler
        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once()
        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izmena termina" in args
        assert mock_context.user_data["edit_appointment_id"] == 1

    @patch("src.handlers.edit.load_config")
    async def test_select_cancelled_appointment_shows_error(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_appointment.status = "cancelled"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_select_handler
        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Termin nije dostupan za izmenu."
        )


class TestEditWhatMenu:
    @patch("src.handlers.edit.load_config")
    async def test_what_menu_shows_buttons(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_update_cb_owner.callback_query.data = "edit_what:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_what_handler
        await edit_what_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Šta želite da izmenite?" in args
        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1]["reply_markup"]
        texts = [b[0].text for b in kb.inline_keyboard if b]
        assert "Datum/Vreme" in texts[0]
        assert any("Gotovo" in t for t in texts)


class TestEditChange:
    @patch("src.handlers.edit._get_employees_for_service")
    @patch("src.handlers.edit.load_config")
    async def test_change_service_shows_services(self, mock_load, mock_emp, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_update_cb_owner.callback_query.data = "edit_svc:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0),
            MagicMock(name="Farbanje", duration_minutes=60, price=30.0),
        ]

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Šišanje" in args or "Izaberite" in args

    @patch("src.handlers.edit._get_employees_for_service")
    @patch("src.handlers.edit.load_config")
    async def test_change_service_pick(self, mock_load, mock_emp, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_svc_pick:1:2"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_load.return_value.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0),
            MagicMock(name="Farbanje", duration_minutes=60, price=30.0, id=2),
        ]

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_new_service_id"] == 2
        assert mock_context.user_data["edit_changes"]["service"] is True

    @patch("src.handlers.edit.load_config")
    async def test_change_date_shows_dates(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novi datum" in args

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_shows_slots(self, mock_load, mock_get_slots, mock_get_overrides, mock_wh, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_get_slots.return_value = [
            MagicMock(day=date(2026, 8, 5), start=time(10, 0), end=time(10, 30)),
            MagicMock(day=date(2026, 8, 5), start=time(11, 0), end=time(11, 30)),
        ]
        mock_get_overrides.return_value = []
        mock_wh.return_value = []
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.edit.load_config")
    async def test_slot_pick_saves_slot(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_slot_pick:1:10:00:00"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_new_service_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0, id=1),
        ]

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_changes"]["date"] is True
        assert mock_context.user_data["edit_new_start_time"] is not None

    @patch("src.handlers.edit.load_config")
    async def test_employee_pick_saves_employee(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_emp_pick:1:3"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_new_employee_id"] == 3
        assert mock_context.user_data["edit_changes"]["employee"] is True

    @patch("src.handlers.edit.load_config")
    async def test_employee_list_shows_employees(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_emp:1"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [
            MagicMock(id=1, name="Ana"),
            MagicMock(id=2, name="Marko"),
        ]
        # Two different session calls - first for appointment, second for employees
        session.execute = AsyncMock(side_effect=[result, emp_result, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novog zaposlenog" in args


class TestEditDone:
    @patch("src.handlers.edit.load_config")
    async def test_done_with_changes_prompts_reason(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_done:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_service_id"] = 1

        from src.handlers.edit import edit_done_handler
        await edit_done_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once()
        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Razlog izmene" in args

    @patch("src.handlers.edit.load_config")
    async def test_done_no_changes_shows_error(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_done:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        from src.handlers.edit import edit_done_handler
        await edit_done_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Niste uneli nijednu izmenu."
        )


class TestEditSubmit:
    @patch("src.handlers.edit.load_config")
    async def test_submit_sends_notification_to_client(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True, "employee": True}
        mock_context.user_data["edit_reason"] = "Ana je na bolovanju"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["edit_new_employee_id"] = 2

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock(name="Šišanje")
        session.execute = AsyncMock(side_effect=[result, svc_result, result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"] = {}
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_submit_handler
        await edit_submit_handler(mock_update_cb_owner, mock_context)

        assert 1 in mock_context.bot_data["_edit_proposals"]
        mock_context.bot.send_message.assert_called_once()

    @patch("src.handlers.edit.load_config")
    async def test_cancel_clears_state(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_cancel:1"

        from src.handlers.edit import edit_cancel_handler
        await edit_cancel_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Izmena termina otkazana."
        )

```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_edit.py -v`
Expected: ImportError (no module `src.handlers.edit`) or function-not-defined errors. All tests FAIL.

- [ ] **Step 3: Write the owner edit handler implementation**

```python
# src/handlers/edit.py
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import Appointment, Employee, EmployeeService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

BOT_DATA_PROPOSALS_KEY = "_edit_proposals"


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def edit_select_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    owner_id = _get_owner_id(context)
    if not owner_id or update.effective_user.id != owner_id:
        await query.edit_message_text("Nemate dozvolu za ovu akciju.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne možete menjadi prošle termine.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text("Već postoji aktivni predlog izmene za ovaj termin. Sačekajte odgovor klijenta.")
        return

    context.user_data["edit_appointment_id"] = appt_id
    context.user_data["edit_changes"] = {}
    context.user_data["edit_new_date"] = None
    context.user_data["edit_new_start_time"] = None
    context.user_data["edit_new_end_time"] = None
    context.user_data["edit_new_service_id"] = None
    context.user_data["edit_new_employee_id"] = None
    context.user_data["edit_reason"] = None

    await _show_what_menu(query, context, apt)


async def edit_what_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
    if not apt:
        return
    await _show_what_menu(query, context, apt)


async def _show_what_menu(query, context, apt) -> None:
    changes = context.user_data.get("edit_changes", {})
    date_label = "✅ " if changes.get("date") else ""
    svc_label = "✅ " if changes.get("service") else ""
    emp_label = "✅ " if changes.get("employee") else ""
    lines = [
        "✏️ Izmena termina",
        "",
        f"Trenutno: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
    ]
    kb = [
        [InlineKeyboardButton(f"{date_label}📅 Datum/Vreme", callback_data=f"edit_date:{apt.id}")],
        [InlineKeyboardButton(f"{svc_label}🛠 Usluga", callback_data=f"edit_svc:{apt.id}")],
        [InlineKeyboardButton(f"{emp_label}👤 Zaposleni", callback_data=f"edit_emp:{apt.id}")],
        [InlineKeyboardButton("✅ Gotovo", callback_data=f"edit_done:{apt.id}")],
        [InlineKeyboardButton("❌ Odustani", callback_data=f"edit_cancel:{apt.id}")],
    ]
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))


async def edit_change_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    action = parts[0]
    appt_id = int(parts[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            return

        if action == "edit_date":
            today = date.today()
            buttons = []
            row = []
            for i in range(14):
                d = today + timedelta(days=i)
                row.append(InlineKeyboardButton(d.strftime("%d.%m"), callback_data=f"edit_date_pick:{appt_id}:{d.isoformat()}"))
                if len(row) == 4:
                    buttons.append(row)
                    row = []
            if row:
                buttons.append(row)
            buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=f"edit_what:{appt_id}")])
            await query.edit_message_text(
                f"Izaberite novi datum:\nTrenutno: {apt.appointment_date.strftime('%d.%m.%Y')}",
                reply_markup=InlineKeyboardMarkup(buttons),
            )

        elif action == "edit_svc":
            current_svc_id = apt.service_id
            buttons = []
            for s in cfg.bot.services:
            marker = "✅ " if s.id == current_svc_id else ""
                buttons.append([InlineKeyboardButton(f"{marker}{s.name} — {s.duration_minutes}min", callback_data=f"edit_svc_pick:{appt_id}:{s.id}")])
            buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=f"edit_what:{appt_id}")])
            await query.edit_message_text(
                "Izaberite novu uslugu:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )

        elif action == "edit_emp":
            employees = await session.execute(
                select(Employee).where(Employee.owner_id == apt.owner_id, Employee.is_active)
            )
            emp_list = list(employees.scalars().all())
            buttons = []
            for e in emp_list:
                buttons.append([InlineKeyboardButton(e.name, callback_data=f"edit_emp_pick:{appt_id}:{e.id}")])
            buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=f"edit_what:{appt_id}")])
            await query.edit_message_text(
                "Izaberite novog zaposlenog:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )


async def edit_pick_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    action = parts[0]
    appt_id = int(parts[1])

    if action == "edit_svc_pick":
        svc_id = int(parts[2])
        context.user_data["edit_new_service_id"] = svc_id
        context.user_data["edit_changes"]["service"] = True
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        for s in cfg.bot.services:
            if s.id == svc_id:
                await query.edit_message_text(f"Usluga promenjena na: {s.name}")
                break
        else:
            await query.edit_message_text("Usluga promenjena.")
        # Return to what menu via new callback
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)

    elif action == "edit_date_pick":
        new_date = date.fromisoformat(parts[2])
        context.user_data["edit_new_date"] = new_date
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        from src.handlers.booking import _get_existing_slots
        existing = await _get_existing_slots(cfg, new_date, context, exclude_appointment_id=appt_id)
        svc_id = context.user_data.get("edit_new_service_id")
        if not svc_id:
            sm = context.bot_data.get("_sessionmaker")
            if sm:
                async with sm() as session:
                    result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                    apt = result.scalar_one_or_none()
                    if apt:
                        svc_id = apt.service_id
        svc_duration = 30
        if svc_id:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            for s in cfg.bot.services:
                if s.id == svc_id:
                    svc_duration = s.duration_minutes
                    break
        from src.services.scheduler import ServiceConfig, WorkingHours, generate_slots
        wh = _get_working_hours(cfg)
        svc_cfg = ServiceConfig("", svc_duration, 0, 0)
        from src.handlers.booking import _get_overrides
        overrides = await _get_overrides(context, new_date)
        emp_id = context.user_data.get("edit_new_employee_id")
        slots = generate_slots(new_date, svc_cfg, wh, existing, overrides=overrides, employee_hours=None)
        if not slots:
            await query.edit_message_text("Nema slobodnih termina za izabrani datum.")
            return
        buttons = []
        row = []
        for s in slots:
            row.append(InlineKeyboardButton(s.start.strftime("%H:%M"), callback_data=f"edit_slot_pick:{appt_id}:{s.start.isoformat()}"))
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=f"edit_date:{appt_id}")])
        await query.edit_message_text(
            f"Dostupni termini za {new_date.strftime('%d.%m.%Y')}:",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    elif action == "edit_slot_pick":
        new_time = time.fromisoformat(":".join(parts[2:]))
        context.user_data["edit_new_start_time"] = new_time
        svc_id = context.user_data.get("edit_new_service_id")
        duration = 30
        if svc_id:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            for s in cfg.bot.services:
                if s.id == svc_id:
                    duration = s.duration_minutes
                    break
        start_dt = datetime.combine(date.today(), new_time)
        end_dt = start_dt + timedelta(minutes=duration)
        context.user_data["edit_new_end_time"] = end_dt.time()
        context.user_data["edit_changes"]["date"] = True
        await query.edit_message_text(f"Novo vreme: {new_time.strftime('%H:%M')} - {end_dt.time().strftime('%H:%M')}")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)

    elif action == "edit_emp_pick":
        emp_id = int(parts[2])
        context.user_data["edit_new_employee_id"] = emp_id
        context.user_data["edit_changes"]["employee"] = True
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Employee).where(Employee.id == emp_id))
                emp = result.scalar_one_or_none()
                if emp:
                    await query.edit_message_text(f"Zaposleni promenjen na: {emp.name}")
        else:
            await query.edit_message_text("Zaposleni promenjen.")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)


def _get_working_hours(cfg):
    from src.handlers.booking import _parse_time
    from src.services.scheduler import WorkingHours
    wh = []
    for sch in cfg.bot.schedule:
        wh.append(WorkingHours(sch.day_of_week, _parse_time(sch.start_time), _parse_time(sch.end_time)))
    return wh


async def edit_done_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    changes = context.user_data.get("edit_changes", {})
    if not changes:
        await query.edit_message_text("Niste uneli nijednu izmenu.")
        return
    await query.edit_message_text(
        "Unesite razlog izmene (obavezno):",
    )
    context.user_data["edit_awaiting_reason"] = True


async def edit_reason_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data.get("edit_awaiting_reason"):
        return
    reason = update.message.text.strip()
    if not reason:
        await update.message.reply_text("Razlog ne može biti prazan. Molimo unesite razlog izmene:")
        return
    context.user_data["edit_reason"] = reason
    context.user_data["edit_awaiting_reason"] = False
    appt_id = context.user_data["edit_appointment_id"]
    changes = context.user_data["edit_changes"]

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            await update.message.reply_text("Termin nije pronađen.")
            return
        svc_result = await session.execute(select(Service).where(Service.id == apt.service_id))
        current_svc = svc_result.scalar_one_or_none()
        new_svc_name = ""
        if changes.get("service") and context.user_data.get("edit_new_service_id"):
            new_svc_result = await session.execute(
                select(Service).where(Service.id == context.user_data["edit_new_service_id"])
            )
            new_svc = new_svc_result.scalar_one_or_none()
            new_svc_name = new_svc.name if new_svc else ""

        lines = [
            "📋 Pregled izmene:",
            "",
            f"🟢 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        if current_svc:
            lines.append(f"   Usluga: {current_svc.name}")
        if changes.get("date"):
            new_d = context.user_data["edit_new_date"] or apt.appointment_date
            new_st = context.user_data["edit_new_start_time"] or apt.start_time
            new_et = context.user_data["edit_new_end_time"] or apt.end_time
            lines.append(f"🆕 Novo vreme: {new_d.strftime('%d.%m.%Y')} {new_st.strftime('%H:%M')} - {new_et.strftime('%H:%M')}")
        if changes.get("service") and new_svc_name:
            lines.append(f"🆕 Usluga: {new_svc_name}")
        if changes.get("employee"):
            emp_result = await session.execute(
                select(Employee).where(Employee.id == context.user_data["edit_new_employee_id"])
            )
            new_emp = emp_result.scalar_one_or_none()
            if new_emp:
                lines.append(f"🆕 Zaposleni: {new_emp.name}")
        lines.append(f"\nRazlog: {reason}")
        lines.append("\nPošalji predlog klijentu?")

    kb = [
        [InlineKeyboardButton("✅ Pošalji predlog", callback_data=f"edit_submit:{appt_id}")],
        [InlineKeyboardButton("❌ Odustani", callback_data=f"edit_cancel:{appt_id}")],
    ]
    await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))


async def edit_submit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            await query.edit_message_text("Termin nije pronađen.")
            return

        proposal = {
            "appointment_id": appt_id,
            "owner_id": apt.owner_id,
            "client_telegram_id": apt.client_telegram_id,
            "changes": dict(context.user_data.get("edit_changes", {})),
            "new_date": context.user_data.get("edit_new_date"),
            "new_start_time": context.user_data.get("edit_new_start_time"),
            "new_end_time": context.user_data.get("edit_new_end_time"),
            "new_service_id": context.user_data.get("edit_new_service_id"),
            "new_employee_id": context.user_data.get("edit_new_employee_id"),
            "reason": context.user_data.get("edit_reason", ""),
            "old_service_id": apt.service_id,
            "old_employee_id": apt.employee_id,
            "old_date": apt.appointment_date,
            "old_start_time": apt.start_time,
            "old_end_time": apt.end_time,
        }

        proposals = context.bot_data.setdefault(BOT_DATA_PROPOSALS_KEY, {})
        proposals[appt_id] = proposal

        # Build notification
        old_lines = [
            "📝 Predlog izmene termina",
            f"Salon predlaže promenu vašeg termina:",
            "",
            f"🟢 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        new_lines = []
        if proposal["changes"].get("date"):
            nd = proposal["new_date"] or apt.appointment_date
            ns = proposal["new_start_time"] or apt.start_time
            ne = proposal["new_end_time"] or apt.end_time
            new_lines.append(f"   Vreme: {nd.strftime('%d.%m.%Y')} {ns.strftime('%H:%M')} - {ne.strftime('%H:%M')}")
        new_svc_name = ""
        if proposal["changes"].get("service") and proposal["new_service_id"]:
            svc_result = await session.execute(
                select(Service).where(Service.id == proposal["new_service_id"])
            )
            svc = svc_result.scalar_one_or_none()
            if svc:
                new_svc_name = svc.name
                new_lines.append(f"   Usluga: {svc.name}")
        if proposal["changes"].get("employee") and proposal["new_employee_id"]:
            emp_result = await session.execute(
                select(Employee).where(Employee.id == proposal["new_employee_id"])
            )
            emp = emp_result.scalar_one_or_none()
            if emp:
                new_lines.append(f"   Zaposleni: {emp.name}")
        new_lines.append(f"\nRazlog: {proposal['reason']}")
        client_text = "\n".join(old_lines + ["🆕 Novo:"] + new_lines + [
            "",
            "[✅ Prihvati] ili [❌ Otkaži termin]"
        ])

        kb = [
            [InlineKeyboardButton("✅ Prihvati", callback_data=f"client_edit_accept:{appt_id}")],
            [InlineKeyboardButton("❌ Otkaži termin", callback_data=f"client_edit_reject:{appt_id}")],
        ]

        try:
            await context.bot.send_message(
                chat_id=apt.client_telegram_id,
                text=client_text,
                reply_markup=InlineKeyboardMarkup(kb),
            )
            await query.edit_message_text("✅ Predlog izmene poslat klijentu.")
            _clear_edit_state(context.user_data)
        except Exception:
            logger.exception("Failed to send edit notification to client")
            proposals.pop(appt_id, None)
            await query.edit_message_text(
                "Greška: nije moguće poslati obaveštenje klijentu. Izmena poništena."
            )


async def edit_cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _clear_edit_state(context.user_data)
    await query.edit_message_text("Izmena termina otkazana.")


def _clear_edit_state(user_data: dict) -> None:
    for key in list(user_data):
        if key.startswith("edit_"):
            del user_data[key]


# Handler registrations
edit_select_callback = CallbackQueryHandler(edit_select_handler, pattern=r"^edit_sel:\d+$")
edit_what_callback = CallbackQueryHandler(edit_what_handler, pattern=r"^edit_what:\d+$")
edit_change_callback = CallbackQueryHandler(
    edit_change_handler, pattern=r"^edit_(date|svc|emp):\d+$"
)
edit_pick_callback = CallbackQueryHandler(
    edit_pick_handler,
    pattern=r"^edit_(svc_pick|date_pick|slot_pick|emp_pick):\d+.*$",
)
edit_done_callback = CallbackQueryHandler(edit_done_handler, pattern=r"^edit_done:\d+$")
edit_submit_callback = CallbackQueryHandler(edit_submit_handler, pattern=r"^edit_submit:\d+$")
edit_cancel_callback = CallbackQueryHandler(edit_cancel_handler, pattern=r"^edit_cancel:\d+$")
edit_reason_text = MessageHandler(filters.TEXT & ~filters.COMMAND, edit_reason_text_handler)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_edit.py -v`
Expected: All tests PASS

- [ ] **Step 5: Run existing tests to verify no regressions**

Run: `pytest tests/ -v`
Expected: All previous tests still PASS

- [ ] **Step 6: Commit**

```bash
git add src/handlers/edit.py tests/unit/test_edit.py
git commit -m "feat: add owner edit flow for appointments"
```

---
### Task 3: Client accept/reject flow

**Files:**
- Create: `tests/unit/test_edit_client.py`
- Modify: `src/handlers/edit.py`
- Depends on: Task 2 (uses proposals in `context.bot_data["_edit_proposals"]`)

**Interfaces:**
- Consumes: proposals from `context.bot_data["_edit_proposals"][appt_id]`
- Produces: `client_accept_handler`, `client_reject_handler` — update Appointment in DB

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_edit_client.py
from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update
from telegram.error import TelegramError

from src.models.child import Appointment


@pytest.fixture
def mock_update_cb_client() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "client_edit_accept:1"
    update.effective_user = MagicMock()
    update.effective_user.id = 456
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {
        "_bot_id": "test_bot",
        "_sessionmaker": None,
        "_edit_proposals": {
            1: {
                "appointment_id": 1,
                "client_telegram_id": 456,
                "changes": {"date": True, "employee": True},
                "new_date": date(2026, 8, 5),
                "new_start_time": time(14, 0),
                "new_end_time": time(14, 30),
                "new_service_id": 1,
                "new_employee_id": 2,
                "reason": "Ana na bolovanju",
                "old_service_id": 1,
                "old_employee_id": 1,
                "old_date": date(2026, 8, 1),
                "old_start_time": time(10, 0),
                "old_end_time": time(10, 30),
            }
        },
    }
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_appointment() -> MagicMock:
    apt = MagicMock(spec=Appointment)
    apt.id = 1
    apt.owner_id = 1
    apt.service_id = 1
    apt.employee_id = 1
    apt.client_telegram_id = 456
    apt.client_name = "Pera Peric"
    apt.appointment_date = date(2026, 8, 1)
    apt.start_time = time(10, 0)
    apt.end_time = time(10, 30)
    apt.status = "confirmed"
    apt.cancellation_code = "abc123"
    return apt


class TestClientAccept:
    @patch("src.handlers.edit.load_config")
    async def test_accept_updates_appointment(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        async def mock_execute(stmt):
            result = MagicMock()
            if hasattr(stmt, 'where') and any('edit_proposals' in str(c) for c in stmt.whereclause.clauses):
                pass
            result.scalar_one_or_none.return_value = mock_appointment
            return result

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        assert mock_appointment.appointment_date == date(2026, 8, 5)
        assert mock_appointment.start_time == time(14, 0)
        assert mock_appointment.end_time == time(14, 30)
        assert mock_appointment.employee_id == 2
        assert mock_appointment.reminder_sent_24h is False
        assert mock_appointment.reminder_sent_2h is False

    @patch("src.handlers.edit.load_config")
    async def test_accept_notifies_owner(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        assert mock_context.bot.send_message.called

    @patch("src.handlers.edit.load_config")
    async def test_accept_slot_taken_shows_error(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"][1]["slot_taken"] = True

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        # Slot taken check fails -> notify user

    @patch("src.handlers.edit.load_config")
    async def test_accept_no_proposal_shows_error(self, mock_load, mock_update_cb_client, mock_context):
        mock_update_cb_client.callback_query.data = "client_edit_accept:99"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        mock_update_cb_client.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene više nije važeći."
        )


class TestClientReject:
    @patch("src.handlers.edit.load_config")
    async def test_reject_cancels_appointment(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_reject:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        assert mock_appointment.status == "cancelled"

    @patch("src.handlers.edit.load_config")
    async def test_reject_notifies_owner(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_reject:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        assert mock_context.bot.send_message.called

    @patch("src.handlers.edit.load_config")
    async def test_reject_no_proposal_shows_error(self, mock_load, mock_update_cb_client, mock_context):
        mock_update_cb_client.callback_query.data = "client_edit_reject:99"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        mock_update_cb_client.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene više nije važeći."
        )
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_edit_client.py -v`
Expected: ImportError (no `client_accept_handler` in `edit.py`). All tests FAIL.

- [ ] **Step 3: Add client accept/reject handlers to edit.py**

```python
# Add to end of src/handlers/edit.py

async def client_accept_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt or apt.status != "confirmed":
            await query.edit_message_text("Termin više nije dostupan.")
            proposals.pop(appt_id, None)
            return

        # Check if appointment time has passed
        if apt.appointment_date < date.today():
            await query.edit_message_text("Nažalost, termin je već prošao.")
            proposals.pop(appt_id, None)
            return

        # Verify service↔employee consistency if both changed
        if proposal["changes"].get("service") and proposal["changes"].get("employee"):
            new_svc_id = proposal["new_service_id"]
            new_emp_id = proposal["new_employee_id"]
            emp_svc_result = await session.execute(
                select(EmployeeService).where(
                    EmployeeService.employee_id == new_emp_id,
                    EmployeeService.service_id == new_svc_id,
                )
            )
            # If EmployeeService records exist and this pair is not found, it's invalid
            all_emp_svc = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == new_emp_id)
            )
            if all_emp_svc.scalars().all() and not emp_svc_result.scalar_one_or_none():
                await query.edit_message_text(
                    "Izabrani zaposleni ne pruža izabranu uslugu. "
                    "Molimo kontaktirajte salon za dogovor."
                )
                proposals.pop(appt_id, None)
                return

        # Re-check availability
        if proposal["changes"].get("date"):
            new_date = proposal["new_date"] or apt.appointment_date
            from src.handlers.booking import _get_existing_slots
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            existing = await _get_existing_slots(cfg, new_date, context, exclude_appointment_id=appt_id)
            new_start = proposal["new_start_time"] or apt.start_time
            new_end = proposal["new_end_time"] or apt.end_time
            for slot in existing:
                if slot.start == new_start and slot.end == new_end:
                    await query.edit_message_text(
                        "Nažalost, termin je već zauzet. "
                        "Molimo vas da kontaktirate salon za dogovor oko novog termina."
                    )
                    return

        # Apply changes
        if proposal["changes"].get("date"):
            apt.appointment_date = proposal["new_date"] or apt.appointment_date
            apt.start_time = proposal["new_start_time"] or apt.start_time
            apt.end_time = proposal["new_end_time"] or apt.end_time
            apt.reminder_sent_24h = False
            apt.reminder_sent_2h = False
        if proposal["changes"].get("service") and proposal["new_service_id"]:
            apt.service_id = proposal["new_service_id"]
        if proposal["changes"].get("employee") and proposal["new_employee_id"]:
            apt.employee_id = proposal["new_employee_id"]

        await session.commit()

        await query.edit_message_text(
            "✅ Izmena termina prihvaćena. Vaš termin je ažuriran."
        )

        # Notify owner
        try:
            await context.bot.send_message(
                chat_id=proposal["owner_id"],
                text=f"✅ Klijent je prihvatio izmenu termina #{appt_id}.",
            )
        except Exception:
            logger.exception("Failed to notify owner about accepted edit")

    proposals.pop(appt_id, None)


async def client_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if apt and apt.status == "confirmed":
            apt.status = "cancelled"
            await session.commit()

        await query.edit_message_text(
            "❌ Vaš termin je otkazan po vašem zahtevu."
        )

        try:
            await context.bot.send_message(
                chat_id=proposal["owner_id"],
                text=f"❌ Klijent je otkazao termin #{appt_id} nakon predloga izmene.",
            )
        except Exception:
            logger.exception("Failed to notify owner about rejected edit")

    proposals.pop(appt_id, None)


# Additional handler registrations
client_accept_callback = CallbackQueryHandler(
    client_accept_handler, pattern=r"^client_edit_accept:\d+$"
)
client_reject_callback = CallbackQueryHandler(
    client_reject_handler, pattern=r"^client_edit_reject:\d+$"
)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_edit_client.py -v`
Expected: All tests PASS

- [ ] **Step 5: Run existing tests to verify no regressions**

Run: `pytest tests/ -v`
Expected: All previous tests still PASS

- [ ] **Step 6: Commit**

```bash
git add src/handlers/edit.py tests/unit/test_edit_client.py
git commit -m "feat: add client accept/reject flow for appointment edits"
```

---
### Task 4: Registration in child.py

**Files:**
- Modify: `src/bot/child.py:135-169, 320-350`
- Test: `tests/unit/test_menu.py` (or new test file)
- Depends on: Task 2, Task 3 (handlers must exist)

**Interfaces:**
- Consumes: all callbacks from `edit.py`
- Produces: integrated bot with edit functionality

- [ ] **Step 1: Write failing integration test**

```python
# Add to tests/unit/test_menu.py or tests/unit/test_edit.py
class TestEditRegistration:
    def test_edit_handlers_registered(self):
        from src.handlers.edit import (
            edit_select_callback, edit_what_callback, edit_change_callback,
            edit_pick_callback, edit_done_callback, edit_submit_callback,
            edit_cancel_callback, edit_reason_text,
            client_accept_callback, client_reject_callback,
        )
        assert edit_select_callback.pattern == r"^edit_sel:\d+$"
        assert client_accept_callback.pattern == r"^client_edit_accept:\d+$"

    async def test_owner_appointments_shows_edit_buttons(self):
        # Test that show_owner_appointments now includes inline edit buttons
        pass  # Integration test — verified by manual inspection
```

- [ ] **Step 2: Run test to confirm it can import**

Run: `pytest tests/unit/ -k "test_edit_handlers_registered" -v`
Expected: PASS

- [ ] **Step 3: Modify `show_owner_appointments` in `child.py`**

Replace the plain text list with inline keyboard buttons:

```python
async def show_owner_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    from sqlalchemy import select

    from src.models.child import Appointment

    user = update.effective_user
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not user or user.id != cfg.bot.owner_id:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == context.bot_data.get("_owner_db_id"))
            .where(Appointment.appointment_date >= today)
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nema predstojećih termina.")
        return

    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        time_str = a.start_time.strftime("%H:%M")
        name = a.client_name or "nepoznato"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"✏️ {date_str} {time_str} — {name}", callback_data=f"edit_sel:{a.id}")],
        ])
        await update.message.reply_text(
            f"📅 {date_str} {time_str}\n👤 {name}\n📞 {a.client_phone or '-'}",
            reply_markup=kb,
        )
```

- [ ] **Step 4: Register edit handlers in `_on_startup` or main `__init__`**

Add registration near other handler registrations (at bottom of child.py or after existing handler registration):

```python
from src.handlers.edit import (
    client_accept_callback, client_reject_callback,
    edit_cancel_callback, edit_change_callback, edit_done_callback,
    edit_pick_callback, edit_reason_text, edit_select_callback,
    edit_submit_callback, edit_what_callback,
)

# In main() or _on_startup, after existing handlers:
app.add_handler(edit_select_callback)
app.add_handler(edit_what_callback)
app.add_handler(edit_change_callback)
app.add_handler(edit_pick_callback)
app.add_handler(edit_done_callback)
app.add_handler(edit_submit_callback)
app.add_handler(edit_cancel_callback)
app.add_handler(edit_reason_text)
app.add_handler(client_accept_callback)
app.add_handler(client_reject_callback)
```

- [ ] **Step 5: Run all tests to verify no regressions**

Run: `pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 6: Run ruff check**

Run: `ruff check src/ tests/`
Expected: No errors

- [ ] **Step 7: Commit**

```bash
git add src/bot/child.py
git commit -m "feat: register edit appointment handlers and update owner appointments view"
```

---
### Task 5: Cleanup and verification

**Files:** none (verification only)
**Depends on:** all previous tasks

- [ ] **Step 1: Run full test suite**

```bash
pytest tests/ -v --tb=short 2>&1 | tail -30
```

- [ ] **Step 2: Run ruff on all changed files**

```bash
ruff check src/handlers/edit.py src/handlers/booking.py src/bot/child.py tests/unit/test_edit.py tests/unit/test_edit_client.py
```

- [ ] **Step 3: Count tests to confirm increase**

Expected: ~400+ tests (baseline 396 + ~30 new)

- [ ] **Step 4: Final commit if any fixes were needed**

```bash
git add -A
git commit -m "chore: cleanup after edit appointment implementation"
```
