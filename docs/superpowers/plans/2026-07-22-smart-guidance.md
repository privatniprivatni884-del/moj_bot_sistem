# Smart Guidance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Interaktivno vođenje korisnika kroz bot — help meni po ulogama + setup wizard za vlasnika.

**Architecture:** State machine u `user_data["guidance"]`, `MessageHandler` interceptira tekst dok je aktivan. Pomoćni handleri za svaku ulogu.

**Tech Stack:** python-telegram-bot CallbackQueryHandler / MessageHandler, SQLAlchemy async

## Global Constraints

- Owner ID in tests: `8855637769`
- `context.bot_data["_sessionmaker"]` for DB access
- `load_config(context.bot_data.get("_bot_id", "config"))` for config
- Day mapping: pon=0, uto=1, sre=2, čet=3, pet=4, sub=5, ned=6
- TDD: write test first, verify fail, implement, verify pass
- Ruff must pass: `.venv/bin/ruff check src/ tests/`
- Full suite: `.venv/bin/python -m pytest -q`

---
### Task 1: Guidance engine (core)

**Files:**
- Create: `src/services/guidance.py`
- Create: `src/handlers/guidance.py`
- Create: `tests/unit/test_guidance.py`

**Interfaces:**
- Produces: `guidance_handler` (MessageHandler), `help_handler` (CommandHandler), `GuidanceSession`, `start_guidance()`, `end_guidance()`, `process_guidance_input()`, `resolve_role()`

- [ ] **Step 1: Create `src/services/guidance.py`**

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from telegram import Update
from telegram.ext import ContextTypes


@dataclass
class GuidanceStep:
    step_id: str
    prompt: str
    input_type: Literal["text", "choice", "auto"]
    options: list[tuple[str, str]] | None = None
    next_step: str | None = None
    handler: Callable | None = None


@dataclass
class GuidanceSession:
    role: str
    flow: str
    active: bool = True
    step: str = ""
    data: dict[str, Any] = field(default_factory=dict)


def start_guidance(context: ContextTypes.DEFAULT_TYPE, role: str, flow: str, initial_step: str) -> None:
    context.user_data["guidance"] = GuidanceSession(
        role=role, flow=flow, step=initial_step
    )


def end_guidance(context: ContextTypes.DEFAULT_TYPE) -> None:
    session = context.user_data.get("guidance")
    if session:
        session.active = False


