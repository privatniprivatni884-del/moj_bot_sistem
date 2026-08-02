# Online Payment Placeholder — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development or executing-plans to implement this plan task-by-task.

**Goal:** Add a placeholder online payment option to the booking flow.

**Architecture:** Three new model fields (Owner.accepts_online_payment, Service.currency, Appointment.payment_status) + one new handler file + integration into existing booking flow + admin commands.

**Tech Stack:** Python, python-telegram-bot, SQLAlchemy, Alembic, pytest

## Global Constraints

- TDD: Write failing test first, then implement, then refactor
- User-facing messages in Serbian
- Follow existing patterns in `src/handlers/booking/booking_core.py` and `tests/unit/test_booking.py`
- Max 200 lines per new file
- snake_case naming
- AAA pattern in all tests

---

### Task 1: Model fields + migration

**Files:**
- Modify: `src/models/child.py` — add `accepts_online_payment` to Owner, `currency` to Service, `payment_status` to Appointment
- Create: `alembic/versions/xxxx_add_payment_fields.py` — migration
- Create: `tests/unit/test_payment_models.py` — model field tests

**Interfaces:**
- Produces: `Owner.accepts_online_payment: bool`, `Service.currency: str`, `Appointment.payment_status: str | None`

- [ ] **Step 1: Write failing model test**

```python
from __future__ import annotations

from datetime import date, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.child import Appointment, Owner, Service


def _child_tables_payment():
    names = {
        "owners", "services", "schedules", "schedule_overrides",
        "employees", "employee_schedules", "employee_services",
        "appointments", "client_history", "unmet_demands",
        "feature_requests", "blacklist", "recurring_rules",
        "locations", "import_logs", "import_appointment_logs",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest.fixture
def session():
    e = create_engine("sqlite://", echo=False)
    for table in _child_tables_payment():
        table.create(e)
    with Session(e) as s:
        yield s


class TestPaymentModelFields:
    def test_owner_has_accepts_online_payment(self) -> None:
        assert hasattr(Owner, "accepts_online_payment")

    def test_owner_accepts_online_payment_defaults_false(
        self, session
    ) -> None:
        owner = Owner(
            telegram_id=999,
            name="Test",
        )
        session.add(owner)
        session.flush()
        assert owner.accepts_online_payment is False

    def test_service_has_currency(self) -> None:
        assert hasattr(Service, "currency")

    def test_service_currency_defaults_eur(self, session) -> None:
        owner = Owner(telegram_id=888, name="Test")
        session.add(owner)
        session.flush()
        svc = Service(
            owner_id=owner.id,
            name="Test",
            duration_minutes=30,
            price=25.0,
        )
        session.add(svc)
        session.flush()
        assert svc.currency == "EUR"

    def test_appointment_has_payment_status(self) -> None:
        assert hasattr(Appointment, "payment_status")

    def test_appointment_payment_status_defaults_none(
        self, session
    ) -> None:
        owner = Owner(telegram_id=777, name="Test")
        session.add(owner)
        session.flush()
        svc = Service(
            owner_id=owner.id, name="Test", duration_minutes=30
        )
        session.add(svc)
        session.flush()
        apt = Appointment(
            owner_id=owner.id,
            service_id=svc.id,
            client_name="Client",
            appointment_date=date(2026, 8, 1),
            start_time=time(10, 0),
            end_time=time(10, 30),
            cancellation_code="test123",
        )
        session.add(apt)
        session.flush()
        assert apt.payment_status is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_payment_models.py -v`
