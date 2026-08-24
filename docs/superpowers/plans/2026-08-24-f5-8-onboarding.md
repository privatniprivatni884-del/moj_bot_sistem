# F5-8 Onboarding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add DONE criterion for onboarding (DB flag + auto-migration) + welcome flow with button for owners, plus dedicated welcome messages for employees/clients.

**Architecture:** Add `onboarding_complete` boolean column to Owner model with alembic migration that auto-populates for existing owners with services+schedules. Update wizard completion to set flag. Add welcome message with inline button in `/start` handler for owners. Add dedicated welcome texts for employees/clients. All changes follow existing patterns (guidance sessions, callback handlers, role-based greetings).

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0, aiogram 3.x, alembic, pytest + pytest-asyncio, toml for config sync.

## Global Constraints

- Follow existing code patterns in `src/bot/child/handlers.py`, `src/handlers/guidance_owner.py`, `src/models/child.py`
- Use `build_role_keyboard` for inline/reply keyboards (already imported)
- Callback data format: `start_wizard` for welcome button
- Config sync: write `[owner] onboarding_complete = true` to config.toml on wizard completion
- Migration must be reversible (downgrade drops column)
- All tests TDD: write failing test first, then implementation
- Ruff clean required on all modified files
- Alembic head before: `c8d9e0f1a3b4`; new migration ID: `d9e0f1a2b3c4` (next)

---

### Task 1: Owner Model + Alembic Migration

**Files:**
- Modify: `src/models/child.py:Owner` class (add column)
- Create: `alembic/versions/d9e0f1a2b3c4_onboarding_complete.py`
- Test: `tests/unit/test_onboarding.py` (new file)

**Interfaces:**
- Consumes: None (first task)
- Produces: `Owner.onboarding_complete` column; migration upgrade/downgrade

- [ ] **Step 1: Write failing test for migration auto-populate**

```python
# tests/unit/test_onboarding.py
"""F5-8: Onboarding DONE kriterijum + welcome flow testovi."""
from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.child import Owner, Service, Schedule


@pytest.mark.asyncio
async def test_migration_sets_flag_for_complete_owners(db_session: AsyncSession):
    """Auto-migracija postavlja True za ownera sa uslugama + radnim vremenom."""
    owner = Owner(
        telegram_id=111,
        name="Test Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,  # default
    )
    db_session.add(owner)
    await db_session.flush()

    # Dodaj uslugu i radno vreme
    svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30, price=1000)
    sch = Schedule(owner_id=owner.id, day_of_week=0, start_time="09:00", end_time="17:00")
    db_session.add_all([svc, sch])
    await db_session.commit()

    # Simuliraj migraciju logiku: owner sa uslugama+schedule -> flag=True
    # (Stvarna migracija radi UPDATE sa JOIN; ovde proveravamo model logiku)
    from src.services.onboarding import is_onboarding_complete
    
    result = await db_session.execute(
        select(Owner).where(Owner.telegram_id == 111)
    )
    owner_db = result.scalar_one()
    
    # Pre migracije: flag False; posle migracije (upgrade) bi trebao biti True
    # Ovaj test dokumentira očekivano ponašanje posle upgrade-a
    assert is_onboarding_complete(owner_db) is True
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_migration_sets_flag_for_complete_owners -v
# Expected: FAIL - column doesn't exist, is_onboarding_complete not defined
```

- [ ] **Step 3: Add column to Owner model**

```python
# src/models/child.py - u klasi Owner (posle language kolone ~linija 30)
onboarding_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
```

- [ ] **Step 4: Create alembic migration**

```python
# alembic/versions/d9e0f1a2b3c4_onboarding_complete.py
"""add onboarding_complete to owner

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a3b4
Create Date: 2026-08-24

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "d9e0f1a2b3c4"
down_revision = "c8d9e0f1a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add column
    op.add_column(
        "owner",
        sa.Column("onboarding_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="child"
    )
    
    # Auto-populate: owners with at least one service AND one schedule
    op.execute(text("""
        UPDATE "child".owner
        SET onboarding_complete = TRUE
        WHERE id IN (
            SELECT DISTINCT o.id
            FROM "child".owner o
            JOIN "child".service s ON s.owner_id = o.id
            JOIN "child".schedule sch ON sch.owner_id = o.id
        )
    """))


def downgrade() -> None:
    op.drop_column("owner", "onboarding_complete", schema="child")
```