def is_guidance_active(context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data.get("guidance")
    return bool(session and session.active)


async def process_guidance_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data.get("guidance")
    if not session or not session.active:
        return False
    return True


GUIDANCE_CANCEL_KEYBOARD = [{"❌ Odustani": "guidance_cancel"}]


async def resolve_role(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    user = update.effective_user
    if not user:
        return "client"
    from src.config import load_config
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if user.id == cfg.bot.owner_id:
        return "owner"
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        from sqlalchemy import select
        from src.models.child import Employee
        async with sm() as session:
            result = await session.execute(
                select(Employee).where(Employee.telegram_id == user.id, Employee.is_active)
            )
            if result.scalars().first():
                return "employee"
    return "client"
```

- [ ] **Step 2: Create `src/handlers/guidance.py`**

```python
from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from src.services.guidance import (
    end_guidance,
    is_guidance_active,
    resolve_role,
    start_guidance,
)

logger = logging.getLogger(__name__)

HELP_MENUS = {
    "owner": {
        "title": "Šta želite da uradite?",
        "options": [
            ("📋 Usluge", "help:owner:services"),
            ("👥 Zaposleni", "help:owner:employees"),
            ("🗓 Termini", "help:owner:appointments"),
            ("⚙️ Podešavanja", "help:owner:settings"),
        ],
    },
    "employee": {
        "title": "Šta želite?",
        "options": [
            ("🗓 Moj raspored", "help:employee:schedule"),
            ("📅 Moji termini", "help:employee:appointments"),
        ],
    },
    "client": {
        "title": "Kako vam mogu pomoći?",
        "options": [
            ("📅 Zakaži termin", "help:client:book"),
            ("❌ Otkaži termin", "help:client:cancel"),
            ("📋 Moji termini", "help:client:my_appointments"),
        ],
    },
}


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    role = await resolve_role(update, context)
    menu = HELP_MENUS.get(role, HELP_MENUS["client"])
    buttons = [
        [InlineKeyboardButton(label, callback_data=cb)]
        for label, cb in menu["options"]
    ]
    buttons.append([InlineKeyboardButton("❌ Zatvori", callback_data="help_close")])
    await update.message.reply_text(
        menu["title"],
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_help_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "help_close":
        await query.edit_message_text("Pomoć zatvorena.")
        return

    parts = data.split(":", 2)
    if len(parts) != 3:
        return
    _, role, action = parts

    if role == "owner":
        await _handle_owner_help_action(query, context, action)
    elif role == "employee":
        await _handle_employee_help_action(query, context, action)
    elif role == "client":
        await _handle_client_help_action(query, context, action)


async def _handle_owner_help_action(query, context: ContextTypes.DEFAULT_TYPE, action: str) -> None:
    if action == "services":
        from src.handlers.services import cmd_list_services
        await cmd_list_services(query.message, context)
    elif action == "employees":
        from src.handlers.employees import cmd_list_employees
        await cmd_list_employees(query.message, context)
    elif action == "appointments":
        await query.edit_message_text("Funkcija u pripremi.")
    elif action == "settings":
        await query.edit_message_text("Funkcija u pripremi.")


async def _handle_employee_help_action(query, context: ContextTypes.DEFAULT_TYPE, action: str) -> None:
    if action == "schedule":
        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.")
            return
        from sqlalchemy import select
        from src.models.child import Employee, EmployeeSchedule
        async with sm() as session:
            emp = await session.execute(
                select(Employee).where(Employee.telegram_id == query.from_user.id, Employee.is_active)
            )
            emp_obj = emp.scalars().first()
            if not emp_obj:
                await query.edit_message_text("Niste prepoznati kao zaposleni.")
                return
            rows = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp_obj.id)
            )
            entries = rows.scalars().all()
        if not entries:
            await query.edit_message_text(
                f"Raspored za {emp_obj.name}:\nNema definisanog rasporeda — koristi se globalni."
            )
            return
        DAY_NAMES_REVERSE = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}
        lines = [f"Raspored za {emp_obj.name}:"]
        for e in entries:
            day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
            s = e.start_time.strftime("%H:%M") if hasattr(e.start_time, "strftime") else str(e.start_time)
            es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
            lines.append(f"  {day_name}: {s} — {es}")
        await query.edit_message_text("\n".join(lines))
    elif action == "appointments":
        from src.handlers.cancel import show_my_appointments
        await show_my_appointments(query.message, context)


async def _handle_client_help_action(query, context: ContextTypes.DEFAULT_TYPE, action: str) -> None:
    if action == "book":
        await query.edit_message_text(
            "Pošaljite /start da započnete zakazivanje."
        )
    elif action == "cancel":
        await query.edit_message_text(
            "Pošaljite /otkazi da otkažete termin."
        )
    elif action == "my_appointments":
        from src.handlers.cancel import show_my_appointments
        await show_my_appointments(query.message, context)


async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_guidance_active(context):
        return
    await update.message.reply_text("Funkcija u pripremi.")


