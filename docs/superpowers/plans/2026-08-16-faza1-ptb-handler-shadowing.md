# Faza 1: PTB Handler Shadowing — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Popraviti shadowing tekst i callback handlera u child botu — `edit_reason_text`, guidance, fallback i import-appointment moraju da dobiju poruke koje trenutno biva preuzeta od strane catch-all handlera.

**Architecture:** PTB izvršava samo 1 handler po grupi (`break` u `Application.process_update`). Catch-all "mod" handleri idu u negativne grupe sa `ApplicationHandlerStop`; guidance i fallback se razdvajaju u zasebne grupe; import callback pattern dobija negativni lookahead.

**Tech Stack:** Python 3.12+, PTB 22.8, pytest, SQLAlchemy

## Global Constraints

- Srpski jezik za sve user-facing poruke.
- Ne menja se logika guidance-a, fallback-a, niti import-a — samo registracija.
- Ne uvodi se centralni registar grupa (zaseban zadatak).
- Faze 2 i 3 su VAN opsega ovog plana (dizajn u `docs/plans/2026-08-16-ptb-handler-shadowing.md`).
- Testovi: `pytest tests/unit -q` mora ostati zelen; `ruff check` bez grešaka.
- Postojeći testovi koji zovu `handle_schedule_time_input` i `handle_guidance_text` direktno **ostaju netaknuti** (wrapper pristup — funkcije zadržavaju `bool` povratnu vrednost).

---

### Task 1: `_schedule_time_guard` + registracija u grupu -3

**Files:**
- Modify: `src/handlers/schedule_override.py` (dodati guard na kraj fajla)
- Modify: `src/bot/child/main.py:104`
- Test: `tests/unit/test_bot_child_main.py` (dodati testove)

**Interfaces:**
- Consumes: `handle_schedule_time_input(update, context) -> bool` (već postoji, schedule_override.py:270)
- Produces: `_schedule_time_guard(update, context) -> None` — async, podiže `ApplicationHandlerStop` kad `handle_schedule_time_input` vrati `True`, inače samo return.

- [ ] **Step 1: Napisati failing test u `tests/unit/test_bot_child_main.py`**

Dodati na kraj fajla:

```python
def test_schedule_time_input_guard_in_negative_group():
    from telegram.ext import MessageHandler

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")

    from src.handlers.schedule_override import _schedule_time_guard

    groups = [
        group
        for group, handlers in app.handlers.items()
        for h in handlers
        if isinstance(h, MessageHandler) and h.callback is _schedule_time_guard
    ]
    assert groups, "_schedule_time_guard not registered"
    assert groups[0] < 0, f"_schedule_time_guard must be in a negative group, got {groups[0]}"


def test_schedule_time_guard_raises_stop_when_handled():
    import asyncio

    from telegram.ext import ApplicationHandlerStop

    from src.handlers.schedule_override import _schedule_time_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        context.user_data = {"_await_schedule_input": "working_day_time"}
        with patch(
            "src.handlers.schedule_override.handle_schedule_time_input",
            new=AsyncMock(return_value=True),
        ):
            try:
                await _schedule_time_guard(update, context)
            except ApplicationHandlerStop:
                return True
        return False

    assert asyncio.run(run()) is True


def test_schedule_time_guard_passes_when_not_handled():
    import asyncio

    from src.handlers.schedule_override import _schedule_time_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        context.user_data = {}
        with patch(
            "src.handlers.schedule_override.handle_schedule_time_input",
            new=AsyncMock(return_value=False),
        ):
            await _schedule_time_guard(update, context)
        return True

    assert asyncio.run(run()) is True
```

Potreban import `AsyncMock` na vrhu test fajla (trenutno postoji samo `MagicMock, patch`):

```python
from unittest.mock import AsyncMock, MagicMock, patch
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py::test_schedule_time_input_guard_in_negative_group -q -p no:cacheprovider --no-cov`
Expected: FAIL — `_schedule_time_guard` ne postoji (`ImportError`) ili nije u negativnoj grupi.

- [ ] **Step 3: Dodati guard u `src/handlers/schedule_override.py` (na kraj fajla)**

```python
async def _schedule_time_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from telegram.ext import ApplicationHandlerStop

    if await handle_schedule_time_input(update, context):
        raise ApplicationHandlerStop
```

- [ ] **Step 4: Registrovati u `src/bot/child/main.py` u grupi -3**

Zameniti liniju 104:

```python
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, _schedule_time_guard),
        group=-3,
    )
```

Dodati import na vrh main.py (pored postojećeg `handle_schedule_time_input`, linija 44):

