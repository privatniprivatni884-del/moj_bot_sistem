# Redizajn dugmića + komande→dugmići + vlasnik-radnik Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ujednačen, konzistentan izgled svih dugmića u chatu (emoji + kratke etikete + raspored + izlaz na svakom podmeniju), pretvaranje vlasničkih komandi u interaktivna dugmad (hibrid forma/wizard), i opcioni radnički pogled za vlasnika.

**Architecture:** (1) Konzistentnost dugmića se primenjuje na postojeće keyboard fabrike kroz zajednički emoji vokabular. (2) Komande→dugmići koristi novi generički `command_wizard` koji na osnovu `CommandSpec.params` prikuplja argumente kroz formu (1 arg) ili wizard (2+), pa poziva postojeći handler sa `context.args`. (3) Vlasnik-radnik je toggle u Sistemsko sekciji koji ubacuje radničke stavke u glavni meni.

**Tech Stack:** Python 3.12, python-telegram-bot (InlineKeyboard/ReplyKeyboard), SQLAlchemy (async), pytest, ruff.

**Povezani dokumenti:** [2026-08-10-button-redesign-design.md](../specs/2026-08-10-button-redesign-design.md) (spec), [2026-08-09-owner-child-bot-dizajn.md](2026-08-09-owner-child-bot-dizajn.md) (vlasnički dizajn).

## Global Constraints

- Telegram dugmići u chatu ne mogu menjati boje/border-e/font — redizajn je kroz emoji + etikete + raspored + izlaz (spec §Ograničenje).
- ReplyKeyboard glavni meni je trajan po dizajnu; "izlaz" pravilo važi za InlineKeyboard podmenije (spec §ReplyKeyboard vs InlineKeyboard).
- Emoji prefiks na SVIH dugmićima; etikete kratke, sr i en (spec §Emoji konvencija).
- Hijerarhija akcija: primarna (✅) prva, sekundarne (◀️ Nazad, ❌ Odustani/Zatvori) na kraju; destruktivne koriste ❌ (spec §Akciona dugmad).
- Back-chain: ◀️ Nazad = korak nazad (čuva uneseno), ❌ Odustani = izlaz + čist stanje (spec §Back-chain).
- Hibrid komandi: 0 arg = direktno, 1 arg = forma u jednoj poruci, 2+ = wizard korak-po-korak sa ✅ Potvrdi (spec §Komande→dugmići).
- Vlasnik-radnik: toggle u Sistemsko sekciji, default OFF, persistira se u bazi/config (spec §Vlasnik kao jedini radnik).
- Kućna pravila: bez komentara u kodu; `src/*.py` ≤ 400 linija (split u module gde treba); coverage ≥ 90% (`--cov-fail-under=90`); ceo suite `python -m pytest -q` zelen; `ruff check src/ tests/` čist; korisnički vidljive poruke srpski; commit-i nepotpisani.

---

### Task 1: Emoji vokabular — zajedničke konstante za dugmiće

**Files:**
- Create: `src/bot/child/ui_labels.py`
- Test: `tests/unit/test_ui_labels.py`

**Interfaces:**
- Consumes: ništa (prvi task)
- Produces: `BUTTON_LABELS: dict[str, dict[str, str]]` — mapiranje logičkog ključa → {sr, en} sa emoji prefiksom. Ključevi: `appointments, services, reports, settings, my_schedule, my_appointments, my_services, book, cancel, employees, schedule, import_export, system, confirm, apply, back, close, cancel_action, add_employee, remove_employee, list_employees, add_service, remove_service, list_services, block, unblock, list_blocked, add_location, list_locations, remove_location, statistics, daily_report, import, undo_import, undo_import_appointments, notifications, profile`.

- [ ] **Step 1: Write the failing test**

```python
from src.bot.child.ui_labels import BUTTON_LABELS


def test_all_labels_have_sr_and_en_with_emoji():
    for key, labels in BUTTON_LABELS.items():
        assert "sr" in labels, key
        assert "en" in labels, key
        assert labels["sr"].strip() != "", key
        assert labels["en"].strip() != "", key
        # prvi karakter mora biti emoji (non-ascii) ili razmak posle emoji
        assert any(ord(c) > 0x1F000 for c in labels["sr"]), key


def test_action_labels_use_correct_emoji():
    assert BUTTON_LABELS["confirm"]["sr"].startswith("✅")
    assert BUTTON_LABELS["back"]["sr"].startswith("◀️")
    assert BUTTON_LABELS["close"]["sr"].startswith("❌")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_ui_labels.py -v`
Expected: FAIL — module not found (`ui_labels` ne postoji).

- [ ] **Step 3: Create `src/bot/child/ui_labels.py`**