help_handler = CommandHandler("help", cmd_help)
help_callback_handler = CallbackQueryHandler(handle_help_callback, pattern=r"^help:")
guidance_text_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, handle_guidance_text)
```

- [ ] **Step 3: Write tests**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler

from src.handlers.guidance import (
    HELP_MENUS,
    cmd_help,
    handle_help_callback,
    help_callback_handler,
    help_handler,
)
from src.services.guidance import (
    GuidanceSession,
    end_guidance,
    is_guidance_active,
    start_guidance,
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


class TestGuidanceSession:
    def test_start_sets_active(self):
        ctx = MagicMock()
        ctx.user_data = {}
        start_guidance(ctx, "owner", "wizard", "welcome")
        session = ctx.user_data["guidance"]
        assert session.active is True
        assert session.role == "owner"
        assert session.step == "welcome"

    def test_end_deactivates(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        end_guidance(ctx)
        assert ctx.user_data["guidance"].active is False

    def test_is_active_returns_true_when_active(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        assert is_guidance_active(ctx) is True

    def test_is_active_returns_false_when_inactive(self):
        ctx = MagicMock()
        ctx.user_data = {}
        assert is_guidance_active(ctx) is False

    def test_is_active_returns_false_when_deactivated(self):
        ctx = MagicMock()
        s = GuidanceSession("owner", "wizard", step="done")
        s.active = False
        ctx.user_data = {"guidance": s}
        assert is_guidance_active(ctx) is False


class TestHelpHandler:
    @patch("src.handlers.guidance.resolve_role")
    async def test_owner_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite da uradite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_employee_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "employee"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_client_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "client"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Kako vam mogu pomoći?" in args

    def test_help_menus_defined(self):
        assert "owner" in HELP_MENUS
        assert "employee" in HELP_MENUS
        assert "client" in HELP_MENUS

    def test_handler_registered(self):
        assert isinstance(help_handler, CommandHandler)
        assert isinstance(help_callback_handler, CallbackQueryHandler)


class TestGuidanceTextHandler:
    @patch("src.handlers.guidance.is_guidance_active")
    async def test_skips_when_inactive(self, mock_active, mock_update, mock_context):
        mock_active.return_value = False
        from src.handlers.guidance import handle_guidance_text
        await handle_guidance_text(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()
```

- [ ] **Step 4: Run tests**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance.py -v`
Expected: ALL PASS

---

### Task 2: Owner wizard

**Files:**
- Create: `src/handlers/guidance_owner.py`
- Modify: `src/services/guidance.py` (add WizardService helper)
- Create: `tests/unit/test_guidance_owner.py`
- Modify: `src/handlers/guidance.py` (wire wizard into handle_guidance_text)

**Interfaces:**
- Consumes: `start_guidance()`, `end_guidance()`, `GuidanceStep`
- Produces: `handle_owner_wizard()` step handlers, wizard integration in guidance handler

- [ ] **Step 1: Create `src/handlers/guidance_owner.py`**

```python
from __future__ import annotations

import logging
from datetime import time

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Employee, EmployeeSchedule, Location, Owner, Service
from src.services.guidance import end_guidance, start_guidance

logger = logging.getLogger(__name__)

DAY_NAMES = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}
DAY_NAMES_REVERSE = {v: k for k, v in DAY_NAMES.items()}


async def start_owner_wizard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    start_guidance(context, "owner", "wizard", "welcome")
    await update.message.reply_text(
        "Dobrodošli! Prvo da dodamo usluge koje nudite.\n"
        "Pošaljite uslugu u formatu: Ime Trajanje Cena\n"
        "Primer: Šišanje 30 800\n"
        "Kad završite, napišite *gotovo*."
    )
    context.user_data["guidance"].step = "add_service"
    context.user_data["guidance"].data["services"] = []


async def handle_wizard_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = context.user_data.get("guidance")
    if not session or not session.active or session.flow != "wizard":
        return False
    text = update.message.text.strip().lower()

    if text == "gotovo" or text == "/gotovo":
        return await _wizard_next_step(update, context)

    step = session.step
    if step == "add_service":
        return await _wizard_add_service(update, context)
    elif step == "ask_employees":
        return await _wizard_ask_employees(update, context)
    elif step == "add_employee":
        return await _wizard_add_employee(update, context)
    elif step == "ask_employee_schedule":
        return await _wizard_ask_employee_schedule(update, context)
    elif step == "add_employee_schedule":
        return await _wizard_add_employee_schedule(update, context)
    elif step == "set_hours":
        return await _wizard_set_hours(update, context)
    elif step == "ask_locations":
        return await _wizard_ask_locations(update, context)
    elif step == "add_location":
        return await _wizard_add_location(update, context)
    return False