```python
from src.handlers.schedule_override import _schedule_time_guard, handle_schedule_time_input
```

- [ ] **Step 5: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py tests/unit/test_schedule_override.py -q -p no:cacheprovider --no-cov`
Expected: PASS (postojeći `test_schedule_override.py` testovi ostaju netaknuti — `handle_schedule_time_input` i dalje vraća `bool`).

- [ ] **Step 6: Commit**

```bash
git add src/handlers/schedule_override.py src/bot/child/main.py tests/unit/test_bot_child_main.py
git commit -m "fix: schedule_time_input u grupi -3 sa ApplicationHandlerStop guard-om"
```

---

### Task 2: `handle_guidance_text` vraća bool + `_guidance_guard`

**Files:**
- Modify: `src/handlers/guidance.py:332-359`
- Modify: `src/bot/child/main.py:105`
- Test: `tests/unit/test_bot_child_main.py`

**Interfaces:**
- Consumes: `_handle_promo_value_message(update, context) -> bool`, `handle_bot_answer(update, context) -> bool`, `handle_wizard_input(update, context) -> bool`, `is_guidance_active(context) -> bool`, `_ai_guidance(update, context) -> bool` (svi već postoje)
- Produces: `handle_guidance_text(update, context) -> bool` (True = dao odgovor, False = nije preuzeo), `_guidance_guard(update, context) -> None` (podiže `ApplicationHandlerStop` kad handle vrati True)

- [ ] **Step 1: Napisati failing test u `tests/unit/test_bot_child_main.py`**

```python
def test_guidance_guard_in_group_zero_and_fallback_in_group_one():
    from telegram.ext import MessageHandler

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")

    from src.handlers.guidance import _guidance_guard
    from src.handlers.fallback import handle_fallback

    def _group_of(cb):
        for group, handlers in app.handlers.items():
            for h in handlers:
                if isinstance(h, MessageHandler) and h.callback is cb:
                    return group
        return None

    assert _group_of(_guidance_guard) == 0, "guidance guard mora biti u grupi 0"
    assert _group_of(handle_fallback) == 1, "fallback mora biti u grupi 1"


def test_guidance_guard_raises_stop_when_handled():
    import asyncio

    from telegram.ext import ApplicationHandlerStop

    from src.handlers.guidance import _guidance_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with patch(
            "src.handlers.guidance.handle_guidance_text",
            new=AsyncMock(return_value=True),
        ):
            try:
                await _guidance_guard(update, context)
            except ApplicationHandlerStop:
                return True
        return False

    assert asyncio.run(run()) is True


def test_guidance_guard_passes_when_not_handled():
    import asyncio

    from src.handlers.guidance import _guidance_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with patch(
            "src.handlers.guidance.handle_guidance_text",
            new=AsyncMock(return_value=False),
        ):
            await _guidance_guard(update, context)
        return True

    assert asyncio.run(run()) is True
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py::test_guidance_guard_in_group_zero_and_fallback_in_group_one -q -p no:cacheprovider --no-cov`
Expected: FAIL — `_guidance_guard` ne postoji / fallback nije u grupi 1.

- [ ] **Step 3: Refaktorisati `handle_guidance_text` u `src/handlers/guidance.py`**

Zameniti funkciju (linije 332-353) ovim (promenjen samo povratni tip i `return True/False`; poruke i pozivi identični):

```python
async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    from src.handlers.promotion import _handle_promo_value_message

    if await _handle_promo_value_message(update, context):
        return True
    from src.bot.child.startup import handle_bot_answer

    if await handle_bot_answer(update, context):
        return True
    from src.handlers.guidance_owner import handle_wizard_input

    if await handle_wizard_input(update, context):
        return True
    if not is_guidance_active(context):
        return False

    if await _ai_guidance(update, context):
        return True

    await update.message.reply_text(
        "Nisam razumeo. Koristi /help za listu komandi ili /setup za podešavanje."
    )
    return True
```

Zameniti registraciju (linija 359) guard-om:

```python
async def _guidance_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from telegram.ext import ApplicationHandlerStop

    try:
        handled = await handle_guidance_text(update, context)
    except Exception:
        logger.exception("guidance_text_handler failed")
        return
    if handled:
        raise ApplicationHandlerStop


guidance_text_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, _guidance_guard)
```

- [ ] **Step 4: Registrovati fallback u `src/bot/child/main.py` u grupi 1**

Zameniti liniju 106:

```python
    app.add_handler(fallback_handler, group=1)