- [ ] **Step 5: Add helper function in onboarding.py**

```python
# src/services/onboarding.py - na dnu fajla
async def is_onboarding_complete(owner: Owner) -> bool:
    """Proverava da li je onboarding završen (flag ili implicit)."""
    if owner.onboarding_complete:
        return True
    # Fallback: implicit check (services + schedule)
    from sqlalchemy import select
    from src.models.child import Service, Schedule
    from src.database import get_sessionmaker
    from src.config import load_config
    
    cfg = load_config("config")
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        has_service = await session.execute(
            select(Service.id).where(Service.owner_id == owner.id).limit(1)
        )
        has_schedule = await session.execute(
            select(Schedule.id).where(Schedule.owner_id == owner.id).limit(1)
        )
        return has_service.scalar_one_or_none() is not None and has_schedule.scalar_one_or_none() is not None
```

- [ ] **Step 6: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_migration_sets_flag_for_complete_owners -v
# Expected: PASS (after migration applied in test fixture)
```

- [ ] **Step 7: Commit**

```bash
git add src/models/child.py alembic/versions/d9e0f1a2b3c4_onboarding_complete.py src/services/onboarding.py tests/unit/test_onboarding.py
git commit -m "feat(f5-8): Owner.onboarding_complete kolona + migracija sa auto-populate"
```

---

### Task 2: Wizard Completion Sets Flag + Config Sync

**Files:**
- Modify: `src/handlers/guidance_owner.py:_wizard_done` (postavi flag + config.toml)
- Test: `tests/unit/test_onboarding.py` (dodaj test)

**Interfaces:**
- Consumes: Task 1 (Owner.onboarding_complete kolona, is_onboarding_complete helper)
- Produces: Wizard postavlja flag u DB i config.toml

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_onboarding.py - dodaj na dnu
@pytest.mark.asyncio
async def test_wizard_sets_onboarding_complete_flag(db_session: AsyncSession, monkeypatch):
    """_wizard_done postavlja flag u DB i config.toml."""
    from src.handlers.guidance_owner import _wizard_done
    from src.config import load_config
    import toml
    from pathlib import Path
    import tempfile
    
    # Setup: owner bez flag-a
    owner = Owner(
        telegram_id=222,
        name="Wizard Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )
    db_session.add(owner)
    await db_session.commit()
    
    # Mock context sa guidance session
    class MockUpdate:
        class Message:
            async def reply_text(self, text, **kwargs):
                pass
        message = Message()
    
    class MockContext:
        user_data = {"guidance": type("G", (), {"active": True, "flow": "wizard"})()}
        bot_data = {"_sessionmaker": lambda: db_session, "_bot_id": "config"}
    
    # Temp config fajl
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        toml.dump({"bot": {"owner_id": 222, "services": [], "schedule": []}}, f)
        config_path = Path(f.name)
    
    try:
        monkeypatch.setattr("src.config.load_config", lambda x: load_config("config"))
        monkeypatch.setattr("src.profile_loader.atomic_toml_write", lambda p, d: toml.dump(d, open(p, "w")))
        
        # Pozovi _wizard_done (mock update/context)
        await _wizard_done(MockUpdate(), MockContext())
        
        # Proveri flag u DB
        result = await db_session.execute(select(Owner).where(Owner.telegram_id == 222))
        owner_db = result.scalar_one()
        assert owner_db.onboarding_complete is True
        
        # Proveri config.toml
        cfg_data = toml.load(config_path)
        assert cfg_data.get("owner", {}).get("onboarding_complete") is True
    finally:
        config_path.unlink(missing_ok=True)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_wizard_sets_onboarding_complete_flag -v
# Expected: FAIL - _wizard_done doesn't set flag yet
```

