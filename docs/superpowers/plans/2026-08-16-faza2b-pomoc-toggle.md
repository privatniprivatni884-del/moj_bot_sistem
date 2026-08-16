# Faza 2b: Pomoć toggle (`/pomoc_nivo`) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Korisnik može da uključi/isključi pomoć (`/pomoc_nivo`). Kada je pomoć ON (podrazumevano) — poruke sadrže uputstvo/primer/sugestiju; kada je OFF — samo odgovor bez uputstva/sugestije, meni ostaje.

**Architecture:** Nivo se čuva u `user_data["help_enabled"]: bool` (DBPersistence ga trajno čuva u bazi per-korisnik — isti mehanizam kao `lang`). Child `src/services/help.py` pruža `is_help_enabled` i `help_suffix`; child šalje `help_enabled` u POST /api/fallback payload; father dodaje sugestiju kroz `_maybe_append_suggestion` kad je ON.

**Tech Stack:** Python 3.12+, PTB 22.8, aiohttp (father), pytest

## Global Constraints

- Srpski jezik za sve user-facing poruke.
- `/pomoc` je zauzeto kao alias za `/help` (spec_data_child.py:58) — toggle komanda je **`/pomoc_nivo`**, NIKAD `/pomoc`.
- Nivo se čuva isključivo u `user_data["help_enabled"]` (default True); NEMA nove tabele.
- Father čita `help_enabled` sa default `True` (`data.get("help_enabled", True)`) — starije child verzije ne lome se.
- Ne menja se `/help` sadržaj; ne uvodi se 3-nivo.
- Faze 1, 2 i 3 su VAN opsega.
- Postojeći testovi moraju ostati zeleni (trenutno 2106 passed / 6 skipped na main).
- ruff bez grešaka.

---

### Task 1: `src/services/help.py` — is_help_enabled + help_suffix

**Files:**
- Create: `src/services/help.py`
- Test: `tests/unit/test_help.py`

**Interfaces:**
- Consumes: `context.user_data` (dict, može biti None)
- Produces:
  - `is_help_enabled(context: ContextTypes.DEFAULT_TYPE) -> bool` — default True, čita `user_data["help_enabled"]`
  - `help_suffix(context: ContextTypes.DEFAULT_TYPE, base: str, help_text: str) -> str` — vraća `base`; ako ON, vraća `f"{base}\n{help_text}"`

- [ ] **Step 1: Napisati failing test `tests/unit/test_help.py`**

```python
from __future__ import annotations

from unittest.mock import MagicMock

from src.services.help import help_suffix, is_help_enabled


def _ctx(help_enabled=None):
    ctx = MagicMock()
    ud = {}
    if help_enabled is not None:
        ud["help_enabled"] = help_enabled
    ctx.user_data = ud
    return ctx


def test_is_help_enabled_default_true():
    ctx = MagicMock()
    ctx.user_data = {}
    assert is_help_enabled(ctx) is True


def test_is_help_enabled_false_when_set():
    assert is_help_enabled(_ctx(help_enabled=False)) is False


def test_is_help_enabled_true_when_set():
    assert is_help_enabled(_ctx(help_enabled=True)) is True


def test_is_help_enabled_none_user_data():
    ctx = MagicMock()
    ctx.user_data = None
    assert is_help_enabled(ctx) is True


def test_help_suffix_adds_when_on():
    assert help_suffix(_ctx(help_enabled=True), "Greska", "Koristi HH:MM") == (
        "Greska\nKoristi HH:MM"
    )


def test_help_suffix_omits_when_off():
    assert help_suffix(_ctx(help_enabled=False), "Greska", "Koristi HH:MM") == "Greska"
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_help.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — `ModuleNotFoundError: src.services.help`.

- [ ] **Step 3: Kreirati `src/services/help.py`**

```python
from __future__ import annotations

from telegram.ext import ContextTypes


def is_help_enabled(context: ContextTypes.DEFAULT_TYPE) -> bool:
    ud = context.user_data or {}
    return ud.get("help_enabled", True)


def help_suffix(context: ContextTypes.DEFAULT_TYPE, base: str, help_text: str) -> str:
    """Vraća base; ako je pomoć ON, dodaje help_text."""
    if is_help_enabled(context):
        return f"{base}\n{help_text}"
    return base