```python
from __future__ import annotations

BUTTON_LABELS: dict[str, dict[str, str]] = {
    "appointments": {"sr": "📅 Termini", "en": "📅 Appointments"},
    "services": {"sr": "🛠 Usluge", "en": "🛠 Services"},
    "reports": {"sr": "📊 Izveštaji", "en": "📊 Reports"},
    "settings": {"sr": "⚙️ Podešavanja", "en": "⚙️ Settings"},
    "my_schedule": {"sr": "🗓 Moj raspored", "en": "🗓 My schedule"},
    "my_appointments": {"sr": "📅 Moji termini", "en": "📅 My appointments"},
    "my_services": {"sr": "🛠 Moje usluge", "en": "🛠 My services"},
    "book": {"sr": "📅 Zakaži termin", "en": "📅 Book"},
    "cancel": {"sr": "❌ Otkaži termin", "en": "❌ Cancel"},
    "employees": {"sr": "👤 Zaposleni", "en": "👤 Employees"},
    "schedule": {"sr": "🗓 Raspored", "en": "🗓 Schedule"},
    "import_export": {"sr": "📥 Uvoz/Izvoz", "en": "📥 Import/Export"},
    "system": {"sr": "⚙️ Sistemsko", "en": "⚙️ System"},
    "confirm": {"sr": "✅ Potvrdi", "en": "✅ Confirm"},
    "apply": {"sr": "✅ Primeni", "en": "✅ Apply"},
    "back": {"sr": "◀️ Nazad", "en": "◀️ Back"},
    "close": {"sr": "❌ Zatvori", "en": "❌ Close"},
    "cancel_action": {"sr": "❌ Odustani", "en": "❌ Cancel"},
    "add_employee": {"sr": "👤 Dodaj zaposlenog", "en": "👤 Add employee"},
    "remove_employee": {"sr": "🗑 Ukloni zaposlenog", "en": "🗑 Remove employee"},
    "list_employees": {"sr": "📋 Lista zaposlenih", "en": "📋 List employees"},
    "add_service": {"sr": "➕ Dodaj uslugu", "en": "➕ Add service"},
    "remove_service": {"sr": "🗑 Ukloni uslugu", "en": "🗑 Remove service"},
    "list_services": {"sr": "📋 Lista usluga", "en": "📋 List services"},
    "block": {"sr": "🚫 Blokiraj", "en": "🚫 Block"},
    "unblock": {"sr": "✅ Odblokiraj", "en": "✅ Unblock"},
    "list_blocked": {"sr": "📋 Lista blokiranih", "en": "📋 Blocked list"},
    "add_location": {"sr": "➕ Dodaj lokaciju", "en": "➕ Add location"},
    "list_locations": {"sr": "📋 Lista lokacija", "en": "📋 List locations"},
    "remove_location": {"sr": "🗑 Ukloni lokaciju", "en": "🗑 Remove location"},
    "statistics": {"sr": "📊 Statistika", "en": "📊 Statistics"},
    "daily_report": {"sr": "📈 Dnevni izveštaj", "en": "📈 Daily report"},
    "import": {"sr": "📥 Uvoz", "en": "📥 Import"},
    "undo_import": {"sr": "↩️ Poništi uvoz", "en": "↩️ Undo import"},
    "undo_import_appointments": {"sr": "↩️ Poništi uvoz termina", "en": "↩️ Undo appointment import"},
    "notifications": {"sr": "🔔 Obaveštenja", "en": "🔔 Notifications"},
    "profile": {"sr": "👤 Profil", "en": "👤 Profile"},
    "owner_is_worker": {"sr": "🧑‍🔧 Ja sam i radnik", "en": "🧑‍🔧 I am also a worker"},
}
```

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_ui_labels.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/ui_labels.py tests/unit/test_ui_labels.py
git commit -m "feat: emoji vokabular za dugmice (BUTTON_LABELS sr/en)"
```

---

### Task 2: Konzistentne etikete u vlasničkim menijima + izlaz na podmenijima

**Files:**
- Modify: `src/bot/child/owner_menus.py`
- Modify: `src/bot/child/handlers.py` (handle_owner_submenu_callback — već ima sub:close)
- Test: `tests/unit/test_menu.py`

**Interfaces:**
- Consumes: `BUTTON_LABELS` iz Task 1; `_OWNER_SECTION_BUTTONS` struktura (postojeća).
- Produces: `_termini_keyboard()`, `_owner_podesavanja_keyboard()`, `_owner_back_button(section)` koriste `BUTTON_LABELS`; svi InlineKeyboard podmeniji imaju `sub:close` (Podešavanja/Termini) i `◀️ Nazad` (sekcije).

- [ ] **Step 1: Write the failing tests**

```python
from src.bot.child.owner_menus import (
    _owner_back_button,
    _owner_podesavanja_keyboard,
    _termini_keyboard,
)


def _data(kb):
    return [btn.callback_data for row in kb.inline_keyboard for btn in row]


def test_podesavanja_uses_consistent_labels():
    kb = _owner_podesavanja_keyboard()
    labels = [btn.text for row in kb.inline_keyboard for btn in row]
    assert any("Zaposleni" in t for t in labels)
    assert any("Raspored" in t for t in labels)
    assert any("Uvoz/Izvoz" in t for t in labels)
    assert any("Sistemsko" in t for t in labels)
    assert "❌ Zatvori" in labels


def test_podesavanja_is_2x2_plus_close():
    kb = _owner_podesavanja_keyboard()
    rows = kb.inline_keyboard
    assert len(rows) == 3
    assert len(rows[0]) == 2 and len(rows[1]) == 2
    assert len(rows[2]) == 1
    assert rows[2][0].callback_data == "sub:close"