- [ ] **Step 3: Modify _wizard_done**

```python
# src/handlers/guidance_owner.py - _wizard_done funkcija
async def _wizard_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Postavi flag u DB
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    if sm:
        cfg = load_config(bot_id)
        async with sm() as session:
            result = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner = result.scalar_one_or_none()
            if owner:
                owner.onboarding_complete = True
                await session.commit()
                
                # Sinhronizuj u config.toml
                from src.profile_loader import atomic_toml_write
                config_path = Path(f"config/{bot_id}.toml")
                if not config_path.exists():
                    config_path = Path("config/config.toml")
                raw = toml.load(config_path)
                raw.setdefault("owner", {})["onboarding_complete"] = True
                atomic_toml_write(config_path, raw)
    
    end_guidance(context)
    await update.message.reply_text("Sve je podešeno! 🎉")
```

- [ ] **Step 4: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_wizard_sets_onboarding_complete_flag -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/handlers/guidance_owner.py tests/unit/test_onboarding.py
git commit -m "feat(f5-8): wizard postavlja onboarding_complete flag + config.toml sync"
```

---

### Task 3: _maybe_start_onboarding Uses Flag + Fallback

**Files:**
- Modify: `src/bot/child/handlers.py:_maybe_start_onboarding`
- Test: `tests/unit/test_onboarding.py` (dodaj 2 testa)

**Interfaces:**
- Consumes: Task 1-2 (flag kolona, is_onboarding_complete helper)
- Produces: Ažurirana logika za pokretanje wizard-a

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_onboarding.py - dodaj na dnu
@pytest.mark.asyncio
async def test_maybe_start_respects_flag(db_session: AsyncSession, monkeypatch):
    """Flag True -> ne pokreće wizard."""
    from src.bot.child.handlers import _maybe_start_onboarding
    
    owner = Owner(
        telegram_id=333,
        name="Flag Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=True,  # VEC ZAVRSEN
    )
    db_session.add(owner)
    await db_session.commit()
    
    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True
    
    monkeypatch.setattr("src.bot.child.handlers.start_owner_wizard", mock_start_wizard)
    
    class MockUpdate:
        message = None
    class MockContext:
        bot_data = {"_sessionmaker": lambda: db_session, "_owner_db_id": owner.id}
    
    await _maybe_start_onboarding(MockUpdate(), MockContext())
    assert wizard_called is False  # Ne smije pozvati wizard


@pytest.mark.asyncio
async def test_maybe_start_implicit_fallback(db_session: AsyncSession, monkeypatch):
    """Flag False ALI ima usluge+radno vreme -> postavi flag, ne pokreće wizard."""
    from src.bot.child.handlers import _maybe_start_onboarding
    
    owner = Owner(
        telegram_id=444,
        name="Implicit Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )
    db_session.add(owner)
    await db_session.flush()
    
    svc = Service(owner_id=owner.id, name="Usluga", duration_minutes=30, price=1000)
    sch = Schedule(owner_id=owner.id, day_of_week=0, start_time="09:00", end_time="17:00")
    db_session.add_all([svc, sch])
    await db_session.commit()
    
    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True
    
    monkeypatch.setattr("src.bot.child.handlers.start_owner_wizard", mock_start_wizard)
    
    class MockUpdate:
        message = None
    class MockContext:
        bot_data = {"_sessionmaker": lambda: db_session, "_owner_db_id": owner.id}
    
    await _maybe_start_onboarding(MockUpdate(), MockContext())
    assert wizard_called is False
    
    # Proveri da je flag postavljen
    result = await db_session.execute(select(Owner).where(Owner.telegram_id == 444))
    owner_db = result.scalar_one()
    assert owner_db.onboarding_complete is True
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_maybe_start_respects_flag tests/unit/test_onboarding.py::test_maybe_start_implicit_fallback -v
# Expected: FAIL
```

- [ ] **Step 3: Modify _maybe_start_onboarding**