```

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_help.py -q -p no:cacheprovider --no-cov`
Expected: PASS (7 testova).

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/services/help.py tests/unit/test_help.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: src/services/help.py - is_help_enabled + help_suffix`
Stage: `src/services/help.py tests/unit/test_help.py`

---

### Task 2: `/pomoc_nivo` komanda

**Files:**
- Create: `src/commands/help_toggle.py`
- Modify: `src/commands/spec_data_child.py` (dodati CommandSpec)
- Test: `tests/unit/test_help_toggle.py` + `tests/unit/test_bot_child_main.py` (registracija)

**Interfaces:**
- Consumes: `is_help_enabled(context) -> bool` (Task 1)
- Produces: `cmd_help_toggle(update, context) -> None` — async, toggle u `context.user_data["help_enabled"]`

- [ ] **Step 1: Napisati failing test `tests/unit/test_help_toggle.py`**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.commands.help_toggle import cmd_help_toggle
from src.services.help import is_help_enabled


@pytest.mark.asyncio
async def test_toggle_turns_off():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    ctx = MagicMock()
    ctx.user_data = {}
    await cmd_help_toggle(update, ctx)
    assert is_help_enabled(ctx) is False
    update.message.reply_text.assert_awaited_once()
    assert "isključena" in update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_toggle_turns_on():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    ctx = MagicMock()
    ctx.user_data = {"help_enabled": False}
    await cmd_help_toggle(update, ctx)
    assert is_help_enabled(ctx) is True
    update.message.reply_text.assert_awaited_once()
    assert "uključena" in update.message.reply_text.call_args[0][0]
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_help_toggle.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — `ModuleNotFoundError: src.commands.help_toggle`.

> Ako pytest-asyncio nije dostupan, koristi `asyncio.run` pattern kao u `tests/unit/test_bot_child_main.py` (sync test + `asyncio.run`). Proveri kako drugi test fajlovi rade async testove i prilagodi.

- [ ] **Step 3: Kreirati `src/commands/help_toggle.py`**

```python
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.services.help import is_help_enabled


async def cmd_help_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    new_value = not is_help_enabled(context)
    context.user_data["help_enabled"] = new_value
    text = "Pomoć: uključena ✅" if new_value else "Pomoć: isključena ❌"
    await update.message.reply_text(text)
```

- [ ] **Step 4: Registrovati u `src/commands/spec_data_child.py`**

Dodati import (pored `from src.commands.languages import cmd_language` na vrhu):

```python
from src.commands.help_toggle import cmd_help_toggle
```

Dodati CommandSpec (npr. posle `help` spec-a, ~linija 63):

```python
    CommandSpec(id="help_toggle", bot="child", handler=cmd_help_toggle,
                names={"sr": "pomoc_nivo", "en": "help_level"}, category="sistem",
                help={"sr": "Uključuje/isključuje pomoć.\nPrimer: /pomoc_nivo",
                      "en": "Turns help on/off.\nExample: /help_level"}),
```

- [ ] **Step 5: Dodati registracioni test u `tests/unit/test_bot_child_main.py`**

```python
def test_child_registers_help_toggle_command():
    from src.commands.help_toggle import cmd_help_toggle

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    callbacks = [
        h.callback
        for handlers in app.handlers.values()
        for h in handlers
        if getattr(h.callback, "__name__", "") == "cmd_help_toggle"
    ]
    assert callbacks, "cmd_help_toggle not registered"
```

- [ ] **Step 6: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_help_toggle.py tests/unit/test_bot_child_main.py tests/unit/test_help_i18n.py -q -p no:cacheprovider --no-cov`
Expected: PASS. Ako postoji test koji validira da se svaka komanda dokumentuje u help (verify_commands), proveri da `/pomoc_nivo` ima help — da.

- [ ] **Step 7: Lint + commit**

Run: `.venv/bin/ruff check src/commands/help_toggle.py src/commands/spec_data_child.py tests/unit/test_help_toggle.py tests/unit/test_bot_child_main.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: /pomoc_nivo komanda za toggle pomoći`
Stage: `src/commands/help_toggle.py src/commands/spec_data_child.py tests/unit/test_help_toggle.py tests/unit/test_bot_child_main.py`

---

### Task 3: schedule poruke o grešci koriste `help_suffix`

**Files:**
- Modify: `src/handlers/schedule_override.py`
- Test: `tests/unit/test_schedule_override.py`

**Interfaces:**
- Consumes: `help_suffix(context, base, help_text) -> str` (Task 1)
- Produces: promenjene poruke o grešci u `_handle_working_day_time` i `cmd_non_working_period`

