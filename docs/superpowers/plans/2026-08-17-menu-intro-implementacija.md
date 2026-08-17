# Opis komande pri kliku u vlasničkom meniju: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pri kliku na svako dugme vlasničkog menija vlasnik prvo vidi kratak opis komande (šta radi + sledeći korak), pa tek onda wizard/rezultat. Tekst se uzima iz postojećih `spec.help["sr"]`.

**Architecture:** Intro se dodaje na jedinom ulazu za `cmdw:` dugmad — `src/handlers/command_wizard.py`. Novi čisti builder `_command_intro(spec)` parsira `spec.help["sr"]` (1. linija → `📌 <opis>`, `Uzima:` → `Sledeći korak:` samo ako spec ima `params`, `Primer:` → `Primer:`). Wizard (komande sa `params`): intro + labela prvog polja u istoj poruci. Exec (komande bez `params`): intro kao zasebna poruka pre rezultata. Pored toga, `modify_day` dobija `params` (datum/od/do) u `spec_data_child.py` da klik uđe u wizard umesto u "Neispravan format." grešku.

**Tech Stack:** Python 3.12, python-telegram-bot (InlineKeyboard/callback), pytest (unittest.mock), ruff.

## Global Constraints

- TDD: test se piše prvo, pokaže da pada, pa minimalan kod, pa test prolazi.
- Ceo suite zelen pre commit-a: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
- Pokrivenost ≥ 90% (`--cov-fail-under=90` u `pyproject.toml`); nova funkcija ne sme da obori ukupnu.
- `ruff check src/ tests/` čisto.
- Korisnički vidljive poruke: srpski.
- Ne menjaju se: `owner_menus.py`, labele dugmadi, help tekstovi, `_run_command`, `_message_update`, `_wizard_keyboard`, `_confirm_keyboard`, `handle_wizard_text` tokovi (osim poziva `_ask_field`).
- `_command_intro` vraća `""` za prazan help — tada se ne šalje ništa.
- Commit style: conventional (e.g. `feat(meni): opis komande pri kliku u vlasnickom meniju`), pre-commit hook pokrenuti preko `PATH=$PWD/.venv/bin:$PATH`.

---

### Task 1: Builder `_command_intro(spec)`

**Files:**
- Modify: `src/handlers/command_wizard.py` (dodati funkciju iznad `start_command_wizard`)
- Test: `tests/unit/test_command_wizard.py` (dodati 4 čista testa)

**Interfaces:**
- Consumes: `CommandSpec` (`src/commands/registry.py:10`) — polja `help: dict[str, str]`, `params: list[dict]`
- Produces: `_command_intro(spec) -> str` — tekst intro-a ili `""`; kasniji Task-ovi (2, 3) ga pozivaju

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_command_wizard.py` dodati na kraj:

```python
from types import SimpleNamespace


def _intro_spec(help_sr: str, params: list) -> SimpleNamespace:
    return SimpleNamespace(help={"sr": help_sr}, params=params)


def test_command_intro_full():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec(
        "Dodaje novu uslugu u ponudu.\nUzima: <naziv> <trajanje_min> <cena> [opis]\nPrimer: /dodaj_uslugu Šišanje 30 1500",
        [1, 2, 3, 4],
    )
    assert _command_intro(spec) == (
        "📌 Dodaje novu uslugu u ponudu.\n"
        "Sledeći korak: <naziv> <trajanje_min> <cena> [opis]\n"
        "Primer: /dodaj_uslugu Šišanje 30 1500"
    )


def test_command_intro_description_only():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec("Prikazuje listu klijenata.", [])
    assert _command_intro(spec) == "📌 Prikazuje listu klijenata."


def test_command_intro_empty_help_returns_empty():
    from src.handlers.command_wizard import _command_intro

    assert _command_intro(_intro_spec("", [1])) == ""