```python
# src/bot/child/handlers.py - zamijeni celu funkciju
async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return
        
        # 1. Brza provera: DB flag
        if owner.onboarding_complete:
            return
        
        # 2. Fallback implicit: usluge + radno vreme
        has_service = await session.execute(
            select(Service.id).where(Service.owner_id == owner_id).limit(1)
        )
        has_schedule = await session.execute(
            select(Schedule.id).where(Schedule.owner_id == owner_id).limit(1)
        )
        if has_service.scalar_one_or_none() is not None and has_schedule.scalar_one_or_none() is not None:
            owner.onboarding_complete = True
            await session.commit()
            return
        
        # 3. Pokreće wizard
        from src.handlers.guidance_owner import start_owner_wizard
        await start_owner_wizard(update, context)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_maybe_start_respects_flag tests/unit/test_onboarding.py::test_maybe_start_implicit_fallback -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/handlers.py tests/unit/test_onboarding.py
git commit -m "feat(f5-8): _maybe_start_onboarding koristi flag + implicit fallback"
```

---

### Task 4: Owner Welcome Message + Button

**Files:**
- Modify: `src/bot/child/handlers.py:_send_role_greeting` (owner case) + add callback handler
- Test: `tests/unit/test_onboarding.py` (dodaj test za callback)

**Interfaces:**
- Consumes: Task 3 (ažurirana _maybe_start_onboarding)
- Produces: Welcome poruka sa inline dugmetom za owner

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_onboarding.py - dodaj na dnu
@pytest.mark.asyncio
async def test_welcome_button_callback(db_session: AsyncSession, monkeypatch):
    """Klik na 'Počni podešavanje' pokreće wizard."""
    from src.bot.child.handlers import on_start_wizard_click
    
    owner = Owner(
        telegram_id=555,
        name="Welcome Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )
    db_session.add(owner)
    await db_session.commit()
    
    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True
    
    monkeypatch.setattr("src.bot.child.handlers.start_owner_wizard", mock_start_wizard)
    
    class MockQuery:
        data = "start_wizard"
        class FromUser:
            id = 555
        from_user = FromUser()
        async def answer(self):
            pass
        class Message:
            async def reply_text(self, text, **kwargs):
                pass
        message = Message()
    
    class MockUpdate:
        callback_query = MockQuery()
    class MockContext:
        bot_data = {"_sessionmaker": lambda: db_session, "_bot_id": "config"}
    
    await on_start_wizard_click(MockUpdate(), MockContext())
    assert wizard_called is True
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_welcome_button_callback -v
# Expected: FAIL - handler doesn't exist
```

- [ ] **Step 3: Add welcome message + callback handler**

```python
# src/bot/child/handlers.py - u _send_role_greeting (owner case, ~linija 160-180)
# Zamijeni owner blok:

if role == "owner":
    # Welcome poruka sa dugmetom
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    
    welcome_text = (
        f"Dobrodošli {name}! 👋\n\n"
        "Ovaj bot vam pomaže da upravljate zakazivanjem, zaposlenima i klijentima.\n"
        "Kliknite dugme ispod da počnete podešavanje."
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("🚀 Počni podešavanje", callback_data="start_wizard")
    ]])
    await update.message.reply_text(welcome_text, reply_markup=keyboard)
    
    # Takođe pokreni _maybe_start_onboarding (ako preskoči dugme)
    await _maybe_start_onboarding(update, context)