def test_termini_has_close():
    kb = _termini_keyboard()
    assert "sub:close" in _data(kb)


def test_back_button_label_consistent():
    kb = _owner_back_button("zaposleni")
    assert kb.inline_keyboard[0][0].text.startswith("◀️")
    assert kb.inline_keyboard[0][0].callback_data == "sub:back:zaposleni"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "podesavanja or termini or back_button" -v`
Expected: FAIL — neki assert ne prolazi (trenutne etikete/raspored).

- [ ] **Step 3: Update `src/bot/child/owner_menus.py`**

```python
from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.bot.child.ui_labels import BUTTON_LABELS

_OWNER_SECTION_BUTTONS = [
    [("employees", "sub:zaposleni"), ("schedule", "sub:raspored")],
    [("import_export", "sub:uvoz"), ("system", "sub:sistemsko")],
]


def _label(key: str, lang: str = "sr") -> str:
    return BUTTON_LABELS[key][lang]


def _owner_back_button(section: str) -> InlineKeyboardMarkup:
    data = f"sub:back:{section}"
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(_label("back"), callback_data=data)]]
    )


def _termini_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:termini")],
        [InlineKeyboardButton("🗓 Kalendar termina", callback_data="calv_appt:open")],
        [InlineKeyboardButton(_label("close"), callback_data="sub:close")],
    ])


def _owner_podesavanja_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(_label(lb), callback_data=cb) for lb, cb in r]
        for r in _OWNER_SECTION_BUTTONS
    ]
    buttons.append([InlineKeyboardButton(_label("close"), callback_data="sub:close")])
    return InlineKeyboardMarkup(buttons)
```

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -q`
Expected: PASS (ažuriraj postojeće testove koji assert-uju stari tekst ako treba).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q` (expected green, 7 poznatih test_errors pollution ako pun suite), `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/owner_menus.py src/bot/child/ui_labels.py tests/unit/test_menu.py
git commit -m "feat: konzistentne etikete i izlaz u vlasnickim menijima"
```

---

### Task 3: Emoji etikete — booking, edit, calendar, cancel, import, promo

**Files:**
- Modify: `src/handlers/booking/keyboards.py`, `src/handlers/edit/change.py`, `src/handlers/edit/select.py`, `src/handlers/edit/review.py`, `src/handlers/edit/submit.py`, `src/handlers/calendar.py`, `src/handlers/appointment_calendar.py`, `src/handlers/cancel.py`, `src/handlers/bulk_import/__init__.py`, `src/handlers/import_appointments.py`, `src/handlers/promotion.py`, `src/handlers/online_payment.py`, `src/handlers/guidance.py`
- Test: `tests/unit/test_booking.py`, `tests/unit/test_edit.py`, `tests/unit/test_calendar.py`, `tests/unit/test_cancel.py`, `tests/unit/test_import*.py`, `tests/unit/test_promotion.py`

**Interfaces:**
- Consumes: `BUTTON_LABELS` iz Task 1.
- Produces: svi dugmići u tim tokovima koriste konzistentan emoji prefiks; Nazad = `◀️`, Zatvori/Odustani = `❌`, Potvrdi/Primeni = `✅`.

- [ ] **Step 1: Grep inventar trenutnih dugmića**

Run: `rg -n "InlineKeyboardButton\(" src/handlers/booking/keyboards.py src/handlers/edit/ src/handlers/calendar.py src/handlers/appointment_calendar.py src/handlers/cancel.py src/handlers/bulk_import/ src/handlers/import_appointments.py src/handlers/promotion.py src/handlers/online_payment.py src/handlers/guidance.py`
Expected: lista svih dugmića koje treba standardizovati.

- [ ] **Step 2: Napiši test da svi glavni dugmići imaju emoji**

```python
def test_booking_confirm_has_check_emoji():
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    kb = _build_confirm_keyboard()
    labels = [btn.text for row in kb.inline_keyboard for btn in row]
    assert any(t.startswith("✅") for t in labels)


def test_calendar_footer_has_close_emoji():
    from src.handlers.calendar import _build_footer_buttons

    kb = _build_footer_buttons("token")
    labels = [btn.text for row in kb.inline_keyboard for btn in row]
    assert any(t.startswith("❌") for t in labels)
```

Napomena: nazivi fabrika (`_build_confirm_keyboard`, `_build_footer_buttons`) proveri u izvornom kodu i koristi stvarne; ključni kriterijum je da tekst svakog dugmeta Nazad/Zatvori/Potvrdi koristi dogovoreni emoji (◀️/❌/✅). Ako fabrika ima drugo ime, koristi stvarno ime i testiraj isto ponašanje.

- [ ] **Step 3: Primeni `BUTTON_LABELS`/emoji u svakom fajlu**

Za svaki fajl iz liste: zameni tekst dugmića da koristi dogovoreni emoji (◀️ za Nazad, ❌ za Zatvori/Odustani, ✅ za Potvrdi/Primeni, a kategorije prema tabeli iz spec-a). Koristi `BUTTON_LABELS` gde postoji ključ; gde nema, dodaj u `ui_labels.py` i koristi.

- [ ] **Step 4: Run targeted tests**

Run: `python -m pytest tests/unit/test_booking.py tests/unit/test_edit.py tests/unit/test_calendar.py tests/unit/test_cancel.py tests/unit/test_import_appointments_handler.py tests/unit/test_promotion.py -q`
Expected: PASS (ažuriraj testove koji assert-uju stari tekst dugmića).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q` (green), `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/ tests/unit/
git commit -m "feat: konzistentan emoji na dugmicima u svim tokovima"
```