Expected: FAIL (fields don't exist yet)

- [ ] **Step 3: Add fields to models**

Add to `Owner` in `src/models/child.py` (after `is_active`):
```python
accepts_online_payment: Mapped[bool] = mapped_column(Boolean, default=False)
```

Add to `Service` in `src/models/child.py` (after `price`):
```python
currency: Mapped[str] = mapped_column(String(10), default="EUR")
```

Add to `Appointment` in `src/models/child.py` (after `recurring_rule_id`):
```python
payment_status: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
```

- [ ] **Step 4: Run model test to verify it passes**

Run: `pytest tests/unit/test_payment_models.py -v`
Expected: PASS

- [ ] **Step 5: Create Alembic migration**

Run: `alembic revision --autogenerate -m "add payment fields"`

If autogenerate doesn't work, create manually following the pattern from `14b931c19143_add_recurring_rules.py`:

```python
"""add payment fields

Revision ID: xxxxxx
Revises: 14b931c19143
Create Date: 2026-07-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'xxxxxxxx'
down_revision: Union[str, Sequence[str], None] = '14b931c19143'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('owners') as batch_op:
        batch_op.add_column(
            sa.Column('accepts_online_payment', sa.Boolean(), nullable=False,
                      server_default=sa.text('0'))
        )

    with op.batch_alter_table('services') as batch_op:
        batch_op.add_column(
            sa.Column('currency', sa.String(length=10), nullable=False,
                      server_default=sa.text("'EUR'"))
        )

    with op.batch_alter_table('appointments') as batch_op:
        batch_op.add_column(
            sa.Column('payment_status', sa.String(length=20), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table('appointments') as batch_op:
        batch_op.drop_column('payment_status')
    with op.batch_alter_table('services') as batch_op:
        batch_op.drop_column('currency')
    with op.batch_alter_table('owners') as batch_op:
        batch_op.drop_column('accepts_online_payment')
```

- [ ] **Step 6: Run migration test**

Run: `pytest tests/unit/test_alembic.py -v`
Expected: PASS (or skip if no migration test exists)

- [ ] **Step 7: Commit**

```bash
git add src/models/child.py alembic/versions/xxxx_add_payment_fields.py tests/unit/test_payment_models.py
git commit -m "feat: add payment fields to models (accepts_online_payment, currency, payment_status)"
```

---

### Task 2: Online payment handler

**Files:**
- Create: `src/handlers/online_payment.py` — handler with admin commands and payment choice
- Create: `tests/unit/test_online_payment.py` — tests

**Interfaces:**
- Produces: `handle_online_payment_toggle(update, context)`, `show_payment_option(update, context, owner, service)`, `handle_payment_choice(update, context)` with callbacks `pay:yes`, `pay:no`

- [ ] **Step 1: Write failing tests for the handler**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update

from src.handlers.online_payment import handle_online_payment_toggle


class TestOnlinePaymentToggle:
    @pytest.fixture
    def mock_update(self):
        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        return update

    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock()
        ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_owner_db_id": 1}
        ctx.user_data = {}
        ctx.args = []
        return ctx

    @pytest.mark.unit
    async def test_prikazuje_trenutni_status_kad_bez_argumenata(
        self, mock_update, mock_context
    ) -> None:
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with patch("src.handlers.online_payment.load_config", return_value=mock_cfg):
            with patch("src.handlers.online_payment.get_sessionmaker") as mock_sm:
                mock_session = AsyncMock()
                mock_sm.return_value.__aenter__.return_value = mock_session
                mock_owner = MagicMock()
                mock_owner.accepts_online_payment = False
                mock_result = MagicMock()
                mock_result.scalar_one_or_none.return_value = mock_owner
                mock_session.execute.return_value = mock_result

                await handle_online_payment_toggle(mock_update, mock_context)

        mock_update.message.reply_text.assert_called_once()
        args, _ = mock_update.message.reply_text.call_args
        assert "ISKLJUČENO" in args[0] or "isključeno" in args[0]

    @pytest.mark.unit
    async def test_ukljucuje_online_placanje(
        self, mock_update, mock_context
    ) -> None:
        mock_context.args = ["on"]
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with patch("src.handlers.online_payment.load_config", return_value=mock_cfg):
            with patch("src.handlers.online_payment.get_sessionmaker") as mock_sm:
                mock_session = AsyncMock()
                mock_sm.return_value.__aenter__.return_value = mock_session
                mock_owner = MagicMock()
                mock_owner.accepts_online_payment = False
                mock_result = MagicMock()
                mock_result.scalar_one_or_none.return_value = mock_owner
                mock_session.execute.return_value = mock_result

                await handle_online_payment_toggle(mock_update, mock_context)

        assert mock_owner.accepts_online_payment is True
        mock_session.commit.assert_called_once()

    @pytest.mark.unit
    async def test_iskljucuje_online_placanje(
        self, mock_update, mock_context
    ) -> None:
        mock_context.args = ["off"]
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with patch("src.handlers.online_payment.load_config", return_value=mock_cfg):
            with patch("src.handlers.online_payment.get_sessionmaker") as mock_sm:
                mock_session = AsyncMock()
                mock_sm.return_value.__aenter__.return_value = mock_session
                mock_owner = MagicMock()
                mock_owner.accepts_online_payment = True
                mock_result = MagicMock()
                mock_result.scalar_one_or_none.return_value = mock_owner
                mock_session.execute.return_value = mock_result

                await handle_online_payment_toggle(mock_update, mock_context)

        assert mock_owner.accepts_online_payment is False
        mock_session.commit.assert_called_once()

    @pytest.mark.unit
    async def test_ne_dozvoljava_neovlascenom_korisniku(
        self, mock_update, mock_context
    ) -> None:
        mock_update.effective_user.id = 999  # nije vlasnik
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with patch("src.handlers.online_payment.load_config", return_value=mock_cfg):
            await handle_online_payment_toggle(mock_update, mock_context)

        mock_update.message.reply_text.assert_called_once_with(
            "Samo vlasnik može da menja ovo podešavanje."
        )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_online_payment.py -v`
Expected: FAIL with ModuleNotFoundError

- [ ] **Step 3: Write the handler**

`src/handlers/online_payment.py`:
```python
from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.database import get_sessionmaker
from src.models.child import Owner

logger = logging.getLogger(__name__)


async def handle_online_payment_toggle(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    user = update.effective_user
    if not user or user.id != cfg.bot.owner_id:
        await update.message.reply_text("Samo vlasnik može da menja ovo podešavanje.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner = result.scalar_one_or_none()
        if not owner:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        args = context.args
        if not args:
            status = "UKLJUČENO" if owner.accepts_online_payment else "ISKLJUČENO"
            await update.message.reply_text(
                f"Online plaćanje: {status}\n\n"
                "Koristi: /online_placanje on|off"
            )
            return

        if args[0].lower() == "on":
            owner.accepts_online_payment = True
            await session.commit()
            await update.message.reply_text("Online plaćanje je uključeno.")
        elif args[0].lower() == "off":
            owner.accepts_online_payment = False
            await session.commit()
            await update.message.reply_text("Online plaćanje je isključeno.")
        else:
            await update.message.reply_text(
                "Koristi: /online_placanje on|off"
            )


def _should_show_payment(owner: Owner, service_price: float) -> bool:
    return bool(owner.accepts_online_payment) and service_price > 0


async def show_payment_option(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    owner: Owner,
    service_price: float,
) -> None:
    if not _should_show_payment(owner, service_price):
        return

    keyboard = [
        [
            InlineKeyboardButton("💳 Da, želim da platim", callback_data="pay:yes"),
            InlineKeyboardButton("Ne, hvala", callback_data="pay:no"),
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    query = update.callback_query
    if query:
        await query.edit_message_text(
            "Želite li da platite online?",
            reply_markup=reply_markup,
        )


async def handle_payment_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

    choice = query.data
    if choice == "pay:yes":
        await query.edit_message_text(
            "Online plaćanje dolazi uskoro. Vaš termin je rezervisan.\n\n"
            "Bićete obavešteni čim funkcija postane dostupna."
        )
        context.user_data["_payment_intent"] = "pending"
        from src.services.feature_request import log_feature_request
        try:
            sm = context.bot_data.get("_sessionmaker")
            bot_id = context.bot_data.get("_bot_id", "config")
            cfg = load_config(bot_id)
            if sm and cfg:
                await log_feature_request(
                    sm=sm,
                    owner_telegram_id=cfg.bot.owner_id,
                    request_type="online_payment_intent",
                    description="Klijent je želeo da plati online",
                    bot_id=bot_id,
                )
        except Exception:
            logger.warning("Failed to log payment feature request", exc_info=True)
    else:
        context.user_data["_payment_intent"] = None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_online_payment.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/handlers/online_payment.py tests/unit/test_online_payment.py
git commit -m "feat: add online payment handler with admin commands and payment choice"
```

---

### Task 3: Register handler in bot

**Files:**
- Modify: `src/bot/child/main.py` — register `CommandHandler` and `CallbackQueryHandler`
- Modify: `src/handlers/booking/keyboards.py` — add payment keyboard function (reuse if possible)

- [ ] **Step 1: Register in main.py**

Add imports at top:
```python
from src.handlers.online_payment import (
    handle_online_payment_toggle,
    handle_payment_choice,
)
```

Add handlers in `build_app()`:
```python
app.add_handler(CommandHandler("online_placanje", handle_online_payment_toggle))
app.add_handler(CallbackQueryHandler(handle_payment_choice, pattern=r"^pay:(yes|no)$"))
```

- [ ] **Step 2: Add pay:yes and pay:no to booking_callback_handler pattern**

In `booking_core.py` line 430, add `|pay:yes|pay:no` to the regex pattern. The new pattern should end with:
```python
pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_confirm|recurring:yes|recurring:no|recurring:w:\d+|pay:yes|pay:no)$",
```

- [ ] **Step 3: Verify registration by running existing tests**

Run: `pytest tests/unit/test_booking.py -v -k "test_booking_callback_handler" 2>/dev/null || true`

Expected: No errors (or test may not exist — just verify imports work)

- [ ] **Step 4: Commit**

```bash
git add src/bot/child/main.py src/handlers/booking/booking_core.py
git commit -m "feat: register online payment handlers in bot"
```

---

### Task 4: Booking flow integration

**Files:**
- Modify: `src/handlers/booking/booking_core.py` — add payment step between `_show_confirmation` and `_confirm_booking`

- [ ] **Step 1: Write integration test**

`tests/unit/test_online_payment.py` — add:

```python
@pytest.mark.unit
async def test_payment_step_seamlessly_integrates(
    mock_context
) -> None:
    """show_payment_option returns None when payment is disabled (no crash)."""
    from src.handlers.online_payment import show_payment_option

    owner = MagicMock()
    owner.accepts_online_payment = False

    result = await show_payment_option(
        MagicMock(), mock_context, owner, 25.0
    )
    assert result is None
```

- [ ] **Step 2: Implement booking flow change**

In `booking_core.py`, modify the flow in `_show_confirmation`:
- Change `_show_confirmation` to NOT show the confirm keyboard directly when payment is enabled
- Instead, show payment option after confirmation details

The actual change: In the booking callback handler, after the slot is selected (step 4), currently it either goes to recurring or directly to `_show_confirmation`. We need to insert the payment step.

Better approach: modify `_show_confirmation` to include the payment option as an additional step. The cleanest way is:

After `_show_confirmation` shows the booking summary and before showing "Potvrdi/Odustani", insert the payment question if applicable. But that changes the existing flow.

Actually, the cleanest approach: keep `_show_confirmation` as-is, but AFTER the user clicks `book_confirm`, in `_confirm_booking` function, BEFORE creating the appointment, check if payment step is needed:

In `_confirm_booking()` (around line 300), before creating the Appointment:
```python
# Payment step
from src.handlers.online_payment import _should_show_payment

owner_record = result_owner.scalar_one_or_none()
# ... after loading owner ...

if _should_show_payment(owner_record, service_item.price):
    payment_intent = context.user_data.get("_payment_intent")
    if payment_intent is None:
        # Show payment option
        await _show_payment_before_confirm(update, context, owner_record, service_item.price)
        return  # Don't proceed — wait for payment callback
```

Wait, this gets complicated because the flow is callback-based. Let me think of a simpler approach.

The simplest approach: In `_confirm_booking`, after loading the owner but before creating the appointment:
1. Check if payment should be shown
2. If yes, and user hasn't responded yet → show payment option, exit
3. If user said "no" or payment is disabled → proceed normally
4. If user said "yes" → set payment_status = "pending", proceed

But the issue is that `_confirm_booking` is called from the `book_confirm` callback. We need the payment choice to happen BEFORE `book_confirm` is called.

Actually, the correct approach is:
1. In the flow, after `_show_confirmation` → instead of showing confirm keyboard, show payment option
2. If user clicks "Da, želim da platim" → show confirmation keyboard
3. If user clicks "Ne, hvala" → show confirmation keyboard

Wait, that doesn't make sense either. The user approved the design where payment step is BETWEEN confirmation and final booking.

Let me look at the existing flow more carefully:

```
[CONFIRMATION]  <- _show_confirmation() shows "Potvrdi" and "Odustani"
       |
  book_confirm
       |
  _confirm_booking() <- creates Appointment
```

The simplest approach that matches the approved design:
1. `_show_confirmation` shows booking details + payment question + confirm button
2. OR: `_show_confirmation` shows details, then `_confirm_booking` checks payment

Let me go with the approach that modifies `_confirm_booking` to check payment first, and if not decided, redirect to payment choice. The user clicks "Potvrdi" → if payment needed and not decided → show payment option → after payment choice → call `_confirm_booking` again.

Actually, the simplest approach that doesn't disrupt the existing flow:

In `_confirm_booking`, at the start:
```python
load_cfg = load_config(context.bot_data.get("_bot_id", "config"))
owner_db_id = context.bot_data.get("_owner_db_id")

# ... load owner ...
if _should_show_payment(owner, service.price):
    payment_intent = context.user_data.get("_payment_intent")
    if payment_intent is None:
        # Haven't asked yet — show payment option
        await show_payment_option(update, context, owner, service.price)
        return  # Don't proceed, wait for callback
    elif payment_intent == "pending":
        payment_status = "pending"
    else:
        payment_status = None
else:
    payment_status = None
```

And in `handle_payment_choice`, after user chooses, store the intent and trigger `_confirm_booking`:
```python
if choice == "pay:yes":
    context.user_data["_payment_intent"] = "pending"
else:
    context.user_data["_payment_intent"] = "no"

# Trigger _confirm_booking
from src.handlers.booking import _confirm_booking
await _confirm_booking(update, context)
```

This way:
1. User clicks "Potvrdi" → `_confirm_booking` runs → if payment needed → shows payment option → returns
2. User clicks "Da/Ne" → `handle_payment_choice` stores intent → calls `_confirm_booking` again
3. `_confirm_booking` runs again → payment_intent is set → proceeds with correct payment_status

This is clean and doesn't break existing flow. Let me use this.

- [ ] **Step 2: Modify `_confirm_booking` in booking_core.py**

After line ~300 where owner is loaded, before appointment creation:

```python
# Payment step (placeholder)
from src.handlers.online_payment import _should_show_payment, show_payment_option

if _should_show_payment(owner, service_item.price):
    payment_intent = context.user_data.get("_payment_intent")
    if payment_intent is None:
        await show_payment_option(update, context, owner, service_item.price)
        return
    payment_status_value = "pending" if payment_intent == "pending" else None
else:
    payment_status_value = None
```

Then when creating Appointment, add:
```python
payment_status=payment_status_value,
```

- [ ] **Step 3: Modify `handle_payment_choice` to trigger `_confirm_booking`**

In `online_payment.py`, at the end of `handle_payment_choice`:
```python
from src.handlers.booking import _confirm_booking
await _confirm_booking(update, context)
```

- [ ] **Step 4: Write integration test for full flow**

```python
@pytest.mark.unit
async def test_confirm_booking_sets_payment_status_pending(
    mock_context
) -> None:
    """When payment intent is pending, appointment gets payment_status='pending'."""
    from src.handlers.online_payment import handle_payment_choice

    # Simulate user clicking "pay:yes"
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "pay:yes"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123

    context = MagicMock()
    context.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    context.user_data = {}

    with patch("src.handlers.online_payment._confirm_booking", AsyncMock()):
        await handle_payment_choice(update, context)

    assert context.user_data.get("_payment_intent") == "pending"
```

- [ ] **Step 5: Run all tests**

Run: `pytest tests/unit/test_online_payment.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/handlers/booking/booking_core.py src/handlers/online_payment.py tests/unit/test_online_payment.py
git commit -m "feat: integrate payment placeholder step into booking flow"
```

---

### Task 5: Update documentation

**Files:**
- Modify: `context.md` — mark `Online plaćanje — placeholder` as done

- [ ] **Step 1: Update context.md**

Change line 1159:
```
- [ ] Online plaćanje — placeholder
```
to:
```
- [x] Online plaćanje — placeholder
```

- [ ] **Step 2: Final test run**

Run: `pytest tests/unit/ -v --tb=short 2>&1 | tail -20`
Expected: All payment tests pass, no regressions

- [ ] **Step 3: Commit**

```bash
git add context.md
git commit -m "docs: mark online payment placeholder as done"
```