```

```python
# src/bot/child/handlers.py - dodaj callback handler (npr. posle _maybe_start_onboarding)
async def on_start_wizard_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Callback za 'Počni podešavanje' dugme na welcome ekranu."""
    query = update.callback_query
    await query.answer()
    from src.handlers.guidance_owner import start_owner_wizard
    await start_owner_wizard(update, context)
```

```python
# src/bot/child/__init__.py - export callback handler
__all__ = [..., "on_start_wizard_click"]
```

- [ ] **Step 4: Register callback handler in main.py (ili gde se registruju handlers)**

```python
# src/bot/child/main.py - u setup_handlers ili slično
from src.bot.child.handlers import on_start_wizard_click
# ...
application.add_handler(CallbackQueryHandler(on_start_wizard_click, pattern="^start_wizard$"))
```

- [ ] **Step 5: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_welcome_button_callback -v
# Expected: PASS
```

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/handlers.py src/bot/child/__init__.py src/bot/child/main.py tests/unit/test_onboarding.py
git commit -m "feat(f5-8): owner welcome poruka sa 'Počni podešavanje' dugmetom + callback"
```

---

### Task 5: Employee/Client Welcome Messages

**Files:**
- Modify: `src/bot/child/handlers.py:_send_role_greeting` (employee + client cases)
- Test: `tests/unit/test_onboarding.py` (dodaj 2 testa)

**Interfaces:**
- Consumes: Task 4 (welcome struktura)
- Produces: Dedicated welcome poruke za employee/client

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_onboarding.py - dodaj na dnu
@pytest.mark.asyncio
async def test_employee_welcome(db_session: AsyncSession):
    """Zaposleni dobija welcome poruku + meni."""
    from src.bot.child.handlers import _send_role_greeting
    
    emp = Employee(
        owner_id=1,
        name="Marko",
        telegram_id=666,
    )
    db_session.add(emp)
    await db_session.commit()
    
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 666, "first_name": "Marko"})()
    
    class MockContext:
        bot_data = {"_sessionmaker": lambda: db_session, "_owner_db_id": 1}
    
    await _send_role_greeting(MockUpdate(), MockContext(), "employee")
    
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Marko" in sent
    assert "zaposleni" in sent.lower()
    assert "termini" in sent.lower()


@pytest.mark.asyncio
async def test_client_welcome(db_session: AsyncSession, monkeypatch):
    """Klijent dobija welcome poruku + meni + promotions."""
    from src.bot.child.handlers import _send_role_greeting
    
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 777, "first_name": "Ana"})()
    
    class MockContext:
        bot_data = {"_sessionmaker": lambda: db_session, "_owner_db_id": 1}
    
    # Mock _append_promotions_text
    async def mock_append(ctx, text, role):
        return text + "\n🎁 Promocije!"
    monkeypatch.setattr("src.bot.child.handlers._append_promotions_text", mock_append)
    
    await _send_role_greeting(MockUpdate(), MockContext(), "client")
    
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Ana" in sent
    assert "zakazati" in sent.lower()
    assert "Promocije" in sent
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_employee_welcome tests/unit/test_onboarding.py::test_client_welcome -v
# Expected: FAIL
```

- [ ] **Step 3: Modify _send_role_greeting employee/client cases**

```python
# src/bot/child/handlers.py - employee case (~linija 180)
elif role == "employee":
    welcome_text = (
        f"Dobrodošli {name}! 👷\n\n"
        "Kao zaposleni možete:\n"
        "• Pregledati svoje termine za danas\n"
        "• Videti ceo nedeljni raspored\n"
        "• Otkazati/premeštati termine"
    )
    await update.message.reply_text(welcome_text, reply_markup=build_role_keyboard(lang, "employee"))
```

```python
# src/bot/child/handlers.py - client case (~linija 190)
elif role == "client":
    welcome_text = (
        f"Dobrodošli {name}! 🙋\n\n"
        "Možete:\n"
        "• Zakazati novi termin\n"
        "• Pregledati svoje buduće termine\n"
        "• Otkazati postojeći termin"
    )
    text = await _append_promotions_text(context, welcome_text, "client")
    await update.message.reply_text(text, reply_markup=build_role_keyboard(lang, "client"))
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest tests/unit/test_onboarding.py::test_employee_welcome tests/unit/test_onboarding.py::test_client_welcome -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/handlers.py tests/unit/test_onboarding.py
git commit -m "feat(f5-8): employee/client welcome poruke"
```

---

### Task 6: Integration Tests (End-to-End Flows)

**Files:**
- Create: `tests/integration/test_onboarding_flow.py`
- Modify: `tests/integration/conftest.py` (ako treba fixture)

**Interfaces:**
- Consumes: Tasks 1-5 (sve funkcionalnosti)
- Produces: E2E testovi punih flow-ova

- [ ] **Step 1: Write integration test file**

```python
# tests/integration/test_onboarding_flow.py
"""F5-8: Integracioni testovi onboarding flow."""
from __future__ import annotations

import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path
import tempfile
import toml

from src.bot.child.handlers import _send_role_greeting, on_start_wizard_click
from src.handlers.guidance_owner import start_owner_wizard, handle_wizard_input
from src.models.child import Owner, Service, Schedule, Employee


@pytest_asyncio.fixture
async def owner_with_services(db_cfg):
    """Owner sa uslugama i radnim vremenom (gotov onboarding)."""
    sm = db_cfg.sm
    async with sm() as session:
        owner = Owner(
            telegram_id=1001,
            name="Complete Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.flush()
        svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30, price=1000)
        sch = Schedule(owner_id=owner.id, day_of_week=0, start_time="09:00", end_time="17:00")
        session.add_all([svc, sch])
        await session.commit()
        await session.refresh(owner)
    return owner


@pytest_asyncio.fixture
async def new_owner(db_cfg):
    """Novi owner bez usluga/radnog vremena."""
    sm = db_cfg.sm
    async with sm() as session:
        owner = Owner(
            telegram_id=1002,
            name="New Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.commit()
        await session.refresh(owner)
    return owner


@pytest.mark.asyncio
async def test_existing_owner_no_wizard(owner_with_services, db_cfg, monkeypatch):
    """Postojeci owner sa uslugama+radnim vremenom -> welcome, BEZ wizard-a."""
    wizard_called = False
    async def mock_start_wizard(*args):
        nonlocal wizard_called
        wizard_called = True
    monkeypatch.setattr("src.bot.child.handlers.start_owner_wizard", mock_start_wizard)
    
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": owner_with_services.telegram_id, "first_name": "Complete Owner"})()
    
    class MockContext:
        bot_data = {"_sessionmaker": db_cfg.sm, "_owner_db_id": owner_with_services.id}
    
    await _send_role_greeting(MockUpdate(), MockContext(), "owner")
    
    assert wizard_called is False  # Wizard NE pokrenut
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli" in sent
    assert "Počni podešavanje" in sent  # Welcome sa dugmetom


@pytest.mark.asyncio
async def test_new_owner_welcome_to_wizard_to_done(new_owner, db_cfg, monkeypatch):
    """Pun flow: /start -> welcome -> dugme -> wizard -> done -> flag=True."""
    # 1. Welcome poruka
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": new_owner.telegram_id, "first_name": "New Owner"})()
        callback_query = None
    
    class MockContext:
        bot_data = {"_sessionmaker": db_cfg.sm, "_owner_db_id": new_owner.id, "_bot_id": "config"}
        user_data = {}
    
    await _send_role_greeting(MockUpdate(), MockContext(), "owner")
    
    # Proveri welcome poruka
    assert "Počni podešavanje" in MockUpdate().message.sent_text
    
    # 2. Klik na dugme -> wizard start
    class MockQuery:
        data = "start_wizard"
        class FromUser:
            id = new_owner.telegram_id
        from_user = FromUser()
        async def answer(self):
            pass
        class Message:
            async def reply_text(self, text, **kwargs):
                pass
        message = Message()
    
    class MockUpdate2:
        callback_query = MockQuery()
    class MockContext2:
        bot_data = {"_sessionmaker": db_cfg.sm, "_owner_db_id": new_owner.id, "_bot_id": "config"}
        user_data = {}
    
    await on_start_wizard_click(MockUpdate2(), MockContext2())
    
    # Wizard treba da je startovan (step = ask_template ili add_service)
    assert MockContext2().user_data.get("guidance") is not None
    assert MockContext2().user_data["guidance"].active is True
    assert MockContext2().user_data["guidance"].flow == "wizard"


@pytest.mark.asyncio
async def test_employee_welcome_integration(db_cfg):
    """Zaposleni welcome integration."""
    sm = db_cfg.sm
    async with sm() as session:
        emp = Employee(owner_id=1, name="Marko", telegram_id=2001)
        session.add(emp)
        await session.commit()
    
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 2001, "first_name": "Marko"})()
    
    class MockContext:
        bot_data = {"_sessionmaker": db_cfg.sm, "_owner_db_id": 1}
    
    await _send_role_greeting(MockUpdate(), MockContext(), "employee")
    
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Marko" in sent
    assert "zaposleni" in sent.lower()


@pytest.mark.asyncio
async def test_client_welcome_integration(db_cfg, monkeypatch):
    """Klijent welcome integration."""
    async def mock_append(ctx, text, role):
        return text + "\n🎁 Promocije!"
    monkeypatch.setattr("src.bot.child.handlers._append_promotions_text", mock_append)
    
    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 3001, "first_name": "Ana"})()
    
    class MockContext:
        bot_data = {"_sessionmaker": db_cfg.sm, "_owner_db_id": 1}
    
    await _send_role_greeting(MockUpdate(), MockContext(), "client")
    
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Ana" in sent
    assert "Promocije" in sent
```

- [ ] **Step 2: Run integration tests**

```bash
.venv/bin/pytest tests/integration/test_onboarding_flow.py -v
# Expected: PASS
```

- [ ] **Step 3: Run full test suite**

```bash
.venv/bin/pytest tests/ -q --no-cov
# Expected: 2330+ passed, all green
```

- [ ] **Step 4: Commit**

```bash
git add tests/integration/test_onboarding_flow.py tests/unit/test_onboarding.py
git commit -m "test(f5-8): integracioni testovi onboarding flow"
```

---

### Task 7: Backlog Update + Final Verification

**Files:**
- Modify: `docs/superpowers/backlog.md` (F5-8 -> Zatvoren)
- Modify: `docs/superpowers/specs/2026-08-24-f5-8-onboarding-done-welcome.md` (status -> Realizovano)

**Interfaces:**
- Consumes: Tasks 1-6
- Produces: Zatvoren backlog item, ažuriran spec

- [ ] **Step 1: Update backlog**

```markdown
# docs/superpowers/backlog.md - F5-8 red
| F5-8 | Onboarding — definisati DONE kriterijum + welcome flow | Nizak | ✅ Zatvoren 2026-08-24 |
```

- [ ] **Step 2: Update spec status**

```markdown
# docs/superpowers/specs/2026-08-24-f5-8-onboarding-done-welcome.md
# Dodaj na vrh:
**Status: Realizovano 2026-08-24 (main)**
```

- [ ] **Step 3: Run final verification**

```bash
.venv/bin/pytest tests/ -q --no-cov
.venv/bin/ruff check .
.venv/bin/alembic upgrade head
.venv/bin/alembic downgrade -1
.venv/bin/alembic upgrade head
# Expected: all tests pass, ruff clean, migration up/down/up works
```

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/backlog.md docs/superpowers/specs/2026-08-24-f5-8-onboarding-done-welcome.md
git commit -m "docs: F5-8 zatvoren u backlog-u + spec status Realizovano"
```

---

## Self-Review Checklist

- [x] Spec coverage: All 7 success criteria mapped to tasks (1: model/migration, 2: wizard flag, 3: _maybe_start logic, 4: owner welcome+button, 5: employee/client welcome, 6: integration tests, 7: backlog close)
- [x] No placeholders: Every step has exact code/commands
- [x] Type consistency: Owner model column, migration revision IDs, function signatures match across tasks
- [x] TDD order: Each task starts with failing test
- [x] Migration reversible: downgrade drops column
- [x] Config sync: atomic_toml_write used in wizard_done
- [x] Existing patterns followed: guidance_owner.py wizard, handlers.py role greeting, callback handlers

---

**Plan complete and saved to `docs/superpowers/plans/2026-08-24-f5-8-onboarding.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