---

### Task 4: Back-chain — ◀️ Nazad + ❌ Odustani u svim wizard tokovima

**Files:**
- Modify: `src/handlers/edit/` (select/change/submit/review), `src/handlers/bulk_import/__init__.py`, `src/handlers/promotion.py`, `src/handlers/booking/booking_core.py`
- Test: `tests/unit/test_edit.py`, `tests/unit/test_import*.py`, `tests/unit/test_promotion.py`, `tests/unit/test_booking.py`

**Interfaces:**
- Consumes: `BUTTON_LABELS["back"]`, `BUTTON_LABELS["cancel_action"]`, `BUTTON_LABELS["close"]`.
- Produces: svaki višestepeni tok ima "◀️ Nazad" (korak nazad, čuva stanje) i "❌ Odustani" (izlaz + čist stanje).

- [ ] **Step 1: Napiši test**

```python
def test_edit_review_has_back_and_cancel():
    from src.handlers.edit.review import _review_keyboard

    kb = _review_keyboard()
    data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert "edit_cancel" in data  # ❌ Odustani postoji
```

Prilagodi prema stvarnoj strukturi fajla (naziv fabrike/keyboard-a). Ključni kriterijum: u svakom toku postoji i Nazad i Odustani/Zatvori.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_edit.py -k "back_and_cancel" -v`
Expected: FAIL ili postojeći test ne pokriva obe akcije.

- [ ] **Step 3: Implement back-chain**

Za svaki tok: proveri da li već ima i Nazad i Odustani/Zatvori. Gde nedostaje, dodaj dugme (◀️ Nazad → vraća na prethodni korak, ❌ Odustani → čist `context.user_data` wizard stanje i vraća na matični meni). Koristi `BUTTON_LABELS`.

- [ ] **Step 4: Run targeted tests**

Run: `python -m pytest tests/unit/test_edit.py tests/unit/test_import_appointments_handler.py tests/unit/test_promotion.py tests/unit/test_booking.py -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/ tests/unit/
git commit -m "feat: back-chain (Nazad/Odustani) u svim wizard tokovima"
```

---

### Task 5: CommandSpec.params — definicija argumenata komandi

**Files:**
- Modify: `src/commands/registry.py` (CommandSpec dataclass)
- Modify: `src/commands/spec_data_child.py` (dodati `params` za vlasničke komande sa argumentima)
- Test: `tests/unit/test_command_registry.py`

**Interfaces:**
- Consumes: ništa novo.
- Produces: `CommandSpec.params: list[dict]` — lista argumenata, svaki `{"name": "ime", "label": {"sr": ..., "en": ...}, "required": bool, "type": "text"|"int"|"float"|"date"|"time"|"telegram_id"}`. Default `field(default_factory=list)`.

- [ ] **Step 1: Write the failing test**

```python
from src.commands.registry import CommandSpec


def test_command_spec_has_params_field():
    spec = CommandSpec(id="x", bot="child", handler=lambda *a, **k: None, names={"sr": "x", "en": "x"})
    assert spec.params == []


def test_add_employee_params_defined():
    from src.commands.spec_data_child import CHILD_COMMANDS
    from src.commands.registry import CommandRegistry

    reg = CommandRegistry(CHILD_COMMANDS)
    spec = reg.get("add_employee")
    assert spec is not None
    assert len(spec.params) >= 1
    assert spec.params[0]["name"] == "ime"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_command_registry.py -k "params" -v`
Expected: FAIL — `params` nije u CommandSpec.

- [ ] **Step 3: Add `params` to CommandSpec**

U `src/commands/registry.py`, dodaj polje:

```python
    params: list[dict] = field(default_factory=list)
```

- [ ] **Step 4: Add `params` to vlasničke komande sa argumentima**

U `src/commands/spec_data_child.py`, za svaku vlasničku komandu koja prima argumente dodaj `params=[...]`. Primer (add_employee):

```python
    CommandSpec(id="add_employee", bot="child", handler=cmd_add_employee,
                names={"sr": "dodaj_zaposlenog", "en": "add_employee"}, owner_only=True,
                category="zaposleni",
                params=[
                    {"name": "ime", "label": {"sr": "Ime zaposlenog", "en": "Employee name"}, "required": True, "type": "text"},
                    {"name": "telegram_id", "label": {"sr": "Telegram ID (opciono, 0 za preskoči)", "en": "Telegram ID (optional, 0 to skip)"}, "required": False, "type": "telegram_id"},
                ],
                help={...}),