- [ ] **Step 1: Napisati failing testove u `tests/unit/test_schedule_override.py`**

Pronađi postojeće testove za `_handle_working_day_time` (test_schedule_time_input_invalid_format) i dodaj varijante ON/OFF. Dodaj na kraj fajla:

```python
class TestHelpSuffixSchedule:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_invalid_format_on_shows_help(self):
        from src.services.help import is_help_enabled

        update = _make_update()
        update.message.text = "10:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        from src.handlers.schedule_override import handle_schedule_time_input

        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "HH:MM" in text

    async def test_invalid_format_off_short(self):
        update = _make_update()
        update.message.text = "10:00"
        self.ctx.user_data = {
            "help_enabled": False,
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        from src.handlers.schedule_override import handle_schedule_time_input

        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "HH:MM" not in text
```

Proveri postojeće helper-e (`_make_update`, `_make_session`, `_make_context`, `_FrozenDate`) i njihove signature pre nego što koristiš — prilagodi po potrebi.

- [ ] **Step 2: Run testove da verifikuješ da fail-uju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_schedule_override.py::TestHelpSuffixSchedule -q -p no:cacheprovider --no-cov`
Expected: FAIL — poruka ne sadrži/ne izostavlja HH:MM prema nivou.

- [ ] **Step 3: Implementirati u `src/handlers/schedule_override.py`**

U `_handle_working_day_time`, zameniti poruku o neispravnom formatu (trenutno ~line 289):

```python
    if len(parts) != 2 or not start_t or not end_t:
        from src.services.help import help_suffix

        await update.message.reply_text(
            help_suffix(
                context,
                "Neispravan format vremena.",
                "Koristite: HH:MM HH:MM (npr. 10:00 15:00).",
            )
        )
        return True
```

U `cmd_non_working_period`, poruka o neispravnom formatu (trenutno ~line 147):

```python
    if not start_date or not end_date:
        from src.services.help import help_suffix

        await update.message.reply_text(
            help_suffix(
                context,
                "Neispravan format datuma.",
                "Koristite YYYY-MM-DD ili DD.MM.YYYY.",
            )
        )
        return
```

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_schedule_override.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/handlers/schedule_override.py tests/unit/test_schedule_override.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: schedule poruke o gresci po nivou pomoci`
Stage: `src/handlers/schedule_override.py tests/unit/test_schedule_override.py`

---

### Task 4: edit poruke o grešci koriste `help_suffix`

**Files:**
- Modify: `src/handlers/edit/change.py`
- Test: `tests/unit/test_edit.py`

**Interfaces:**
- Consumes: `help_suffix(context, base, help_text) -> str` (Task 1)
- Produces: promenjena poruka "Nema slobodnih termina" u `edit_pick_handler`

- [ ] **Step 1: Napisati failing test u `tests/unit/test_edit.py`**

Pronađi postojeći `test_date_pick_no_slots` (line ~744) i dodaj ON/OFF varijante:

```python
    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_no_slots_help_off(
        self,
        mock_load, mock_active, mock_get_slots, mock_get_overrides, mock_wh,
        mock_update_cb_owner, mock_context, mock_appointment,
    ):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["help_enabled"] = False
        mock_get_slots.return_value = []
        mock_get_overrides.return_value = []
        mock_wh.return_value = []
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.bot.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        msg = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Nema slobodnih termina" in msg
        assert "drugi datum" not in msg.lower()
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_edit.py::TestEditDatePick::test_date_pick_no_slots_help_off -q -p no:cacheprovider --no-cov`
(Prilagodi naziv klase prema stvarnoj u fajlu.)
Expected: FAIL — poruka sadrži "drugi datum" iako je help_enabled=False.

- [ ] **Step 3: Implementirati u `src/handlers/edit/change.py`**

Pronađi poruku "Nema slobodnih termina za izabrani datum." (line ~211) i zameni:

```python
            await query.edit_message_text("Nema slobodnih termina za izabrani datum.")
```
→
```python
            from src.services.help import help_suffix

            await query.edit_message_text(
                help_suffix(
                    context,
                    "Nema slobodnih termina za izabrani datum.",
                    "Probajte drugi datum.",
                )
            )
```

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_edit.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/handlers/edit/change.py tests/unit/test_edit.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: edit poruka o gresci po nivou pomoci`
Stage: `src/handlers/edit/change.py tests/unit/test_edit.py`

---

### Task 5: Child šalje `help_enabled` u father payload

**Files:**
- Modify: `src/handlers/fallback.py`
- Test: `tests/unit/test_fallback_handler.py`

**Interfaces:**
- Consumes: `is_help_enabled(context) -> bool` (Task 1)
- Produces: `json["help_enabled"]` u POST /api/fallback payload (child strana)

- [ ] **Step 1: Napisati failing test u `tests/unit/test_fallback_handler.py`**

U postojeći test koji proverava payload (npr. `test_calls_father_with_auth_and_sender` ili `test_owner_reaches_father`), dodati aserciju `help_enabled`:

```python
    @patch("src.handlers.fallback.log_unmet_demand")
    async def test_sends_help_enabled_in_payload(self, mock_log, mock_context):
        from unittest.mock import AsyncMock, MagicMock

        from src.handlers.fallback import handle_fallback

        update = MagicMock()
        update.message = MagicMock()
        update.message.text = "koliko kosta sisanje?"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.message.reply_text = AsyncMock()

        mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
        mock_context.user_data = {"help_enabled": False}

        with patch("src.handlers.fallback.load_config") as mock_cfg, patch(
            "src.handlers.fallback.httpx.AsyncClient"
        ) as mock_client:
            mock_cfg.return_value.bot.owner_id = 999
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"type": "answer", "text": "odgovor"}
            mock_client.return_value.__aenter__.return_value.post.return_value = resp
            await handle_fallback(update, mock_context)

        sent_json = mock_client.return_value.__aenter__.return_value.post.call_args.kwargs["json"]
        assert sent_json["help_enabled"] is False
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fallback_handler.py::TestFallbackHandler::test_sends_help_enabled_in_payload -q -p no:cacheprovider --no-cov`
(Prilagodi klasu prema stvarnoj.)
Expected: FAIL — payload nema `help_enabled`.

- [ ] **Step 3: Implementirati u `src/handlers/fallback.py`**

U `handle_fallback`, u JSON payload (trenutno ~line 73):

```python
                json={
                    "bot_id": bot_id,
                    "text": text,
                    "sender_id": user.id,
                    "sender_name": user.full_name or "",
                    "role": role,
                    "help_enabled": is_help_enabled(context),
                },
```

Dodati import na vrhu (pored postojećih):

```python
from src.services.help import is_help_enabled
```

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fallback_handler.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/handlers/fallback.py tests/unit/test_fallback_handler.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: child salje help_enabled u father fallback payload`
Stage: `src/handlers/fallback.py tests/unit/test_fallback_handler.py`

---

### Task 6: Father `_maybe_append_suggestion` po `help_enabled`

**Files:**
- Modify: `src/father/routes/fallback.py`
- Test: `tests/unit/test_father_fallback_routes.py`

**Interfaces:**
- Consumes: `role` (iz Faze 2), `help_enabled` iz body-ja (default True)
- Produces: `_maybe_append_suggestion(text, role, help_enabled) -> str`, primenjeno na KB-hit, LLM odgovor i fallback tekstove

- [ ] **Step 1: Napisati failing testove u `tests/unit/test_father_fallback_routes.py`**

```python
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch(
        "src.father.routes.fallback.chat_completion",
        return_value='{"type": "answer", "text": "Cena sisanja je 500 RSD"}',
    )
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_on_appends_suggestion(self, mock_sm, mock_chat, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch(
                "src.father.routes.fallback._query_knowledge_base",
                return_value=None,
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "koliko kosta sisanje?", "role": "client", "help_enabled": true}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert "Slede" in body["text"] or "slede" in body["text"]

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch(
        "src.father.routes.fallback.chat_completion",
        return_value='{"type": "answer", "text": "Cena sisanja je 500 RSD"}',
    )
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_off_no_suggestion(self, mock_sm, mock_chat, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch(
                "src.father.routes.fallback._query_knowledge_base",
                return_value=None,
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "koliko kosta sisanje?", "role": "client", "help_enabled": false}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert "Slede" not in body["text"] and "slede" not in body["text"]

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_off_no_suggestion_for_llm(self, mock_sm, mock_budget, mock_cb):
        """Direktan test _maybe_append_suggestion."""
        from src.father.routes.fallback import _maybe_append_suggestion

        assert _maybe_append_suggestion("Cena je 500 RSD", "client", False) == "Cena je 500 RSD"
        assert "Slede" not in _maybe_append_suggestion("Cena je 500 RSD", "client", True)
        assert _maybe_append_suggestion("Odgovor\n\nSledeća akcija: /help", "client", True) == (
            "Odgovor\n\nSledeća akcija: /help"
        )
```