def test_command_intro_skips_uzima_without_params_keeps_primer():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec(
        "Postavlja period neradnih dana.\nUzima: <od> <do>\nPrimer: /neradni_period 2026-08-15 2026-08-20",
        [],
    )
    assert _command_intro(spec) == (
        "📌 Postavlja period neradnih dana.\n"
        "Primer: /neradni_period 2026-08-15 2026-08-20"
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov -k command_intro`
Expected: FAIL with `ImportError: cannot import name '_command_intro'`

- [ ] **Step 3: Write minimal implementation**

U `src/handlers/command_wizard.py`, odmah iznad `start_command_wizard` (linija 41):

```python
def _command_intro(spec) -> str:
    help_text = (spec.help.get("sr") or "").strip()
    if not help_text:
        return ""
    lines = help_text.splitlines()
    out = [f"📌 {lines[0].strip()}"]
    for line in lines[1:]:
        line = line.strip()
        if line.startswith("Uzima:") and spec.params:
            out.append(f"Sledeći korak: {line[len('Uzima:'):].strip()}")
        elif line.startswith("Primer:"):
            out.append(f"Primer: {line[len('Primer:'):].strip()}")
    return "\n".join(out)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov -k command_intro`
Expected: PASS (4 tests)

- [ ] **Step 5: Ruff + commit**

Run: `PATH=$PWD/.venv/bin:$PATH ruff check src/handlers/command_wizard.py tests/unit/test_command_wizard.py`
Expected: clean.

```bash
git add src/handlers/command_wizard.py tests/unit/test_command_wizard.py
PATH=$PWD/.venv/bin:$PATH git commit -m "feat(meni): builder _command_intro za opis komande"
```

---

### Task 2: Intro u wizard-u (komande sa `params`)

**Files:**
- Modify: `src/handlers/command_wizard.py:41-58` (`start_command_wizard`) i `61-68` (`_ask_field`)
- Modify: `tests/unit/test_command_wizard.py:6-21` (`test_wizard_1arg_asks_directly`, `test_wizard_2args_asks_first_field`) — dodati `help` u mock spec

**Interfaces:**
- Consumes: `_command_intro(spec) -> str` (Task 1)
- Produces: prva wizard poruka = `intro + "\n\n" + "<label>:"`; naredne poruke ostaju `"<label>:"`; backstep ne ponavlja intro

- [ ] **Step 1: Write the failing test**

Dodati u `tests/unit/test_command_wizard.py`:

```python
async def test_wizard_first_field_includes_intro():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock(
        params=[
            {"name": "ime", "label": {"sr": "Ime", "en": "Name"}, "required": True, "type": "text"},
            {"name": "tg", "label": {"sr": "Telegram", "en": "Telegram"}, "required": False, "type": "telegram_id"},
        ],
        help={"sr": "Dodaje zaposlenog.\nUzima: <ime> <tg>\nPrimer: /dodaj_zaposlenog Marko 123"},
    )
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await start_command_wizard(update, context, "add_employee")
    text = update.effective_message.reply_text.call_args[0][0]
    assert "📌 Dodaje zaposlenog." in text
    assert "Sledeći korak: <ime> <tg>" in text
    assert text.endswith("Ime:")
    assert "\n\n" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov -k wizard_first_field_includes_intro`
Expected: FAIL — `text.endswith("Ime:")` nije tačno (poruka je samo "Ime:"), intro nedostaje

- [ ] **Step 3: Write minimal implementation**

U `start_command_wizard`, zameniti blok nakon postavljanja state-a:

```python
    context.user_data[STATE_KEY] = {
        "command_id": command_id,
        "values": {},
        "step": 0,
        "params": spec.params,
    }
    await _ask_field(update, context, spec.params[0], _command_intro(spec))
```

I promeniti `_ask_field`:

```python
async def _ask_field(update, context, param: dict, intro: str = "") -> None:
    label = param["label"].get("sr", param["name"])
    optional = "" if param.get("required", True) else " (opciono)"
    text = f"{label}{optional}:"
    if intro:
        text = f"{intro}\n\n{text}"
    await update.effective_message.reply_text(
        text,
        reply_markup=_wizard_keyboard(),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov`
Expected: PASS — uključujući i postojeće `test_wizard_1arg_asks_directly` / `test_wizard_2args_asks_first_field` (mock spec sad ima `help`, pa `_command_intro` vraća opis + labela i dalje sadrži "ID"/"Ime")

> **Napomena:** postojeći testovi koriste `MagicMock(params=[...])` bez `help`; `_command_intro` na takvom spec-u bi izbacio MagicMock u intro. Dodati `help={"sr": "Opis."}` u te mock spec-ove (linije 12-13 i 29-33 test fajla) u ovom koraku.

- [ ] **Step 5: Ruff + commit**

Run: `PATH=$PWD/.venv/bin:$PATH ruff check src/handlers/command_wizard.py tests/unit/test_command_wizard.py`
Expected: clean.

```bash
git add src/handlers/command_wizard.py tests/unit/test_command_wizard.py
PATH=$PWD/.venv/bin:$PATH git commit -m "feat(meni): intro u prvoj poruci wizard-a"
```

---

### Task 3: Intro za exec komande (bez `params`)

**Files:**
- Modify: `src/handlers/command_wizard.py:116-124` (`_exec_command`) i `41-47` (`start_command_wizard` no-params grana)
- Modify: `tests/unit/test_command_wizard.py:147-170` (`test_wizard_callback_exec_runs_handler_directly`) — dodati `help` u mock spec

**Interfaces:**
- Consumes: `_command_intro(spec) -> str` (Task 1)
- Produces: za komande bez `params`, pre rezultata se šalje intro (opis + primer, bez "Sledeći korak") kao zasebna poruka

- [ ] **Step 1: Write the failing test**

Dodati u `tests/unit/test_command_wizard.py`:

```python
async def test_wizard_exec_sends_intro_before_handler():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.message = MagicMock()
    query.message.reply_text = AsyncMock()
    query.from_user = MagicMock()
    update = MagicMock()
    update.update_id = 1
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:list_services"
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock(
        params=[],
        handler=AsyncMock(),
        help={"sr": "Prikazuje listu aktivnih usluga."},
    )
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    query.message.reply_text.assert_awaited_once_with("📌 Prikazuje listu aktivnih usluga.")
    spec.handler.assert_awaited_once()
    assert context.args == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov -k wizard_exec_sends_intro`
Expected: FAIL — `reply_text` nije pozvan (nema intro)

- [ ] **Step 3: Write minimal implementation**

U `_exec_command`:

```python
async def _exec_command(update, context, command_id: str) -> None:
    spec = _spec_for(command_id)
    if not spec:
        return
    intro = _command_intro(spec)
    if intro:
        await update.callback_query.message.reply_text(intro)
    context.args = []
    await spec.handler(_message_update(update), context)
```

U `start_command_wizard`, no-params grana (postojeći `if not spec or not spec.params:` blok):

```python
    if not spec or not spec.params:
        handler = spec.handler if spec else None
        if handler:
            intro = _command_intro(spec) if spec else ""
            if intro:
                await update.effective_message.reply_text(intro)
            context.args = []
            await handler(update, context)
        return
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py -q -p no:cacheprovider --no-cov`
Expected: PASS — uključujući `test_wizard_callback_exec_runs_handler_directly` (mock spec dobija `help={"sr": "Opis."}`, pa se intro šalje pre handler-a; handler i dalje jednom pozvan, `context.args == []`)

> **Napomena:** `query.message` u tom testu mora biti `MagicMock()` čiji je `reply_text` `AsyncMock()` — odnosno dodati `query.message.reply_text = AsyncMock()`.

- [ ] **Step 5: Ruff + commit**

Run: `PATH=$PWD/.venv/bin:$PATH ruff check src/handlers/command_wizard.py tests/unit/test_command_wizard.py`
Expected: clean.

```bash
git add src/handlers/command_wizard.py tests/unit/test_command_wizard.py
PATH=$PWD/.venv/bin:$PATH git commit -m "feat(meni): intro pre rezultata za komande bez parametara"
```

---

### Task 4: `modify_day` dobija `params` (datum, od, do)

**Files:**
- Modify: `src/commands/spec_data_child.py:257-261` (CommandSpec `modify_day`)
- Test: `tests/unit/test_command_wizard.py` (dodati 1 test) + `tests/unit/test_menu.py:533` (dodati 1 assert u `test_owner_categories_mapping`? — ne; dodati u `TestOwnerSubmenuHelpers` nov test)

**Interfaces:**
- Consumes: nema (samostalna izmena spec-a)
- Produces: `modify_day` spec sa `params=[datum, od, do]` — klik u meniju generiše `cmdw:modify_day` umesto `cmdw:exec:modify_day`, pa komanda ide kroz wizard (Task 2) i handler `cmd_modify_day` dobija `context.args = [datum, od, do]` bez izmene handler-a

- [ ] **Step 1: Write the failing test**

Dodati u `tests/unit/test_command_wizard.py`:

```python
async def test_modify_day_spec_has_params():
    from src.commands.spec_data_child import CHILD_COMMANDS

    spec = next(s for s in CHILD_COMMANDS if s.id == "modify_day")
    assert [p["name"] for p in spec.params] == ["datum", "od", "do"]
```

I u `tests/unit/test_menu.py`, u klasu `TestOwnerSubmenuHelpers` dodati:

```python
    def test_raspored_modify_day_uses_wizard(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        kb = _owner_command_keyboard("raspored")
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "cmdw:modify_day" in data
        assert "cmdw:exec:modify_day" not in data
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py tests/unit/test_menu.py -q -p no:cacheprovider --no-cov -k "modify_day"`
Expected: FAIL — `spec.params` je prazan, pa u meniju postoji `cmdw:exec:modify_day`

- [ ] **Step 3: Write minimal implementation**

U `spec_data_child.py`, CommandSpec `modify_day` (linije 257-261), dodati `params` između `category` i `help`:

```python
    CommandSpec(id="modify_day", bot="child", handler=cmd_modify_day,
                names={"sr": "izmeni_dan", "en": "modify_day"}, owner_only=True,
                category="raspored",
                params=[
                    {"name": "datum", "label": {"sr": "Datum (YYYY-MM-DD)", "en": "Date (YYYY-MM-DD)"}, "required": True, "type": "date"},
                    {"name": "od", "label": {"sr": "Vreme od (HH:MM)", "en": "Start time (HH:MM)"}, "required": True, "type": "time"},
                    {"name": "do", "label": {"sr": "Vreme do (HH:MM)", "en": "End time (HH:MM)"}, "required": True, "type": "time"},
                ],
                help={"sr": "Menja radno vreme za dan.\nUzima: <datum> <od> <do>\nPrimer: /izmeni_dan 2026-08-15 08:00 13:00",
                      "en": "Changes working hours for a day.\nTakes: <date> <from> <to>\nExample: /modify_day 2026-08-15 08:00 13:00"}),
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_command_wizard.py tests/unit/test_menu.py tests/unit/test_schedule_overrides.py -q -p no:cacheprovider --no-cov`
Expected: PASS — handler testovi u `test_schedule_overrides.py` pozivaju `cmd_modify_day` direktno sa `context.args`, pa ih `params` u spec-u ne dira

- [ ] **Step 5: Ceo suite + ruff + commit**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: ALL PASS.

Run: `PATH=$PWD/.venv/bin:$PATH ruff check src/ tests/`
Expected: clean.

```bash
git add src/commands/spec_data_child.py tests/unit/test_command_wizard.py tests/unit/test_menu.py
PATH=$PWD/.venv/bin:$PATH git commit -m "feat(raspored): izmeni_dan ide kroz wizard (params datum/od/do)"
```