```

Komande koje primaju argumente (minimum — proširi po potrebi): `add_employee`, `remove_employee`, `add_service`, `remove_service`, `add_employee_service`, `employee_schedule`, `block`, `unblock`, `add_location`, `remove_location`, `mark_arrival`, `client`, `client_search`, `notify_clients`, `promotion`, `cancel_import`, `cancel_appointments_import`, `daily_report`, `statistics`.

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_command_registry.py -k "params" tests/unit/test_help_i18n.py -q`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/commands/registry.py src/commands/spec_data_child.py tests/unit/test_command_registry.py
git commit -m "feat: CommandSpec.params - definicija argumenata komandi"
```

---

### Task 6: Generički command_wizard — forma (1 arg) + wizard (2+)

**Files:**
- Create: `src/handlers/command_wizard.py`
- Create: `tests/unit/test_command_wizard.py`
- Modify: `src/bot/child/main.py` (registracija handlera za wizard callback + tekst unos)

**Interfaces:**
- Consumes: `CommandRegistry`, `CommandSpec.params` iz Task 5, `BUTTON_LABELS` iz Task 1.
- Produces:
  - `start_command_wizard(update, context, command_id: str)` — započinje tok za komandu
  - `handle_wizard_callback(update, context)` — CallbackQueryHandler `^cmdw:`
  - `handle_wizard_text(update, context)` — MessageHandler za unos tokom wizara
  - Stanje u `context.user_data["cmdw"]` = `{"command_id", "values", "step", "params"}`.

- [ ] **Step 1: Write the failing test**

```python
from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.command_wizard import start_command_wizard


async def test_wizard_1arg_asks_directly():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with patch(
        "src.handlers.command_wizard._spec_for",
        return_value=MagicMock(params=[{"name": "id", "label": {"sr": "ID", "en": "ID"}, "required": True, "type": "int"}]),
    ):
        await start_command_wizard(update, context, "remove_service")
    args = update.message.reply_text.call_args[0][0]
    assert "ID" in args


async def test_wizard_2args_asks_first_field():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with patch(
        "src.handlers.command_wizard._spec_for",
        return_value=MagicMock(params=[
            {"name": "ime", "label": {"sr": "Ime", "en": "Name"}, "required": True, "type": "text"},
            {"name": "tg", "label": {"sr": "Telegram", "en": "Telegram"}, "required": False, "type": "telegram_id"},
        ]),
    ):
        await start_command_wizard(update, context, "add_employee")
    args = update.message.reply_text.call_args[0][0]
    assert "Ime" in args
    assert context.user_data["cmdw"]["step"] == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_command_wizard.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Create `src/handlers/command_wizard.py`**

```python
from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.bot.child.ui_labels import BUTTON_LABELS

STATE_KEY = "cmdw"


def _spec_for(command_id: str):
    from src.commands.spec_data_child import CHILD_COMMANDS
    from src.commands.registry import CommandRegistry

    return CommandRegistry(CHILD_COMMANDS).get(command_id)


def _wizard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(BUTTON_LABELS["cancel_action"]["sr"], callback_data="cmdw:cancel")],
        ]
    )


async def start_command_wizard(update, context, command_id: str) -> None:
    spec = _spec_for(command_id)
    if not spec or not spec.params:
        handler = spec.handler if spec else None
        if handler:
            context.args = []
            await handler(update, context)
        return
    context.user_data[STATE_KEY] = {
        "command_id": command_id,
        "values": {},
        "step": 0,
        "params": spec.params,
    }
    await _ask_field(update, context, spec.params[0])


async def _ask_field(update, context, param: dict) -> None:
    label = param["label"].get("sr", param["name"])
    optional = "" if param.get("required", True) else " (opciono)"
    await update.message.reply_text(
        f"{label}{optional}:",
        reply_markup=_wizard_keyboard(),
    )


async def handle_wizard_text(update, context) -> None:
    state = context.user_data.get(STATE_KEY)
    if not state:
        return
    params = state["params"]
    step = state["step"]
    if step >= len(params):
        return
    param = params[step]
    value = update.message.text.strip()
    state["values"][param["name"]] = value
    state["step"] = step + 1
    if state["step"] >= len(params):
        await _run_command(update, context, state)
        return
    await _ask_field(update, context, params[state["step"]])


async def _run_command(update, context, state: dict) -> None:
    from src.commands.spec_data_child import CHILD_COMMANDS
    from src.commands.registry import CommandRegistry

    spec = CommandRegistry(CHILD_COMMANDS).get(state["command_id"])
    context.user_data.pop(STATE_KEY, None)
    if not spec:
        return
    values = state["values"]
    args = [values[p["name"]] for p in state["params"]]
    context.args = args
    await spec.handler(update, context)


async def handle_wizard_callback(update, context) -> None:
    query = update.callback_query
    await query.answer()
    if query.data == "cmdw:cancel":
        context.user_data.pop(STATE_KEY, None)
        await query.edit_message_text("Odustano.")
```

- [ ] **Step 4: Register handlers u `src/bot/child/main.py`**

```python
from src.handlers.command_wizard import handle_wizard_callback, handle_wizard_text
from telegram.ext import CallbackQueryHandler, MessageHandler, filters

app.add_handler(CallbackQueryHandler(handle_wizard_callback, pattern=r"^cmdw:"))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_wizard_text))
```