- [ ] **Step 2: Run testove da verifikuješ da fail-uju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py::TestFallbackHandler::test_help_on_appends_suggestion tests/unit/test_father_fallback_routes.py::TestFallbackHandler::test_help_off_no_suggestion tests/unit/test_father_fallback_routes.py::TestFallbackHandler::test_help_off_no_suggestion_for_llm -q -p no:cacheprovider --no-cov`
(Prilagodi klasu prema stvarnoj.)
Expected: FAIL — `_maybe_append_suggestion` ne postoji; odgovori nemaju sugestiju po nivou.

- [ ] **Step 3: Implementirati u `src/father/routes/fallback.py`**

Dodati helper (posle `_ask_llm`):

```python
def _maybe_append_suggestion(text: str, role: str, help_enabled: bool) -> str:
    if not help_enabled:
        return text
    if re.search(r"\n?\s*(slede[cć]a akcija:|sugestij)", text, re.IGNORECASE):
        return text
    suggestion = {
        "owner": "\n\nSledeća akcija: /setup ili /help",
        "employee": "\n\nSledeća akcija: proverite svoj raspored preko menija",
        "client": "\n\nSledeća akcija: /help ili zakazivanje preko menija",
    }.get(role, "\n\nSledeća akcija: /help")
    return f"{text}{suggestion}"
```

Proveri da `re` već postoji u importima; ako ne, dodaj `import re`.

U `fallback_handler`:
- Dodati posle `role = data.get("role", "client")` (line ~214):
  ```python
  help_enabled = data.get("help_enabled", True)
  ```
- **KB-hit path** (trenutno ~line 268): zameniti `"text": kb_match.answer,` sa:
  ```python
  "text": _maybe_append_suggestion(kb_match.answer, role, help_enabled),
  ```
- **LLM odgovor** (pre `return web.json_response` na kraju, ~line 285):
  ```python
  answer_text = _maybe_append_suggestion(answer_text, role, help_enabled)
  ```
- **Budget exhausted** tekst (~line 245) i **circuit open** tekst (~line 196) i **client limiter** (~line 207): ostaviti bez sugestije (već su kratke fallback poruke — ne dodaje se sugestija čak ni kad ON; dokumentovano u spec).

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: father sugestija po help_enabled nivou`
Stage: `src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`

---

### Task 7: Celokupni test suite + lint + smoke + restart

**Files:**
- Nema izmena.

- [ ] **Step 1: Pokrenuti ceo unit suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: ALL PASS (očekivati >= 2106 + novi).

- [ ] **Step 2: Lint svih izmenjenih fajlova**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check src/services/help.py src/commands/help_toggle.py src/commands/spec_data_child.py src/handlers/schedule_override.py src/handlers/edit/change.py src/handlers/fallback.py src/father/routes/fallback.py tests/unit/test_help.py tests/unit/test_help_toggle.py tests/unit/test_bot_child_main.py tests/unit/test_schedule_override.py tests/unit/test_edit.py tests/unit/test_fallback_handler.py tests/unit/test_father_fallback_routes.py`
Expected: clean (if import issues: `--fix`).

- [ ] **Step 3: Smoke test toggle + help_suffix (bez mreže)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python - <<'EOF'
from unittest.mock import MagicMock
from src.services.help import is_help_enabled, help_suffix

on = MagicMock(); on.user_data = {}
off = MagicMock(); off.user_data = {"help_enabled": False}

print("default ->", is_help_enabled(on))          # True
print("off ->", is_help_enabled(off))              # False
print("suffix on ->", repr(help_suffix(on, "Greska", "Pomoc")))   # "Greska\nPomoc"
print("suffix off ->", repr(help_suffix(off, "Greska", "Pomoc"))) # "Greska"
EOF`
Expected: `default -> True`, `off -> False`, suffix on sa `\nPomoc`, suffix off bez.

- [ ] **Step 4: Restart child + father servise**

Run: `systemctl --user restart child-bot@frizer-e276ed25 father-bot && sleep 4 && systemctl --user is-active child-bot@frizer-e276ed25 father-bot`
Expected: `active` za oba.

- [ ] **Step 5: Final commit (ako ima preostalih izmena)**

```bash
git status --short
# ako ima netrackiranih/necommitovanih izmena u obuhvacenim fajlovima:
git add -u
git commit -m "feat: Faza 2b - pomoc toggle"
```