async def _wizard_add_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text.strip()
    parts = text.rsplit(" ", 2)
    if len(parts) != 3:
        await update.message.reply_text(
            "Neispravan format. Koristite: Ime Trajanje Cena\n"
            "Primer: Šišanje 30 800"
        )
        return True
    name, dur_str, price_str = parts
    if not dur_str.isdigit() or not price_str.replace(".", "", 1).isdigit():
        await update.message.reply_text("Trajanje mora biti broj (minuti), cena broj.")
        return True
    context.user_data["guidance"].data.setdefault("services", []).append({
        "name": name,
        "duration": int(dur_str),
        "price": float(price_str),
    })
    await update.message.reply_text(
        f"Dodato: {name} ({dur_str}min, {price_str}€)\n"
        "Pošaljite sledeću uslugu ili *gotovo*."
    )
    return True


async def _wizard_next_step(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data["guidance"]
    step = session.step
    data = session.data

    if step == "add_service":
        sm = context.bot_data.get("_sessionmaker")
        if sm and data.get("services"):
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    for svc in data["services"]:
                        db_session.add(Service(
                            owner_id=owner_obj.id,
                            name=svc["name"],
                            duration_min=svc["duration"],
                            price=svc["price"],
                        ))
                    await db_session.commit()

        session.step = "ask_employees"
        await update.message.reply_text(
            "Želite li da dodate zaposlene? (da/ne)",
        )
        return True

    elif step == "ask_employees":
        if text == "da":
            session.step = "add_employee"
            session.data["employees"] = []
            await update.message.reply_text(
                "Ime zaposlenog (ili *gotovo*):"
            )
        else:
            session.step = "set_hours"
            await update.message.reply_text(
                "Radno vreme (npr. pon-pet 09-17):"
            )
        return True

    elif step == "add_employee":
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    db_session.add(Employee(
                        owner_id=owner_obj.id,
                        name=text,
                    ))
                    await db_session.commit()
        await update.message.reply_text(
            "Želite li da podesite raspored za ovog zaposlenog? (da/ne)"
        )
        session.step = "ask_employee_schedule"
        return True

    return False
```

- [ ] **Step 2: Write owner wizard tests**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.handlers.guidance_owner import start_owner_wizard
from src.services.guidance import GuidanceSession


class TestOwnerWizard:
    @patch("src.handlers.guidance_owner.load_config")
    async def test_start_wizard(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await start_owner_wizard(mock_update, mock_context)
        assert mock_context.user_data["guidance"].active is True
        assert mock_context.user_data["guidance"].step == "add_service"
        mock_update.message.reply_text.assert_awaited_once()

    @patch("src.handlers.guidance_owner.load_config")
    async def test_add_service_valid(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Šišanje 30 800"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert len(mock_context.user_data["guidance"].data["services"]) == 1
        assert mock_context.user_data["guidance"].data["services"][0]["name"] == "Šišanje"
```

---

### Task 3: Register handlers + verify

**Files:**
- Modify: `src/bot/child.py`

- [ ] **Step 1: Import and register handlers**

Import:
```python
from src.handlers.guidance import guidance_text_handler, help_callback_handler, help_handler
from src.handlers.guidance_owner import handle_wizard_input
```

Wire guidance_text_handler BEFORE other handlers:
```python
    app.add_handler(guidance_text_handler, group=0)
    # ... existing handlers in group 0
    app.add_handler(help_handler)
    app.add_handler(help_callback_handler)
```

Wire wizard input into guidance_text_handler:
In `src/handlers/guidance.py`, update `handle_guidance_text`:
```python
async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.handlers.guidance_owner import handle_wizard_input
    if await handle_wizard_input(update, context):
        return
    if not is_guidance_active(context):
        return
```

- [ ] **Step 2: Run full test suite + ruff**

Run: `.venv/bin/python -m pytest -q && .venv/bin/ruff check src/ tests/`
Expected: ALL PASS + "All checks passed!"