```

- [ ] **Step 5: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py tests/unit/test_guidance.py tests/unit/test_fallback_handler.py -q -p no:cacheprovider --no-cov`
Expected: PASS. `test_guidance.py` testovi ne proveravaju povratnu vrednost — samo `reply_text`, pa refaktor na `bool` ih ne lomi.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance.py src/bot/child/main.py tests/unit/test_bot_child_main.py
git commit -m "fix: guidance vraća bool + guard, fallback u grupi 1"
```

---

### Task 3: Import callback negativni lookahead

**Files:**
- Modify: `src/handlers/bulk_import/__init__.py:271`
- Test: `tests/unit/test_bot_child_main.py`

**Interfaces:**
- Consumes: `import_callback_handler` (CallbackQueryHandler, pattern trenutno `^import_`)
- Produces: isti handler sa pattern `^import_(?!appointment_)`

- [ ] **Step 1: Napisati failing test u `tests/unit/test_bot_child_main.py`**

```python
def test_import_pattern_does_not_match_appointment():
    import re

    assert re.match(r"^import_(?!appointment_)", "import_appointment_confirm") is None
    assert re.match(r"^import_(?!appointment_)", "import_confirm") is not None
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py::test_import_pattern_does_not_match_appointment -q -p no:cacheprovider --no-cov`
Expected: FAIL — `re.match("^import_", "import_appointment_confirm")` nije `None` (jer trenutni pattern nema lookahead).

- [ ] **Step 3: Promeniti pattern u `src/handlers/bulk_import/__init__.py`**

Zameniti liniju 271:

```python
import_callback_handler = CallbackQueryHandler(
    handle_import_callback, pattern=r"^import_(?!appointment_)"
)
```

- [ ] **Step 4: Run test da verifikuješ da prolazi + ceo import test suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bot_child_main.py::test_import_pattern_does_not_match_appointment tests/unit/test_bulk_import.py tests/unit/test_import_appointments_handler.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/handlers/bulk_import/__init__.py tests/unit/test_bot_child_main.py
git commit -m "fix: import_ pattern ne hvata import_appointment_ callback"
```

---

### Task 4: Celokupni test suite + lint + commit

**Files:**
- Nema izmena fajlova.

- [ ] **Step 1: Pokrenuti ceo unit suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: ALL PASS (trenutno 2083 passed / 6 skipped; očekivati >= 2083).

- [ ] **Step 2: Lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check src/handlers/schedule_override.py src/handlers/guidance.py src/handlers/bulk_import/__init__.py src/bot/child/main.py tests/unit/test_bot_child_main.py`
Expected: `All checks passed!` (ako ima import-sort grešaka: `.venv/bin/ruff check --fix <fajlovi>`).

- [ ] **Step 3: Verifikovati u pravoj bazi (manuelni smoke test)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && . ./.env && set +a && .venv/bin/python - <<'EOF'
import asyncio
from unittest.mock import AsyncMock, MagicMock
from src.config import load_config
from src.database import get_sessionmaker

async def main():
    cfg = load_config("frizer-e276ed25")
    sm = get_sessionmaker(cfg.database)
    from src.handlers.edit.review import edit_reason_text_handler
    update = MagicMock()
    update.message = AsyncMock()
    update.message.text = "test razlog"
    context = MagicMock()
    context.bot_data = {"_bot_id": "frizer-e276ed25", "_sessionmaker": sm, "_owner_db_id": 1}
    context.user_data = {
        "edit_awaiting_reason": True, "edit_appointment_id": 71,
        "edit_changes": {"date": True},
        "edit_new_date": None, "edit_new_start_time": None, "edit_new_end_time": None,
        "edit_initiator": "owner",
    }
    from telegram.ext import ApplicationHandlerStop
    try:
        await edit_reason_text_handler(update, context)
        print("ERROR: nije podignut ApplicationHandlerStop")
    except ApplicationHandlerStop:
        print("edit_reason_text: OK")
    buttons = [b.text for row in update.message.reply_text.call_args[1]["reply_markup"].inline_keyboard for b in row]
    print("Dugmad:", buttons)
    assert "Pošalji predlog" in str(buttons)

asyncio.run(main())
EOF`
Expected: `edit_reason_text: OK` i `Dugmad: ['✅ Pošalji predlog', ...]`.

- [ ] **Step 4: Restart child bot servis i potvrditi**

Run: `systemctl --user restart child-bot@frizer-e276ed25 && sleep 3 && systemctl --user is-active child-bot@frizer-e276ed25`
Expected: `active`.

- [ ] **Step 5: Final commit (ako ima preostalih izmena)**

```bash
git status --short
# ako ima netrackiranih/necommitovanih izmena u obuhvacenim fajlovima:
git add -u
git commit -m "fix: PTB handler shadowing - Faza 1 (tekst + callback)"
```