Napomena: `handle_wizard_text` mora da bude registrovan PRE postojećeg `fallback_handler`/`guidance_text_handler` da bi uhvatio unos tokom wizara. Proveri redosled u `main.py` i postavi ga na odgovarajuće mesto.

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_command_wizard.py -v`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/handlers/command_wizard.py tests/unit/test_command_wizard.py src/bot/child/main.py
git commit -m "feat: genericki command_wizard (forma + wizard)"
```

---

### Task 7: Komande kao dugmići u podmenijima vlasnika

**Files:**
- Modify: `src/bot/child/owner_menus.py` (podmeniji generišu dugmad komandi iz registra)
- Modify: `src/bot/child/handlers.py` (`_owner_commands_text` → dugmad; `handle_owner_submenu_callback` poziva wizard za komande sa params)
- Test: `tests/unit/test_menu.py`, `tests/unit/test_command_wizard.py`

**Interfaces:**
- Consumes: `CommandSpec.params` (Task 5), `command_wizard` (Task 6), `BUTTON_LABELS` (Task 1), `_owner_categories` (postojeće).
- Produces: svaka vlasnička sekcija (Usluge, Zaposleni, Raspored, Uvoz, Sistemsko, Termini, Izveštaji) prikazuje dugmad komandi; klik na komandu sa params → `start_command_wizard`; komanda bez params → direktno izvršenje.

- [ ] **Step 1: Write the failing test**

```python
async def test_submenu_shows_command_buttons():
    from src.bot.child.handlers import handle_owner_submenu_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:usluge"
    context = MagicMock()
    context.user_data = {}

    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_owner_submenu_callback(update, context)

    kwargs = q.edit_message_text.call_args[1]
    kb = kwargs["reply_markup"]
    data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert any(d.startswith("cmdw:add_service") for d in data)
    assert any(d.startswith("cmdw:remove_service") for d in data)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "command_buttons" -v`
Expected: FAIL — podmeniji trenutno prikazuju tekst, ne dugmad.

- [ ] **Step 3: Implement dugmad komandi**

U `handle_owner_submenu_callback`, umesto `_owner_commands_text` (tekst lista), generiši `InlineKeyboardMarkup` gde svaka komanda sekcije postaje dugme:
- bez `params` → `cmdw:exec:<command_id>` (direktno izvršenje)
- sa `params` → `cmdw:<command_id>` (wizard)

Callback `cmdw:exec:<id>` → poziva handler direktno. Komanda sa params → `cmdw:<id>` → `start_command_wizard`.

Dodaj `cmdw:back` dugme (◀️ Nazad → re-render sekcije) i `sub:close` (❌ Zatvori).

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -k "command_buttons or podesavanja or submenu" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/owner_menus.py src/bot/child/handlers.py tests/unit/test_menu.py
git commit -m "feat: vlasnicke komande kao dugmici u podmenijima"
```

---

### Task 8: Vlasnik-radnik toggle — model + setting u bazi

**Files:**
- Modify: `src/models/child.py` (novo polje na Owner ili config tabeli)
- Create: `src/services/owner_settings.py` (get/set toggle)
- Modify: `src/bot/child/startup.py` (učitaj toggle u bot_data)
- Test: `tests/unit/test_owner_settings.py`

**Interfaces:**
- Consumes: `Owner` model, `_sessionmaker` u bot_data.
- Produces: `get_owner_is_worker(sm, owner_id) -> bool`, `set_owner_is_worker(sm, owner_id, value) -> None`. Toggle persistiran u bazi. U bot_data: `app.bot_data["_owner_is_worker"]`.

- [ ] **Step 1: Write the failing test**

```python
async def test_owner_settings_roundtrip():
    from src.services.owner_settings import get_owner_is_worker, set_owner_is_worker
    from unittest.mock import AsyncMock, MagicMock

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    owner = MagicMock()
    owner.is_worker = False
    result = MagicMock()
    result.scalar_one_or_none.return_value = owner
    session.execute = AsyncMock(return_value=result)

    await set_owner_is_worker(sm, 1, True)
    assert owner.is_worker is True
    assert (await get_owner_is_worker(sm, 1)) is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_owner_settings.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Add `is_worker` na Owner model**

U `src/models/child.py`, na `Owner` klasu dodaj:

```python
    is_worker: Mapped[bool] = mapped_column(Boolean, default=False)
```

(Napomena: ako kolona ne postoji u DB, dodaj alembic migraciju ili `create_all`/`ALTER TABLE`. Proveri kako se šema održava — alembic. Ako se koristi auto-create, kolona se doda sama.)

- [ ] **Step 4: Create `src/services/owner_settings.py`**

```python
from __future__ import annotations

from sqlalchemy import select

from src.models.child import Owner


async def get_owner_is_worker(sm, owner_id: int) -> bool:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        return bool(owner.is_worker) if owner else False


async def set_owner_is_worker(sm, owner_id: int, value: bool) -> None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return
        owner.is_worker = value
        await session.commit()
```

- [ ] **Step 5: Učitaj toggle u startup**

U `src/bot/child/startup.py` `_on_startup`, posle postavljanja `_owner_db_id`, dodaj:

```python
from src.services.owner_settings import get_owner_is_worker

if owner:
    app.bot_data["_owner_is_worker"] = await get_owner_is_worker(sm, owner.id)
else:
    app.bot_data["_owner_is_worker"] = False
```

- [ ] **Step 6: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_owner_settings.py -v`
Expected: PASS.

- [ ] **Step 7: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 8: Commit**

```bash
git add src/models/child.py src/services/owner_settings.py src/bot/child/startup.py tests/unit/test_owner_settings.py
git commit -m "feat: vlasnik-radnik toggle (model + servis)"
```

---

### Task 9: Vlasnik-radnik toggle — komanda + dugme u Sistemsko

**Files:**
- Create: `src/handlers/owner_worker.py` (toggle komanda)
- Modify: `src/commands/spec_data_child.py` (CommandSpec za toggle)
- Modify: `src/bot/child/owner_menus.py` (dugme u Sistemsko sekciji)
- Test: `tests/unit/test_owner_worker.py`

**Interfaces:**
- Consumes: `get/set_owner_is_worker` (Task 8), `BUTTON_LABELS["owner_is_worker"]` (Task 1), `_owner_categories` mapping.
- Produces: `cmd_toggle_owner_worker(update, context)` — uključi/isključi; registrovano u registru; dugme u Sistemsko sekciji pokreće ga.

- [ ] **Step 1: Write the failing test**

```python
async def test_toggle_on_and_off():
    from src.handlers.owner_worker import cmd_toggle_owner_worker
    from unittest.mock import AsyncMock, MagicMock, patch

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}

    with (
        patch("src.handlers.owner_worker.get_owner_is_worker", new=AsyncMock(return_value=False)),
        patch("src.handlers.owner_worker.set_owner_is_worker", new=AsyncMock()) as mock_set,
    ):
        await cmd_toggle_owner_worker(update, context)
    mock_set.assert_awaited_once_with(MagicMock(), 1, True)
    text = update.message.reply_text.call_args[0][0]
    assert "radnik" in text.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_owner_worker.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Create `src/handlers/owner_worker.py`**

```python
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.services.owner_settings import get_owner_is_worker, set_owner_is_worker


async def cmd_toggle_owner_worker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    current = await get_owner_is_worker(sm, owner_id)
    new_value = not current
    await set_owner_is_worker(sm, owner_id, new_value)
    context.bot_data["_owner_is_worker"] = new_value
    state = "uključen" if new_value else "isključen"
    await update.message.reply_text(f"Radnički pogled {state}.")
```

- [ ] **Step 4: Register u `spec_data_child.py`**

```python
    CommandSpec(id="toggle_owner_worker", bot="child", handler=cmd_toggle_owner_worker,
                names={"sr": "vlasnik_radnik", "en": "owner_worker"}, owner_only=True,
                category="sistem",
                help={"sr": "Uključuje/isključuje radnički pogled za vlasnika.",
                      "en": "Toggles worker view for the owner."}),
```

I dodaj `BUTTON_LABELS["owner_is_worker"]` dugme u `_owner_categories`/Sistemsko sekciju (Task 2 struktura).

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_owner_worker.py tests/unit/test_command_registry.py -q`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/handlers/owner_worker.py src/commands/spec_data_child.py src/bot/child/owner_menus.py tests/unit/test_owner_worker.py
git commit -m "feat: toggle vlasnik-radnik (komanda + dugme)"
```

---

### Task 10: Radničke stavke u glavnom meniju vlasnika (kad je toggle ON)

**Files:**
- Modify: `src/bot/child/handlers.py` (`start` — gradi meni vlasnika; `on_menu_text` — rute za radničke stavke)
- Modify: `src/commands/spec_data.py` (`MENU_LAYOUT` — dinamički proširenje)
- Test: `tests/unit/test_menu.py`, `tests/unit/test_child.py`

**Interfaces:**
- Consumes: `app.bot_data["_owner_is_worker"]` (Task 8), `BUTTON_LABELS` (Task 1), postojeći `show_employee_schedule`/`show_employee_appointments`/`show_employee_services` handleri.
- Produces: kad je toggle ON, glavni meni vlasnika sadrži i radničke stavke (🗓 Moj raspored, 📅 Moji termini, 🛠 Moje usluge) koje pozivaju postojeće employee handlere.

- [ ] **Step 1: Write the failing test**

```python
def test_owner_menu_includes_worker_items_when_on():
    from src.bot.child.handlers import build_owner_menu
    from unittest.mock import MagicMock

    kb = build_owner_menu(is_worker=True)
    labels = [btn.text for row in kb.keyboard for btn in row]
    assert any("Moj raspored" in t for t in labels)
    assert any("Moji termini" in t for t in labels)
    assert any("Moje usluge" in t for t in labels)


def test_owner_menu_default_no_worker_items():
    from src.bot.child.handlers import build_owner_menu

    kb = build_owner_menu(is_worker=False)
    labels = [btn.text for row in kb.keyboard for btn in row]
    assert not any("Moj raspored" in t for t in labels)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "worker_items" -v`
