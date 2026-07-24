# Onboarding Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** New owners get an auto-triggered setup wizard on first `/start` that collects services, employees, working hours, locations, and persists everything to DB.

**Architecture:** Two tasks — (1) implement missing wizard steps (hours + locations), (2) auto-start wizard for new owners. Both modify `src/handlers/guidance_owner.py` and `src/bot/child.py`.

**Tech Stack:** Python 3.11, python-telegram-bot, SQLAlchemy async, pytest-asyncio

## Global Constraints
- Every function must have a test (TDD)
- Use existing mocking patterns: `AsyncMock`, `MagicMock`, `@patch`
- Follow ruff rules: line-length 100, `from __future__ import annotations`
- Day-of-week format: `pon`, `uto`, `sre`, `čet`, `pet`, `sub`, `ned`
- Time format: `HH:MM` (24h)

---
### Task 1: Implement `_wizard_set_hours` + persist hours/locations to DB

**Files:**
- Modify: `src/handlers/guidance_owner.py` — replace `_wizard_set_hours` placeholder, add `set_hours`+`add_location` handlers in `_wizard_next_step`, fix `_wizard_add_location` reply, add DB persistence
- Test: `tests/unit/test_guidance_owner.py`

**Interfaces:**
- Consumes: `GuidanceSession.data["hours"]` — list of `(day_str, start_str, end_str)` tuples
- Consumes: `GuidanceSession.data["locations"]` — list of address strings
- Produces: `_wizard_set_hours(update, context) -> bool` — validates & accumulates hours
- Extends: `_wizard_next_step` — persists hours (Schedule) and locations (Location) on "gotovo"
- Fixes: `_wizard_add_location` reply text + adds DB persistence

**Models mapping:**
- `Schedule(owner_id, day_of_week=int 0-6, start_time=time, end_time=time)`
- `Location(owner_id, name=str, address=str, is_active=True)`
- Day name→int: `{"pon":0,"uto":1,"sre":2,"čet":3,"pet":4,"sub":5,"ned":6}`

**⚠️ Pre-flight notes:**
- "gotovo" during `set_hours` routes through `_wizard_next_step`, NOT `_wizard_set_hours` — persist there
- Add `time` from `datetime`, plus `Schedule` + `Location` model imports
- `_wizard_add_location` already saves to session data; fix reply and add DB persistence

- [ ] **Step 1: Read existing test patterns**

Read `tests/unit/test_guidance_owner.py` to understand fixture patterns.

- [ ] **Step 2: Write failing tests**

```python
# Add to TestOwnerWizard class

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_valid(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "pon 09:00 17:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    mock_context.bot_data["_sessionmaker"] = MagicMock()
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    assert mock_context.user_data["guidance"].data["hours"] == [("pon", "09:00", "17:00")]

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_gotovo_advances(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "gotovo"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    mock_context.user_data["guidance"].data["hours"] = [("pon", "09:00", "17:00")]
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    assert mock_context.user_data["guidance"].step == "ask_locations"

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_invalid_format(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "losa komanda"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Neispravan format" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_invalid_day(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "xyz 09:00 17:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Nepoznat" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_invalid_time(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "pon 99:00 17:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Neispravno" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_start_after_end(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "pon 17:00 09:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "pre završnog" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_add_location_saves(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "Knez Mihailova 5"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_location")
    mock_context.user_data["guidance"].data["locations"] = []
    mock_context.bot_data["_sessionmaker"] = MagicMock()
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    assert "Knez Mihailova 5" in mock_context.user_data["guidance"].data["locations"]
    args = mock_update.message.reply_text.call_args[0][0]
    assert "dodata" in args.lower()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/unit/test_guidance_owner.py::TestOwnerWizard -v`
Expected: The new tests fail because `_wizard_set_hours` is a placeholder and `_wizard_add_location` reply text says "funkcija u pripremi".

- [ ] **Step 4: Add imports at top of guidance_owner.py**

Add `from datetime import time` and update model imports to include `Schedule, Location`:
```
from src.models.child import Employee, Location, Owner, Schedule, Service
```

- [ ] **Step 5: Replace `_wizard_set_hours` implementation**

```python
async def _wizard_set_hours(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text.strip()
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text(
            "Neispravan format. Koristite: dan HH:MM HH:MM\n"
            "Primer: pon 09:00 17:00"
        )
        return True

    day, start_str, end_str = parts
    valid_days = {"pon", "uto", "sre", "čet", "pet", "sub", "ned"}
    if day not in valid_days:
        await update.message.reply_text(f"Nepoznat dan: {day}.")
        return True

    try:
        start = time.fromisoformat(start_str)
        end = time.fromisoformat(end_str)
    except ValueError:
        await update.message.reply_text("Neispravno vreme. Koristite HH:MM.")
        return True

    if start >= end:
        await update.message.reply_text("Početno vreme mora biti pre završnog.")
        return True

    context.user_data["guidance"].data.setdefault("hours", []).append((day, start_str, end_str))
    await update.message.reply_text(f"Dodato: {day} {start_str}-{end_str}\nJoš jedan ili *gotovo*.")
    return True
```

- [ ] **Step 6: Add `set_hours` and `add_location` handlers in `_wizard_next_step`**

Add before `return False` at end of `_wizard_next_step`:

```python
    if step == "set_hours":
        sm = context.bot_data.get("_sessionmaker")
        if sm and data.get("hours"):
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    day_map = {"pon":0,"uto":1,"sre":2,"čet":3,"pet":4,"sub":5,"ned":6}
                    for h in data["hours"]:
                        day_name, start_str, end_str = h
                        db_session.add(Schedule(
                            owner_id=owner_obj.id,
                            day_of_week=day_map[day_name],
                            start_time=time.fromisoformat(start_str),
                            end_time=time.fromisoformat(end_str),
                        ))
                    await db_session.commit()
        session.step = "ask_locations"
        await update.message.reply_text("Imate li više lokacija? (da/ne)")
        return True

    if step == "add_location":
        sm = context.bot_data.get("_sessionmaker")
        if sm and data.get("locations"):
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    for loc in data["locations"]:
                        db_session.add(Location(
                            owner_id=owner_obj.id,
                            name=loc,
                            address=loc,
                        ))
                    await db_session.commit()
        session.step = "done"
        await _wizard_done(update, context)
        return True
```

- [ ] **Step 7: Fix `_wizard_add_location` reply and add DB persistence**

Replace first reply text with `"✅ Lokacija dodata."` and add DB persistence:

```python
async def _wizard_add_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text.strip()
    context.user_data["guidance"].data.setdefault("locations", []).append(text)
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        async with sm() as db_session:
            owner = await db_session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if owner_obj:
                db_session.add(Location(
                    owner_id=owner_obj.id,
                    name=text,
                    address=text,
                ))
                await db_session.commit()
    await update.message.reply_text("✅ Lokacija dodata.")
    context.user_data["guidance"].step = "ask_locations"
    await update.message.reply_text("Naziv lokacije (ili *gotovo*):")
    return True
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest tests/unit/test_guidance_owner.py::TestOwnerWizard -v`
Expected: All existing + new tests pass.

- [ ] **Step 9: Run full test suite to verify no regressions**

Run: `pytest tests/ -v --tb=short 2>&1 | tail -5`
Expected: All tests pass.

- [ ] **Step 10: Commit**

```bash
git add src/handlers/guidance_owner.py tests/unit/test_guidance_owner.py
git commit -m "feat: implement wizard hours and location steps"
```

---
### Task 2: Auto-start wizard for new owners

**Files:**
- Modify: `src/bot/child.py` (add `_maybe_start_onboarding`, call from `/start`)
- Modify: `src/handlers/guidance_owner.py` (if needed)
- Test: `tests/unit/test_onboarding.py`, `tests/unit/test_guidance_owner.py`

**Interfaces:**
- Consumes: `start_owner_wizard(update, context)` from `guidance_owner.py`
- Produces: `_maybe_start_onboarding(update, context)` — called from `/start` handler

- [ ] **Step 1: Write failing tests**

```python
# Add to tests/unit/test_onboarding.py or new test file

from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from telegram import Update

@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    return update

@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_owner_db_id": 1}
    ctx.user_data = {}
    return ctx

class TestMaybeStartOnboarding:
    @patch("src.bot.child.start_owner_wizard")
    async def test_starts_wizard_when_no_services(self, mock_wizard, mock_update, mock_context):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None  # No services
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.bot.child import _maybe_start_onboarding
        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_awaited_once_with(mock_update, mock_context)

    @patch("src.bot.child.start_owner_wizard")
    async def test_skips_wizard_when_services_exist(self, mock_wizard, mock_update, mock_context):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = MagicMock()  # Has services
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.bot.child import _maybe_start_onboarding
        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_not_awaited()

    @patch("src.bot.child.start_owner_wizard")
    async def test_skips_when_no_sessionmaker(self, mock_wizard, mock_update, mock_context):
        mock_context.bot_data["_sessionmaker"] = None

        from src.bot.child import _maybe_start_onboarding
        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_not_awaited()

    @patch("src.bot.child.start_owner_wizard")
    async def test_starts_wizard_works_with_owner_from_cfg(self, mock_wizard, mock_update, mock_context):
        """Also test the flow works correctly when called from /start"""
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.bot.child import _maybe_start_onboarding
        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_awaited_once()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_onboarding.py -v`
Expected: ImportError — `_maybe_start_onboarding` doesn't exist yet.

- [ ] **Step 3: Add `_maybe_start_onboarding` to child.py**

```python
async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Pokreni onboarding wizard ako vlasnik nema usluga."""
    from sqlalchemy import select
    from src.models.child import Service

    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_id).limit(1)
        )
        if result.scalar_one_or_none() is not None:
            return

    from src.handlers.guidance_owner import start_owner_wizard
    await start_owner_wizard(update, context)
```

- [ ] **Step 4: Wire into `/start` handler in child.py**

Find the `/start` handler registration and add `_maybe_start_onboarding` call after owner verification:

```python
# In start handler, after owner check:
await _maybe_start_onboarding(update, context)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/unit/test_onboarding.py -v`
Expected: All tests pass.

- [ ] **Step 6: Run full test suite**

Run: `pytest tests/ -v --tb=short 2>&1 | tail -5`
Expected: All tests pass.

- [ ] **Step 7: Run ruff check**

Run: `ruff check src/bot/child.py src/handlers/guidance_owner.py tests/`
Expected: Clean.

- [ ] **Step 8: Commit**

```bash
git add src/bot/child.py src/handlers/guidance_owner.py tests/unit/test_onboarding.py
git commit -m "feat: auto-start onboarding wizard for new owners"
```