Expected: FAIL — `build_owner_menu` ne postoji ili ne pravi razliku.

- [ ] **Step 3: Implement `build_owner_menu(is_worker)`**

U `src/bot/child/handlers.py`, izdvoji gradnju menija vlasnika u `build_owner_menu(is_worker: bool)` koja koristi `MENU_LAYOUT["owner"]` + (ako is_worker) dodaje radničke stavke. `start` handler poziva je sa `context.bot_data.get("_owner_is_worker", False)`. `on_menu_text` rute radničke stavke na postojeće `show_employee_schedule`/`show_employee_appointments`/`show_employee_services`.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -k "worker_items" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/handlers.py src/commands/spec_data.py tests/unit/test_menu.py tests/unit/test_child.py
git commit -m "feat: radnicke stavke u meniju vlasnika kad je toggle ON"
```

---

### Task 11: Sync testova na nove etikete (puni prolaz suite-a)

**Files:**
- Modify: svi test fajlovi koji assert-uju tačan tekst dugmića (prema padovima)
- Test: ceo suite

**Interfaces:**
- Consumes: sve prethodne promene.
- Produces: ceo suite zelen (uz 7 poznatih test_errors pollution koje prolaze u izolaciji).

- [ ] **Step 1: Run full suite da vidiš koji testovi padaju**

Run: `python -m pytest -q`
Expected: lista padova (tekst dugmića promenjen).

- [ ] **Step 2: Ažuriraj svaki padajući test na novi tekst**

Za svaki FAIL: ažuriraj assert da odgovara novoj emoji/etiketi. Ako je razlika samo u emoji prefiksu, koristi substring assert (`"Nazad" in text`) ili ažuriraj tačan string.

- [ ] **Step 3: Verify full suite**

Run: `python -m pytest -q`
Expected: zelen (sem 7 test_errors pollution koje su pre-existing — verifikuj da prolaze u izolaciji `python -m pytest tests/unit/test_errors.py -q`).

- [ ] **Step 4: Commit**

```bash
git add tests/unit/
git commit -m "test: uskladjivanje testova sa novim etiketama dugmica"
```

---

### Task 12: Dokumentacija + finalna verifikacija

**Files:**
- Modify: `docs/vlasnik-komande.md` (nove komande: vlasnik_radnik, wizard tokovi)
- Modify: `docs/superpowers/specs/2026-08-10-button-redesign-design.md` (status → REALIZOVANO)
- Test: ceo suite + kućni red

**Interfaces:**
- Consumes: sve prethodne taskove.
- Produces: dokumentacija sinhronizovana; spec označen kao realizovan; kućni red PASS.

- [ ] **Step 1: Ažuriraj `docs/vlasnik-komande.md`**

Dodaj `/vlasnik_radnik` (toggle) i pomeni da komande imaju dugmiće (wizard tok). Sinhronizuj sa registrom (`python scripts/verify_commands.py`).

- [ ] **Step 2: Ažuriraj dizajn spec status**

U `docs/superpowers/specs/2026-08-10-button-redesign-design.md` promeni `Status: DIZAJN` → `Status: REALIZOVANO`.

- [ ] **Step 3: Finalna verifikacija**

Run: `python -m pytest -q` (green), `ruff check src/ tests/`, `bash scripts/check_house_rules.sh` (PASS 7/0), `python scripts/verify_commands.py` (OK).

- [ ] **Step 4: Commit**

```bash
git add docs/
git commit -m "docs: redizajn dugmica realizovan - dokumentacija"
```

---

## Self-Review

**Spec coverage:**
- §Emoji konvencija (glavne, sekcije, akcione, en) → Task 1 (vokabular), Task 2/3 (primena).
- §ReplyKeyboard vs InlineKeyboard (izlazno pravilo) → Task 2 (inline izlazi; glavni meni trajan — Task 10 čuva ReplyKeyboard strukturu).
- §Raspored menija (vlasnik 2×2, Podešavanja 2×2+izlaz, Termini, zaposleni, klijent) → Task 2 (vlasnik/Podešavanja/Termini), Task 3 (zaposleni/klijent etikete), Task 10 (radničke stavke).
- §Back-chain → Task 4.
- §Komande→dugmići (hibrid: 0/1/2+) → Task 5 (params), Task 6 (wizard), Task 7 (dugmad u podmeniju).
- §Vlasnik kao jedini radnik → Task 8 (model/servis), Task 9 (toggle komanda), Task 10 (meni).
- §Testiranje → Task 11 (sync), svaki task ima testove.
- §Dokumentacija → Task 12.

**Redni zavisnosti:** Task 5 → 6 → 7 (wizard lanac); Task 8 → 9 → 10 (vlasnik-radnik); Task 1 → 2 → 3 → 4 (vizuelna konzistentnost). Task 11 i 12 završni.

**Napomene o izvodljivosti za implementera:**
- `handle_wizard_text` redosled u `main.py` mora biti pre fallback handlera.
- Alembic migracija za `Owner.is_worker` — proveriti `alembic/versions/` za pattern.
- `verify_commands.py` zahteva da svaka nova komanda bude dokumentovana u `docs/vlasnik-komande.md` (i sr i en backtick imena).
