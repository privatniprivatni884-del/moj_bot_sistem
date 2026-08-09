# Vlasnički deo child bota — Implementacioni plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jedinstven i konzistentan vlasnički UX u child botu: čisto vlasnički meni sa InlineKeyboard podmenijima, uniformna autorizacija kroz registar, meniji iz registra sa i18n, uklonjena ručna backup komanda, nova `/statistika`, mesečni kalendar termina, komande za lokacije, precizni opisi i poruke grešaka, template kao polazna tačka u setup wizardu, cleanup mrtvog koda.

**Architecture:** Sve počiva na postojećem registru komandi (`src/commands/`). `MENU_LAYOUT["owner"]` postaje čisto vlasnički (4 stavke) → `on_menu_text` otvara InlineKeyboard podmenije → podmeniji/`HELP_MENUS`/`show_owner_*` se grade iz registra po kategoriji. Kalendar koristi postojeći view mehanizam (`start_view_calendar`) sa parametrizovanim `view_type`. Sve promene su u child botu; godfather i klijentski/zaposleni deo se ne diraju.

**Tech Stack:** Python 3.12, python-telegram-bot (v21+, `Application`, `InlineKeyboardButton`, `CallbackQueryHandler`), SQLAlchemy (async), pytest, ruff.

## Global Constraints

- **Pokrivenost ≥ 90%** (`--cov-fail-under=90`), ceo suite zelen pre svakog commit-a: `python -m pytest -q` (trenutno 1813 passed, 93.75%).
- **`src/*.py` max 400 linija** — ako task pređe 400 linija u jednom fajlu, razbiti.
- **ruff čisto:** `ruff check src/ tests/`.
- **Bez komentara** u kodu osim ako se traže; korisnički vidljive poruke srpski (potvrde), i18n tamo gde već postoji (sr/en).
- **Jedini owner gate je registar** (`wiring.py` omota `require_owner` za `owner_only`). Direktne `user.id != cfg.bot.owner_id` provere se uklanjaju.
- **Kanon imena se prikazuju** (sr/en iz `names`), aliasi se ne prikazuju u meniju/`/pomoc`.
- Svaki commit nepotpisan (GPG ključ ne postoji — kao istorija).
- **Ne diraj:** godfather bot, klijentski/zaposleni booking tok, `resolve_role`, recurring (van opsega).

---

### Task 1: Ukloni ručnu backup komandu

**Files:**
- Modify: `src/commands/spec_data_child.py` (ukloniti `backup` spec + uvoz `cmd_backup`)
- Delete: `src/handlers/backup_cmd.py`
- Modify: `src/bot/child/handlers.py` (`show_owner_reports` — ukloniti `/backup` liniju)
- Modify: `src/handlers/guidance.py` (`_handle_owner_help_action["settings"]` — ukloniti `/backup` liniju)
- Modify: `tests/unit/test_backup.py` (ukloniti `TestCmdBackup` klasu i `cmd_backup` uvoz; zadržati service-level testove `create_backup`/`_ensure_backup_dir`)
- Modify: `tests/unit/test_menu.py` (`test_reports_menu` — ukloniti `assert "/backup"`)

**Interfaces:**
- Consumes: ništa novo.
- Produces: `CHILD_COMMANDS` bez `backup`; `src/services/backup.py` (create_backup) ostaje netaknut — backup je automatika (cron).

- [ ] **Step 1: Ukloni `backup` iz registra**

U `src/commands/spec_data_child.py`:
1. Ukloni liniju importa `from src.handlers.backup_cmd import cmd_backup`.
2. Ukloni ceo `CommandSpec(id="backup", ...)` blok (linije ~65-67).

- [ ] **Step 2: Obriši `src/handlers/backup_cmd.py`**

```bash
git rm src/handlers/backup_cmd.py
```

- [ ] **Step 3: Ukloni `/backup` iz `show_owner_reports`**

U `src/bot/child/handlers.py` `show_owner_reports`, iz teksta ukloni liniju `"/backup — Backup baze\n"`.

- [ ] **Step 4: Ukloni `/backup` iz `_handle_owner_help_action["settings"]`**

U `src/handlers/guidance.py` (oko linije 207) ukloni liniju `"/backup — Backup baze\n"` iz `_handle_owner_help_action["settings"]`.

- [ ] **Step 5: Ukloni backup testove**

U `tests/unit/test_backup.py`:
1. Ukloni `from src.handlers.backup_cmd import cmd_backup`.
2. Ukloni klasu `TestCmdBackup` (test_rejects_non_owner, test_backup_success, test_backup_failure).
3. Zadrži `_ensure_backup_dir`, `create_backup`, `backup_schema` testove.

U `tests/unit/test_menu.py` `test_reports_menu`: ukloni `assert "/backup" in text`.

- [ ] **Step 6: Run tests to verify**

Run: `python -m pytest -q`
Expected: PASS (1813 - 3 backup handler testovi + 1 assert = suite zelen).

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "refactor: uklonjena rucna backup komanda (vlasnik)"
```

---

### Task 2: Nova `/statistika` komanda

**Files:**
- Modify: `src/commands/spec_data_child.py` (dodati `CommandSpec(id="statistics")` + uvoz `cmd_statistics`)
- Modify: `src/handlers/report.py` (dodati `cmd_statistics`)
- Modify: `src/bot/child/handlers.py` (`show_owner_reports` — `/statistika` ostaje tekstualna linija; kategorija `izvestaji`)
- Modify: `tests/unit/test_report_handler.py` (dodati testove)
- Modify: `tests/unit/test_menu.py` (`test_reports_menu`)

**Interfaces:**
- Consumes: `generate_daily_report(sm, owner_id, cfg)` i `ReportData` iz `src/services/reporter.py:87` (postoji).
- Produces: `cmd_statistics(update, context)` — isti tok kao `cmd_daily_report`, samo bez slanja izveštaja ocu (`send_report_to_father`).

- [ ] **Step 1: Write the failing test** — `tests/unit/test_report_handler.py`

```python
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_cmd_statistics_replies_with_report_text():
    from src.handlers.report import cmd_statistics

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1, "_bot_id": "config"}

    report = MagicMock()
    report.text = "📊 Statistika: 5 termina"
    with patch("src.handlers.report.generate_daily_report", new_callable=AsyncMock) as mock_gen:
        mock_gen.return_value = report
        await cmd_statistics(update, context)

    update.message.reply_text.assert_awaited_once_with("📊 Statistika: 5 termina")


@pytest.mark.asyncio
async def test_cmd_statistics_db_unavailable():
    from src.handlers.report import cmd_statistics

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {}
    await cmd_statistics(update, context)
    update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/unit/test_report_handler.py::test_cmd_statistics_replies_with_report_text tests/unit/test_report_handler.py::test_cmd_statistics_db_unavailable -v`
Expected: FAIL — `cmd_statistics` ne postoji.

- [ ] **Step 3: Implement `cmd_statistics`** u `src/handlers/report.py`

```python
async def cmd_statistics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm: async_sessionmaker | None = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    result = await generate_daily_report(sm, owner_id, cfg=load_config(context.bot_data.get("_bot_id", "config")))
    if isinstance(result, str):
        await update.message.reply_text(result)
        return

    await update.message.reply_text(result.text)
```

- [ ] **Step 4: Dodaj spec u `src/commands/spec_data_child.py`**

```python
from src.handlers.report import cmd_daily_report, cmd_statistics
...
    CommandSpec(id="statistics", bot="child", handler=cmd_statistics,
                names={"sr": "statistika", "en": "statistics"}, owner_only=True,
                category="izvestaji"),
```

Dodaj ovaj spec odmah posle `daily_report` spec-a (linija ~149).

- [ ] **Step 5: Run tests to verify**

Run: `python -m pytest tests/unit/test_report_handler.py tests/unit/test_command_registry.py -v`
Expected: PASS. Proveri i `registry.lookup("statistika").id == "statistics"`.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "feat: /statistika komanda za analitiku vlasnika"
```

---

### Task 3: Ukloni stale KEYBOARD konstante (Minor #3)

**Files:**
- Modify: `src/bot/child/handlers.py` (ukloniti `OWNER_KEYBOARD`, `CLIENT_KEYBOARD`, `EMPLOYEE_KEYBOARD`)
- Modify: `src/bot/child/__init__.py` (ukloniti iz exporta)
- Modify: `tests/unit/test_menu.py` (ukloniti `TestKeyboards` stale testove, prilagoditi importe)
- Modify: `tests/unit/test_child.py` (zameniti reference na `CLIENT_KEYBOARD`/`OWNER_KEYBOARD`)

**Interfaces:**
- Produces: `src/bot/child` više ne eksportuje `OWNER_KEYBOARD`/`CLIENT_KEYBOARD`/`EMPLOYEE_KEYBOARD`. Routing koristi `build_role_keyboard` → `registry.build_menu`.

- [ ] **Step 1: Ukloni konstante iz `src/bot/child/handlers.py`**

Ukloni blok `OWNER_KEYBOARD`, `CLIENT_KEYBOARD`, `EMPLOYEE_KEYBOARD` (linije 18-41). Ako `ReplyKeyboardMarkup` postane neiskorišćen import, ukloni ga iz import linije (ali `build_role_keyboard` ga koristi — zadrži).

- [ ] **Step 2: Ukloni iz `src/bot/child/__init__.py`**

Ukloni `CLIENT_KEYBOARD`, `EMPLOYEE_KEYBOARD`, `OWNER_KEYBOARD` iz `from src.bot.child.handlers import (...)`.

- [ ] **Step 3: Prilagodi `tests/unit/test_menu.py`**

Ukloni `CLIENT_KEYBOARD`, `OWNER_KEYBOARD` iz importa; ukloni `_collect_keyboard_texts`, `OWNER_BUTTONS`, `CLIENT_BUTTONS` i klasu `TestKeyboards` (testovi `test_owner_keyboard_has_expected_buttons`, `test_client_keyboard_has_expected_buttons`, `test_employee_keyboard_has_expected_buttons`, `test_employee_buttons_in_menu_handlers`, `test_owner_has_more_buttons_than_client`). Zadrži testove bazirane na `registry.build_menu` (`test_all_keyboard_buttons_in_menu_handlers`, `test_all_menu_handlers_have_corresponding_keyboard_button`, `test_no_placeholder_function`).

- [ ] **Step 4: Prilagodi `tests/unit/test_child.py`**

- Linija ~183 (`test_start_unknown_invite_code_logs_warning`): `from src.bot.child import CLIENT_KEYBOARD` → zameni sa `build_role_keyboard` pozivom ili proveri da je `reply_markup` `ReplyKeyboardMarkup`. Preporuka: importuj `build_role_keyboard` i proveri `kwargs["reply_markup"].keyboard == registry.build_menu("sr", "client")`.
- Linija ~771 (`test_shows_back_instruction_after_appointments`, skipovan): `from src.bot.child import OWNER_KEYBOARD` → ukloni import; test je `@pytest.mark.skip` pa samo obriši referencu ili proveri `build_role_keyboard`.

- [ ] **Step 5: Run tests to verify**

Run: `python -m pytest tests/unit/test_menu.py tests/unit/test_child.py -v`
Expected: PASS. Potvrda da nigde u `src/` nema `OWNER_KEYBOARD`/`CLIENT_KEYBOARD`/`EMPLOYEE_KEYBOARD`:
`rg "OWNER_KEYBOARD|CLIENT_KEYBOARD|EMPLOYEE_KEYBOARD" src/` → prazno.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "refactor: uklonjene stale KEYBOARD konstante (Minor #3)"
```

---

### Task 4: Čisto vlasnički meni + InlineKeyboard podmeniji + autorizacija

**Files:**
- Modify: `src/commands/spec_data.py` (`MENU_LAYOUT["owner"]`, `MENU_LABELS`)
- Modify: `src/bot/child/handlers.py` (`on_menu_text`, nove `_show_owner_submenu`/podmeni funkcije, `show_owner_*` iz registra, ukloniti direktnu owner proveru u `show_owner_appointments`)
- Modify: `src/bot/child/main.py` (callback handler za podmenije)
- Modify: `tests/unit/test_menu.py`, `tests/unit/test_child.py`

**Interfaces:**
- Consumes: `registry.commands_for` nema — koristi postojeći `registry.get(id)` i filtriraj po kategoriji lokalno. `MENU_LABELS[lang]`.
- Produces:
  - `MENU_LAYOUT["owner"] = [["termini", "usluge", "izvestaji", "podesavanja"]]` (ključevi iz `MENU_LABELS`).
  - Nove `MENU_LABELS` stavke: `termini`, `usluge`, `izvestaji`, `podesavanja` (sr i en).
  - Callback podaci: `sub:termini`, `sub:usluge`, `sub:izvestaji`, `sub:podesavanja`; podsekcije `sub:zaposleni`, `sub:raspored`, `sub:uvoz`, `sub:blokade`, `sub:sistemsko`.
  - `show_owner_submenu(update, context, section: str)` — izlistava komande sekcije iz registra (kanon sr/en, sa opisom ako postoji).

- [ ] **Step 1: Write the failing test** — `tests/unit/test_menu.py`

```python
def test_owner_menu_layout_is_clean_owner_only():
    from src.commands.spec_data import MENU_LAYOUT

    assert MENU_LAYOUT["owner"] == [["termini", "usluge", "izvestaji", "podesavanja"]]


def test_owner_menu_labels_have_sr_and_en():
    from src.commands.spec_data import MENU_LABELS

    for key in ("termini", "usluge", "izvestaji", "podesavanja"):
        assert key in MENU_LABELS["sr"], key
        assert key in MENU_LABELS["en"], key


async def test_owner_menu_text_opens_submenu_inline():
    from src.bot.child.handlers import on_menu_text
    from telegram import InlineKeyboardMarkup

    update = MagicMock()
    update.message.text = MENU_LABELS["sr"]["termini"]
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await on_menu_text(update, context)

    args, kwargs = update.message.reply_text.call_args
    assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "owner_menu" -v`
Expected: FAIL — `MENU_LAYOUT["owner"]` još uvek stari; `MENU_LABELS` nema nove ključeve.

- [ ] **Step 3: Ažuriraj `src/commands/spec_data.py`**

```python
MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "termini": "📅 Termini", "usluge": "🛠 Usluge",
        "izvestaji": "📊 Izveštaji", "podesavanja": "⚙️ Podešavanja",
        "services": "📋 Usluge", "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "owner_services": "🛠 Usluge", "reports": "📊 Izveštaji",
        "settings": "⚙️ Podešavanja", "my_schedule": "🗓 Moj raspored",
        "my_services": "🛠 Moje usluge",
    },
    "en": {
        "termini": "📅 Appointments", "usluge": "🛠 Services",
        "izvestaji": "📊 Reports", "podesavanja": "⚙️ Settings",
        "services": "📋 Services", "book": "📅 Book appointment",
        "cancel_apt": "❌ Cancel appointment", "my_appts": "📅 My appointments",
        "owner_services": "🛠 Services", "reports": "📊 Reports",
        "settings": "⚙️ Settings", "my_schedule": "🗓 My schedule",
        "my_services": "🛠 My services",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["termini", "usluge", "izvestaji", "podesavanja"]],
    "employee": [["my_schedule", "my_appts"], ["my_services"]],
    "client": [["services", "book", "cancel_apt"]],
}
```

- [ ] **Step 4: Implement podmeni routing u `src/bot/child/handlers.py`**

Dodaj nakon `show_owner_appointments`:

```python
_OWNER_SUBMENU_TITLE = {
    "termini": "📅 Termini",
    "usluge": "🛠 Usluge",
    "izvestaji": "📊 Izveštaji",
    "podesavanja": "⚙️ Podešavanja",
}

_OWNER_SECTION_BUTTONS = [
    [("👤 Zaposleni", "sub:zaposleni"), ("🗓 Raspored", "sub:raspored")],
    [("📥 Uvoz/Izvoz", "sub:uvoz"), ("🚫 Blokade", "sub:blokade"), ("⚙️ Sistemsko", "sub:sistemsko")],
]


def _owner_categories(section: str) -> list[str]:
    mapping = {
        "termini": ["klijenti"],
        "usluge": ["usluge", "promo"],
        "izvestaji": ["izvestaji", "profil"],
        "zaposleni": ["zaposleni"],
        "raspored": ["raspored"],
        "uvoz": ["uvoz"],
        "blokade": ["blacklist"],
        "sistemsko": ["sistem", "profil"],
    }
    return mapping.get(section, [])


def _owner_commands_text(categories: list[str]) -> str:
    from src.commands.spec_data_child import CHILD_COMMANDS

    lines = []
    for spec in CHILD_COMMANDS:
        if not spec.owner_only:
            continue
        if spec.category not in categories:
            continue
        name = spec.names.get("sr")
        desc = (spec.help.get("sr") or "").split("\n")[0]
        lines.append(f"/{name} — {desc}" if desc else f"/{name}")
    return "\n".join(lines)
```

U `on_menu_text`, zameni granu `if action in ("book", "services")` (employee blok) tako da ostane za klijentske akcije, i dodaj:

```python
    elif action == "termini":
        role = await resolve_role(update, context)
        if role == "owner":
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:termini")],
                [InlineKeyboardButton("📅 Kalendar termina", callback_data="calv_appt:open")],
            ])
            await update.message.reply_text("📅 Termini:", reply_markup=kb)
        else:
            await _child.show_owner_appointments(update, context)
    elif action == "usluge":
        await _show_owner_section(update, context, "usluge")
    elif action == "izvestaji":
        await _show_owner_section(update, context, "izvestaji")
    elif action == "podesavanja":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("👤 Zaposleni", callback_data="sub:zaposleni"),
             InlineKeyboardButton("🗓 Raspored", callback_data="sub:raspored")],
            [InlineKeyboardButton("📥 Uvoz/Izvoz", callback_data="sub:uvoz"),
             InlineKeyboardButton("🚫 Blokade", callback_data="sub:blokade"),
             InlineKeyboardButton("⚙️ Sistemsko", callback_data="sub:sistemsko")],
        ])
        await update.message.reply_text("⚙️ Podešavanja:", reply_markup=kb)
```

Dodaj funkcije:

```python
async def _show_owner_section(update, context, section: str) -> None:
    categories = _owner_categories(section)
    text = _owner_commands_text(categories)
    await update.message.reply_text(f"{_OWNER_SUBMENU_TITLE.get(section, section)}:\n\n{text}" if text else "Nema komandi u ovoj sekciji.")


async def handle_owner_submenu_callback(update, context):
    query = update.callback_query
    await query.answer()
    section = query.data.split(":", 1)[1]
    text = _owner_commands_text(_owner_categories(section))
    await query.edit_message_text(f"{_OWNER_SUBMENU_TITLE.get(section, section)}:\n\n{text}" if text else "Nema komandi u ovoj sekciji.")
```

Napomena: `_owner_commands_text` koristi `CHILD_COMMANDS` direktno dok Task 7 ne doda `registry` helper — dovoljno, pošto je registar jedini izvor.

- [ ] **Step 5: Registruj callback handler u `src/bot/child/main.py`**

```python
from src.bot.child.handlers import handle_owner_submenu_callback
...
    app.add_handler(CallbackQueryHandler(handle_owner_submenu_callback, pattern=r"^sub:"))
```

- [ ] **Step 6: Ukloni direktnu owner proveru u `show_owner_appointments`**

U `src/bot/child/handlers.py` `show_owner_appointments`, ukloni blok:
```python
    user = update.effective_user
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    if not user or user.id != cfg.bot.owner_id:
        return
```
Ali očuvaj `cfg` ako se koristi kasnije u funkciji (proveri — ne koristi se, `owner_id` iz `_owner_db_id`). Ukloni ceo blok. Registar gate štiti.

- [ ] **Step 7: Run tests to verify**

Run: `python -m pytest tests/unit/test_menu.py tests/unit/test_child.py -v`
Expected: PASS. Ažuriraj stare `test_routes_*` testove u `test_menu.py` da prate novi `MENU_LAYOUT` (npr. `test_routes_izvestaji` — sada otvara podmeni, ne `show_owner_reports` direktno; patchaj `show_owner_reports` preko podmenija ili prilagodi assert).

- [ ] **Step 8: Commit**

```bash
git add -A && git commit -m "feat: cisto vlasnicki meni sa InlineKeyboard podmenijima"
```

---

### Task 5: `/pomoc` (HELP_MENUS) usklađivanje + „Zatvori" + konsolidacija prikaza termina

**Files:**
- Modify: `src/handlers/guidance.py` (`HELP_MENUS["owner"]`, `_handle_owner_help_action`, `help_all` sa „Zatvori")
- Modify: `tests/unit/test_guidance.py`, `tests/unit/test_help_i18n.py`

**Interfaces:**
- Produces: `HELP_MENUS["owner"]["options"]` sa stavkama `Usluge`, `Termini`, `Izveštaji`, `Podešavanja`, `📋 Sve komande` (kao `MENU_LAYOUT`). `help_all` i sve akcije vraćaju „❌ Zatvori" dugme.

- [ ] **Step 1: Write the failing test** — `tests/unit/test_guidance.py`

```python
def test_owner_help_menu_matches_owner_layout():
    from src.handlers.guidance import HELP_MENUS

    labels = [label for label, _ in HELP_MENUS["owner"]["options"] if not label.startswith("📋 Sve")]
    from src.commands.spec_data import MENU_LABELS

    expected = {MENU_LABELS["sr"]["termini"], MENU_LABELS["sr"]["usluge"],
                MENU_LABELS["sr"]["izvestaji"], MENU_LABELS["sr"]["podesavanja"]}
    assert set(labels) == expected


async def test_help_all_has_close_button():
    from src.handlers.guidance import handle_help_callback

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.data = "help_all"
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user.id = 1
    context = MagicMock()
    context.bot_data = {}
    context.user_data = {}

    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_help_callback(update, context)

    _, kwargs = update.callback_query.edit_message_text.call_args
    assert "❌ Zatvori" in str(kwargs["reply_markup"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_guidance.py -k "owner_help_menu or help_all" -v`
Expected: FAIL.

- [ ] **Step 3: Ažuriraj `HELP_MENUS["owner"]`**

```python
    "owner": {
        "title": "Šta želite da uradite?",
        "options": [
            ("🛠 Usluge", "help:owner:services"),
            ("📅 Termini", "help:owner:appointments"),
            ("📊 Izveštaji", "help:owner:reports"),
            ("⚙️ Podešavanja", "help:owner:settings"),
            ("📋 Sve komande", "help_all"),
        ],
    },
```

- [ ] **Step 4: `help_all` sa „Zatvori" dugmetom**

U `handle_help_callback` grani `if data == "help_all"`, zameni `await query.edit_message_text(text)` sa:

```python
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Zatvori", callback_data="help_close")]])
        await query.edit_message_text(text, reply_markup=kb)
```

- [ ] **Step 5: Konsoliduj prikaz termina u `_handle_owner_help_action["appointments"]`**

Zameni telo `_handle_owner_help_action["appointments"]` (linije ~169-197) da poziva zajednički prikaz. Pošto je `show_owner_appointments` reply-baziran (šalje nove poruke), a ovde je `edit_message_text` — izdvoj zajednički builder `_owner_appointments_text(sm, owner_id, cfg) -> str | None` u `src/bot/child/handlers.py` koji vraća tekst termina, i koristi ga i `show_owner_appointments` i `_handle_owner_help_action`.

U `src/bot/child/handlers.py` dodaj:

```python
async def _owner_appointments_text(sm, owner_id, cfg) -> str | None:
    from datetime import date
    from src.models.child import Appointment

    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == owner_id)
            .where(Appointment.appointment_date >= date.today())
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        return None
    lines = ["📋 Predstojeći termini:", ""]
    for a in apts:
        d = a.appointment_date.strftime("%d.%m.%Y")
        t = a.start_time.strftime("%H:%M")
        lines.append(f"• {d} {t} — {a.client_name}")
    return "\n".join(lines)
```

I preradi `show_owner_appointments` da koristi builder (i dalje šalje po-termin poruke sa „✏️ Izmeni" — zadrži postojeći tok). `_handle_owner_help_action["appointments"]` koristi builder za `edit_message_text`.

- [ ] **Step 6: Dodaj „Zatvori" za sve owner akcije u `_handle_owner_help_action`**

Na kraju `_handle_owner_help_action`, svi `edit_message_text` pozivi treba da imaju `reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Zatvori", callback_data="help_close")]])`. Ovo rešava Minor #4 za sve akcije.

- [ ] **Step 7: Run tests to verify**

Run: `python -m pytest tests/unit/test_guidance.py tests/unit/test_help_i18n.py tests/unit/test_menu.py -v`
Expected: PASS (ažuriraj testove koji sadrže stari `HELP_MENUS["owner"]` i `help_all` bez dugmeta).

- [ ] **Step 8: Commit**

```bash
git add -A && git commit -m "feat: /pomoc uskladjivanje sa menijem, Zatvori dugme, konsolidovan prikaz termina"
```

---

### Task 6: Mesečni kalendar zakazanih termina

**Files:**
- Modify: `src/handlers/calendar.py` (`start_view_calendar` dobija `view_type`, `route_view_calendar_callback` razgrananje)
- Modify: `src/handlers/schedule_overrides.py` (override tok ostaje; poziva `start_view_calendar` sa `view_type="overrides"`)
- Modify: `src/bot/child/handlers.py` (kalendar ulaz u „Termini" podmeniju — već dodato kao `calv_appt:open`; sada implementacija)
- Create: `src/handlers/appointment_calendar.py` (detalj dana sa terminima → `edit_sel:<id>`)
- Modify: `src/bot/child/main.py` (handler za `calv_appt:`)
- Modify: `tests/unit/test_calendar.py`, `tests/unit/test_schedule_overrides.py`, novi `tests/unit/test_appointment_calendar.py`

**Interfaces:**
- Consumes: `Appointment` model (appointment_date, start_time, end_time, client_name, employee_id, status, id), `Employee` model (id, name).
- Produces:
  - `start_view_calendar(..., view_type: str = "overrides")` — nova parametarska vrednost `"appointments"`.
  - `start_appointment_calendar(update, context)` — priprema `marked` iz `Appointment` za tekući mesec.
  - `handle_appointment_day_detail(update, context, iso_date)` — lista termina dana + „✏️ Izmeni" (`edit_sel:<id>`) + „◀️ Nazad" + „❌ Zatvori".
  - Callback `calv_appt:` (novi view state pod `calview` sa `view_type="appointments"`).

- [ ] **Step 1: Write the failing test** — `tests/unit/test_appointment_calendar.py`

```python
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.calendar import start_view_calendar


async def test_start_view_calendar_stores_view_type():
    update = MagicMock()
    update.effective_user.id = 1
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    await start_view_calendar(update, context, marked={date(2026, 8, 10): "🔴"}, view_type="appointments")

    token = context.user_data["calview_token"]
    assert context.user_data["calview"][token]["view_type"] == "appointments"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_appointment_calendar.py -v`
Expected: FAIL — `start_view_calendar` nema `view_type` param.

- [ ] **Step 3: Parametrizuj `start_view_calendar` u `src/handlers/calendar.py`**

```python
async def start_view_calendar(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    title: str = "Kalendar:",
    marked: dict[date, str] | None = None,
    view_type: str = "overrides",
) -> None:
    token = secrets.token_hex(4)
    today = date.today()
    state = {
        "title": title,
        "marked": marked or {},
        "year": today.year,
        "month": today.month,
        "user_id": update.effective_user.id if update.effective_user else None,
        "view_type": view_type,
    }
    context.user_data["calview"] = {token: state}
    context.user_data["calview_token"] = token
    await _render_view_calendar(update, context, state, token)
```

U `_render_view_calendar`, legenda zavisi od `view_type`:

```python
    if state.get("view_type") == "appointments":
        legend = "🔴 = potvrđeni\n🟢 = završeni"
    else:
        legend = "🔴 = neradni dan\n🟢 = radni dan"
    text = f"{state['title']}\n\n{legend}"
```

U `_build_month_view` marks prefiks: već radi (`f"{marks[d]} "`).

- [ ] **Step 4: `start_appointment_calendar` u `src/handlers/appointment_calendar.py`**

```python
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from src.handlers.calendar import start_view_calendar
from src.models.child import Appointment, Employee

_STATUS_MARK = {
    "confirmed": "🔴",
    "completed": "🟢",
    "cancelled": "⚪",
    "no_show": "⚪",
}

_MARK_PRIORITY = {"confirmed": 0, "completed": 1, "cancelled": 2, "no_show": 2}


async def start_appointment_calendar(update, context) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.owner_id == owner_id,
                Appointment.appointment_date >= today.replace(day=1),
            )
        )
        apts = result.scalars().all()

    marked: dict[date, str] = {}
    for a in apts:
        mark = _STATUS_MARK.get(a.status, "🔴")
        cur = marked.get(a.appointment_date)
        if cur is None or _MARK_PRIORITY[a.status] < _MARK_PRIORITY.get(
            next((s for s, m in _STATUS_MARK.items() if m == cur), "confirmed"), 0
        ):
            marked[a.appointment_date] = mark

    await start_view_calendar(
        update,
        context,
        title="📅 Kalendar termina — izaberite dan:",
        marked=marked,
        view_type="appointments",
    )


async def handle_appointment_day_detail(update, context, iso_date: str) -> None:
    query = update.callback_query
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        await query.edit_message_text("Neispravan datum.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.owner_id == owner_id,
                Appointment.appointment_date == d,
            ).order_by(Appointment.start_time)
        )
        apts = result.scalars().all()
        emp_ids = {a.employee_id for a in apts if a.employee_id is not None}
        emp_names: dict[int, str] = {}
        if emp_ids:
            emps = await session.execute(select(Employee).where(Employee.id.in_(emp_ids)))
            emp_names = {e.id: e.name for e in emps.scalars().all()}

    if not apts:
        lines = [f"📅 {d.strftime('%d.%m.%Y')}", "Nema termina za ovaj dan."]
        buttons = [
            [InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
             InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close")]
        ]
        await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))
        return

    lines = [f"📅 {d.strftime('%d.%m.%Y')}", ""]
    rows = []
    for a in apts:
        t = f"{a.start_time.strftime('%H:%M')}–{a.end_time.strftime('%H:%M')}"
        emp = emp_names.get(a.employee_id, "—") if a.employee_id is not None else "—"
        lines.append(f"• {t} — {a.client_name} — {emp}")
        rows.append([InlineKeyboardButton(f"✏️ Izmeni {t} {a.client_name}", callback_data=f"edit_sel:{a.id}")])
    token = context.user_data.get("calview_token", "")
    rows.append([
        InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
        InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close"),
    ])
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))
```

- [ ] **Step 5: Razgranaj `route_view_calendar_callback` u `src/handlers/calendar.py`**

```python
async def route_view_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await handle_view_calendar_callback(update, context)
    day = context.user_data.pop("calview_day", None)
    show_text = context.user_data.pop("calview_text", None)
    token = context.user_data.get("calview_token", "")
    cal_view = (context.user_data.get("calview") or {}).get(token) or {}
    view_type = cal_view.get("view_type", "overrides")
    if day is not None:
        if view_type == "appointments":
            from src.handlers.appointment_calendar import handle_appointment_day_detail
            await handle_appointment_day_detail(update, context, day)
        else:
            from src.handlers.schedule_overrides import _handle_override_detail
            await _handle_override_detail(update, context, day)
    elif show_text:
        if view_type == "appointments":
            from src.handlers.appointment_calendar import start_appointment_calendar
            await start_appointment_calendar(update, context)
        else:
            from src.handlers.schedule_overrides import _handle_override_text_list
            await _handle_override_text_list(update, context)
```

- [ ] **Step 6: Override tok zadrži `view_type="overrides"` (default) — nema promene u `schedule_overrides.py`** (default vrednost pokriva). Proveri da `_handle_override_detail`/`_handle_override_text_list` i dalje rade (testovi već postoje).

- [ ] **Step 7: Kalendar ulaz u „Termini" podmeniju**

U `on_menu_text` grani `action == "termini"`, callback `calv_appt:open` → handler:

```python
async def handle_appointment_calendar_open(update, context):
    query = update.callback_query
    await query.answer()
    from src.handlers.appointment_calendar import start_appointment_calendar
    await start_appointment_calendar(update, context)
```

U `src/bot/child/main.py`:
```python
    app.add_handler(CallbackQueryHandler(handle_appointment_calendar_open, pattern=r"^calv_appt:"))
```

- [ ] **Step 8: Run tests to verify**

Run: `python -m pytest tests/unit/test_calendar.py tests/unit/test_schedule_overrides.py tests/unit/test_appointment_calendar.py tests/unit/test_edit.py -v`
Expected: PASS — override tok netaknut, oba režima koegzistiraju.

- [ ] **Step 9: Commit**

```bash
git add -A && git commit -m "feat: mesecni kalendar zakazanih termina (view_type parametrizacija)"
```

---

### Task 7: Komande za upravljanje lokacijama

**Files:**
- Create: `src/handlers/locations.py`
- Modify: `src/commands/spec_data_child.py` (3 nova spec-a + importi)
- Modify: `src/bot/child/handlers.py` (`_owner_categories` — kategorija `lokacije` u „Podešavanja"/Zaposleni sekciju)
- Create: `tests/unit/test_locations_commands.py`

**Interfaces:**
- Consumes: `Location` model (owner_id, name, address, is_active).
- Produces:
  - `cmd_add_location(update, context)` — `/dodaj_lokaciju <naziv> [adresa]`
  - `cmd_list_locations(update, context)` — `/lista_lokacija`
  - `cmd_remove_location(update, context)` — `/obrisi_lokaciju <naziv>`
  - Kategorija: `lokacije`. Sekcija: „Podešavanja" — dodaj u `_owner_categories["sistemsko"]` ili u novu sekciju. Odluka: dodaj u `zaposleni` kategoriju mapu tako da se prikazuju u „👤 Zaposleni" sekciji (uz zaposlene), i u `_owner_categories` dodaj `"lokacije": ["lokacije"]` kao posebna podsekcija je preterano — dodaj `lokacije` u listu kategorija sekcije `zaposleni` (`"zaposleni": ["zaposleni", "lokacije"]`).

- [ ] **Step 1: Write the failing test** — `tests/unit/test_locations_commands.py`

```python
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_add_location_creates_row():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon", "Bulevar 1"]
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock())
    session.add = MagicMock()
    session.commit = AsyncMock()
    sm.return_value.__aenter__.return_value = session

    await cmd_add_location(update, context)

    session.add.assert_called_once()
    text = update.message.reply_text.call_args[0][0]
    assert "Salon" in text


@pytest.mark.asyncio
async def test_add_location_missing_args():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = []
    context.bot_data = {}
    await cmd_add_location(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "/dodaj_lokaciju" in text


@pytest.mark.asyncio
async def test_remove_location_deactivates():
    from src.handlers.locations import cmd_remove_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    loc = MagicMock()
    loc.name = "Salon"
    result = MagicMock()
    result.scalar_one_or_none.return_value = loc
    session.execute = AsyncMock(return_value=result)
    session.commit = AsyncMock()
    sm.return_value.__aenter__.return_value = session

    await cmd_remove_location(update, context)

    assert loc.is_active is False
    session.commit.assert_awaited()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/unit/test_locations_commands.py -v`
Expected: FAIL — modul `locations` ne postoji.

- [ ] **Step 3: Implement `src/handlers/locations.py`**

```python
from __future__ import annotations

from sqlalchemy import select

from src.models.child import Location
from src.config import load_config

from telegram import Update
from telegram.ext import ContextTypes

FORMAT_ADD = "Koristite: /dodaj_lokaciju <naziv> [adresa]\nPrimer: /dodaj_lokaciju Salon Bulevar_1"


async def cmd_add_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text(f"Neispravan format. {FORMAT_ADD}")
        return
    name = context.args[0]
    address = " ".join(context.args[1:]) if len(context.args) > 1 else ""
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        existing = await session.execute(
            select(Location).where(
                Location.owner_id == owner_id,
                Location.name == name,
                Location.is_active,
            )
        )
        if existing.scalar_one_or_none():
            await update.message.reply_text(f"Lokacija '{name}' već postoji.")
            return
        session.add(Location(owner_id=owner_id, name=name, address=address, is_active=True))
        await session.commit()
    await update.message.reply_text(f"✅ Lokacija dodata: {name}" + (f" ({address})" if address else ""))


async def cmd_list_locations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner_id, Location.is_active).order_by(Location.name)
        )
        locations = result.scalars().all()
    if not locations:
        await update.message.reply_text(
            "Nema lokacija. Dodajte: /dodaj_lokaciju <naziv> [adresa] (primer: /dodaj_lokaciju Salon Bulevar_1)."
        )
        return
    lines = ["📍 Lokacije:"]
    for loc in locations:
        lines.append(f"• {loc.name}" + (f" — {loc.address}" if loc.address else ""))
    await update.message.reply_text("\n".join(lines))


async def cmd_remove_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Koristite: /obrisi_lokaciju <naziv>\nPrimer: /obrisi_lokaciju Salon")
        return
    name = context.args[0]
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Location).where(
                Location.owner_id == owner_id,
                Location.name == name,
                Location.is_active,
            )
        )
        loc = result.scalar_one_or_none()
        if not loc:
            await update.message.reply_text(f"Lokacija '{name}' ne postoji.")
            return
        loc.is_active = False
        await session.commit()
    await update.message.reply_text(f"✅ Lokacija '{name}' uklonjena.")
```

- [ ] **Step 4: Dodaj spec-ove u `src/commands/spec_data_child.py`**

```python
from src.handlers.locations import cmd_add_location, cmd_list_locations, cmd_remove_location
...
    CommandSpec(id="add_location", bot="child", handler=cmd_add_location,
                names={"sr": "dodaj_lokaciju", "en": "add_location"}, owner_only=True,
                category="lokacije"),
    CommandSpec(id="list_locations", bot="child", handler=cmd_list_locations,
                names={"sr": "lista_lokacija", "en": "list_locations"}, owner_only=True,
                category="lokacije"),
    CommandSpec(id="remove_location", bot="child", handler=cmd_remove_location,
                names={"sr": "obrisi_lokaciju", "en": "remove_location"}, owner_only=True,
                category="lokacije"),
```

- [ ] **Step 5: Sekcija u podmeniju**

U `src/bot/child/handlers.py` `_owner_categories`, dodaj `"lokacije"` u sekciju `zaposleni`:
```python
        "zaposleni": ["zaposleni", "lokacije"],
```

- [ ] **Step 6: Run tests to verify**

Run: `python -m pytest tests/unit/test_locations_commands.py tests/unit/test_command_registry.py tests/unit/test_verify_commands.py -v`
Expected: PASS. Proveri `registry.lookup("dodaj_lokaciju").id == "add_location"`.

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "feat: komande za upravljanje lokacijama"
```

---

### Task 8: Precizni opisi komandi (help sr/en) — sve komande

**Files:**
- Modify: `src/commands/spec_data_child.py` (dodati `help={"sr": ..., "en": ...}` za sve spec-ove)
- Modify: `tests/unit/test_help_i18n.py` (test da sve komande imaju help)

**Interfaces:**
- Produces: svaki `CommandSpec` u `CHILD_COMMANDS` ima `help["sr"]` i `help["en"]` u formatu:
  `Kratak opis.\nUzima: <arg1> <arg2>\nPrimer: /komanda vrednost1 vrednost2` (ako komanda nema argumente, preskoči `Uzima`/`Primer`).
  Za argumente koji su opcioni: `[arg]`.
  Svi tekstovi srpski (sr) i engleski (en), bez emoji-ja u help opisu.

- [ ] **Step 1: Write the failing test** — `tests/unit/test_help_i18n.py`

```python
def test_all_child_commands_have_help_sr_and_en():
    from src.commands.spec_data_child import CHILD_COMMANDS

    for spec in CHILD_COMMANDS:
        assert spec.help.get("sr"), f"{spec.id} missing sr help"
        assert spec.help.get("en"), f"{spec.id} missing en help"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_help_i18n.py -k "all_child" -v`
Expected: FAIL — nijedna komanda nema help.

- [ ] **Step 3: Dodaj help za sve 46+ komande**

Za svaki `CommandSpec` u `CHILD_COMMANDS` dodaj `help={"sr": "...", "en": "..."}`. Tekstovi (sr — obavezno poštovati format; en — prevod):

**Sistem:**
- `start`: sr `Pokreće bota i prikazuje meni.\nPrimer: /start`, en `Starts the bot and shows the menu.\nExample: /start`
- `health`: sr `Provera statusa bota (vraća OK).`, en `Bot health check (returns OK).`
- `help`: sr `Prikazuje listu komandi i pomoć.\nPrimer: /pomoc`, en `Shows the list of commands and help.\nExample: /help`
- `cancel`: sr `Otkazuje termin (koristi se u toku zakazivanja).`, en `Cancels an appointment (used during booking).`
- `language`: sr `Menja jezik bota.\nUzima: <sr|en>\nPrimer: /jezik sr`, en `Changes bot language.\nTakes: <sr|en>\nExample: /language sr`
- `online_payment`: sr `Uključuje/isključuje online plaćanje.\nPrimer: /online_placanje`, en `Turns online payment on/off.\nExample: /online_payment`
- `setup`: sr `Pokreće vodič za podešavanje (usluge, zaposleni, radno vreme).`, en `Starts the setup wizard (services, employees, hours).`
- `statistics` (Task 2): sr `Prikazuje analitiku bota (termini, otkazivanja, prihod, klijenti).`, en `Shows bot analytics (appointments, cancellations, revenue, clients).`

**Usluge:**
- `add_service`: sr `Dodaje novu uslugu u ponudu.\nUzima: <naziv> <trajanje_min> <cena> [opis]\nPrimer: /dodaj_uslugu Šišanje 30 1500`, en `Adds a new service to your offer.\nTakes: <name> <duration_min> <price> [description]\nExample: /add_service Haircut 30 1500`
- `list_services`: sr `Prikazuje listu aktivnih usluga.`, en `Shows the list of active services.`
- `remove_service`: sr `Uklanja uslugu.\nUzima: <id>\nPrimer: /obrisi_uslugu 3`, en `Removes a service.\nTakes: <id>\nExample: /remove_service 3`

**Klijenti:**
- `client`: sr `Prikazuje profil klijenta.\nUzima: <ime ili id>\nPrimer: /klijent Marko`, en `Shows client profile.\nTakes: <name or id>\nExample: /client Marko`
- `my_clients`: sr `Prikazuje listu klijenata.`, en `Shows the list of clients.`
- `mark_arrival`: sr `Označava da je klijent došao na termin.\nUzima: <id termina>\nPrimer: /oznaci_dolazak 12`, en `Marks that a client arrived for an appointment.\nTakes: <appointment id>\nExample: /mark_arrival 12`
- `client_search`: sr `Pretražuje klijente.\nUzima: <upit>\nPrimer: /klijent_pretraga Marko`, en `Searches clients.\nTakes: <query>\nExample: /client_search Marko`
- `unmet_requests`: sr `Prikazuje poslednje neostvarene zahteve klijenata.`, en `Shows recent unmet client requests.`

**Blacklist:**
- `block`: sr `Blokira klijenta.\nUzima: <telegram_id> [razlog]\nPrimer: /blokiraj 123456789`, en `Blocks a client.\nTakes: <telegram_id> [reason]\nExample: /block 123456789`
- `unblock`: sr `Odblokira klijenta.\nUzima: <telegram_id>\nPrimer: /odblokiraj 123456789`, en `Unblocks a client.\nTakes: <telegram_id>\nExample: /unblock 123456789`
- `list_blocked`: sr `Prikazuje listu blokiranih klijenata.`, en `Shows the list of blocked clients.`

**Zaposleni:**
- `add_employee`: sr `Dodaje zaposlenog.\nUzima: <ime> [@telegram]\nPrimer: /dodaj_zaposlenog Ana @ana`, en `Adds an employee.\nTakes: <name> [@telegram]\nExample: /add_employee Ana @ana`
- `remove_employee`: sr `Uklanja zaposlenog.\nUzima: <id>\nPrimer: /ukloni_zaposlenog 2`, en `Removes an employee.\nTakes: <id>\nExample: /remove_employee 2`
- `list_employees`: sr `Prikazuje listu zaposlenih.`, en `Shows the list of employees.`
- `add_employee_service`: sr `Povezuje uslugu sa zaposlenim.\nUzima: <id_zaposlenog> <id_usluge>\nPrimer: /dodaj_uslugu_zaposlenom 2 3`, en `Links a service to an employee.\nTakes: <employee_id> <service_id>\nExample: /add_employee_service 2 3`
- `link_services`: sr `Interaktivno povezuje usluge zaposlenom.`, en `Interactively links services to an employee.`

**Raspored:**
- `employee_schedule`: sr `Prikazuje/menja raspored zaposlenog.\nUzima: <id_zaposlenog> [add <dan> HH:MM HH:MM | remove <id>]\nPrimer: /raspored_zaposlenog 2`, en `Shows/edits employee schedule.\nTakes: <employee_id> [add <day> HH:MM HH:MM | remove <id>]\nExample: /employee_schedule 2`
- `working_day`: sr `Dodaje vanredni radni dan.\nUzima: <datum> <od> <do>\nPrimer: /radni_dan 2026-08-15 08:00 13:00`, en `Adds an extra working day.\nTakes: <date> <from> <to>\nExample: /working_day 2026-08-15 08:00 13:00`
- `non_working_day`: sr `Postavlja neradni dan.\nUzima: <datum> [razlog]\nPrimer: /neradni_dan 2026-08-15`, en `Sets a non-working day.\nTakes: <date> [reason]\nExample: /non_working_day 2026-08-15`
- `non_working_period`: sr `Postavlja period neradnih dana.\nUzima: <od> <do>\nPrimer: /neradni_period 2026-08-15 2026-08-20`, en `Sets a non-working period.\nTakes: <from> <to>\nExample: /non_working_period 2026-08-15 2026-08-20`
- `modify_day`: sr `Menja radno vreme za dan.\nUzima: <datum> <od> <do>\nPrimer: /izmeni_dan 2026-08-15 08:00 13:00`, en `Changes working hours for a day.\nTakes: <date> <from> <to>\nExample: /modify_day 2026-08-15 08:00 13:00`
- `schedule_override`: sr `Prikazuje izuzetke rasporeda (kalendar).`, en `Shows schedule overrides (calendar).`
- `delete_override`: sr `Briše izuzetak rasporeda.\nUzima: <datum>\nPrimer: /obrisi_izuzetak 2026-08-15`, en `Deletes a schedule override.\nTakes: <date>\nExample: /delete_override 2026-08-15`

**Promo:**
- `promotion`: sr `Šalje promociju klijentima.\nUzima: <tekst>\nPrimer: /promocija Letnja akcija 20%`, en `Sends a promotion to clients.\nTakes: <text>\nExample: /promotion Summer sale 20%`
- `remove_promotion`: sr `Uklanja aktivnu promociju.`, en `Removes the active promotion.`
- `notify_clients`: sr `Obaveštava klijente o usluzi.\nUzima: <usluga>\nPrimer: /obavesti_klijente Šišanje`, en `Notifies clients about a service.\nTakes: <service>\nExample: /notify_clients Haircut`

**Profil:**
- `profile`: sr `Učitava šablon delatnosti.\nUzima: <naziv>\nPrimer: /profil frizer`, en `Loads a business template.\nTakes: <name>\nExample: /profile frizer`
- `profile_completeness`: sr `Prikazuje popunjenost profila (vlasnik + zaposleni).`, en `Shows profile completeness (owner + employees).`

**Izveštaji:**
- `daily_report`: sr `Prikazuje današnji izveštaj (termini, prihod, klijenti).`, en `Shows today's report (appointments, revenue, clients).`

**Uvoz:**
- `import`: sr `Uvozi zaposlene i raspored iz fajla.\nUzima: <fajl>\nPrimer: /uvoz (pošaljite fajl)`, en `Imports employees and schedule from file.\nTakes: <file>\nExample: /import (send file)`
- `export`: sr `Izvozi podatke u fajl.`, en `Exports data to a file.`
- `import_log`: sr `Prikazuje istoriju importa zaposlenih.`, en `Shows employee import history.`
- `cancel_import`: sr `Poništava poslednji import.\nUzima: <id>\nPrimer: /ponisti_uvoz 5`, en `Undoes the last import.\nTakes: <id>\nExample: /cancel_import 5`
- `template_csv`: sr `Prikazuje CSV šablon za import.`, en `Shows the CSV template for import.`
- `template_json`: sr `Prikazuje JSON šablon za import.`, en `Shows the JSON template for import.`
- `import_appointments`: sr `Uvozi termine iz fajla.\nUzima: <fajl>\nPrimer: /uvoz_termina (pošaljite fajl)`, en `Imports appointments from file.\nTakes: <file>\nExample: /import_appointments (send file)`
- `import_appointments_log`: sr `Prikazuje istoriju importa termina.`, en `Shows appointment import history.`
- `cancel_appointments_import`: sr `Poništava poslednji import termina.\nUzima: <id>\nPrimer: /ponisti_uvoz_termina 5`, en `Undoes the last appointment import.\nTakes: <id>\nExample: /cancel_appointments_import 5`

**Lokacije (Task 7):**
- `add_location`: sr `Dodaje lokaciju.\nUzima: <naziv> [adresa]\nPrimer: /dodaj_lokaciju Salon Bulevar_1`, en `Adds a location.\nTakes: <name> [address]\nExample: /add_location Salon Boulevard_1`
- `list_locations`: sr `Prikazuje listu lokacija.`, en `Shows the list of locations.`
- `remove_location`: sr `Uklanja lokaciju.\nUzima: <naziv>\nPrimer: /obrisi_lokaciju Salon`, en `Removes a location.\nTakes: <name>\nExample: /remove_location Salon`

- [ ] **Step 3b: Potvrda za postojeće handler-e**

Proveri da svaki `names` ključ odgovara handleru; help ne menja handler ponašanje — samo prikaz. Ako neki handler koristi drugi format (npr. `/setup` ne uzima argumente), uskladi tekst.

- [ ] **Step 4: Run tests to verify**

Run: `python -m pytest tests/unit/test_help_i18n.py tests/unit/test_command_registry.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "feat: precizni opisi komandi (help sr/en) za sve child komande"
```

---

### Task 9: Unifikacija poruka grešaka (standard: greška + format + primer + preduzlov)

**Files:**
- Modify: svi owner handler-i u `src/handlers/` (services, employees, employee_schedule, schedule_override, schedule_overrides, blacklist, client_commands, promotion, notify_clients, profile_load, profile_completeness, bulk_import, import_appointments, report, locations, guidance_owner)
- Modify: `tests/unit/` odgovarajući testovi

**Interfaces:**
- Produces: konzistentan šablon poruka grešaka:
  - **Greška (šta nije u redu)** — npr. „Neispravan format."
  - **Tačan format** — „Koristite: /komanda <arg1> <arg2>"
  - **Primer** — „(primer: /komanda vrednost1 vrednost2)"
  - **Preduzlov** — „Prvo dodajte uslugu: /dodaj_uslugu <naziv> <min> <cena>."
- Prioritet: Task 8 fiksira opise; ovaj task standardizuje poruke. Ne diraj poruke koje su već ispravne.

- [ ] **Step 1: Grep za neujednačene poruke**

Run: `rg -n "Koristite:|Koristi:|Neispravan|nije pronađen|nema " src/handlers/*.py | wc -l`
Expected: ~134 (baseline; broj će se smanjiti kako se standardizuju).

- [ ] **Step 2: Napravi zajedničke helper-e za greške** — `src/handlers/errors.py`

```python
from __future__ import annotations


def format_error(error: str, usage: str, example: str | None = None, prerequisite: str | None = None) -> str:
    parts = [error, f"Koristite: {usage}"]
    if example:
        parts.append(f"Primer: {example}")
    if prerequisite:
        parts.append(prerequisite)
    return "\n".join(parts)
```

- [ ] **Step 3: Standardizuj poruke u ključnim handler-ima**

Za svaki handler koji vraća „Koristite:/Koristi:" poruku, zameni sa `format_error`. Primeri (usluge):
- `cmd_add_service` (services.py): pogrešan broj argumenata → `format_error("Neispravan format.", "/dodaj_uslugu <naziv> <trajanje_min> <cena> [opis]", "/dodaj_uslugu Šišanje 30 1500")`.
- `cmd_remove_service`: `format_error("Neispravan format.", "/obrisi_usluga <id>", "/obrisi_usluga 3")`.
- Duplikat usluge: `f"Usluga '{name}' već postoji."` (ostaje).
- Preduzlov (npr. link_services bez usluga): „Nema usluga za povezivanje. Prvo dodajte uslugu: /dodaj_uslugu <naziv> <min> <cena> (primer: /dodaj_uslugu Šišanje 30 1500), pa onda ponovo pokrenite ovu komandu."

Ponovi za sve owner handler-e. Ovo je najveći task — radi ga jedan subagent sa jasnim šablonom i listom fajlova, u više commit-ova ako treba.

- [ ] **Step 4: Test da bar jedan handler iz svake kategorije prati šablon**

```python
def test_error_format_has_four_parts():
    from src.handlers.errors import format_error

    msg = format_error("Neispravan format.", "/dodaj_uslugu <naziv> <trajanje_min> <cena>", "/dodaj_uslugu Šišanje 30 1500")
    assert "Koristite:" in msg
    assert "Primer:" in msg
```

Dodaj po jedan test po kategoriji (usluge, zaposleni, raspored, uvoz, blacklist, klijenti) koji mock-uje handler sa pogrešnim unosom i proverava 4 dela.

- [ ] **Step 5: Run tests to verify**

Run: `python -m pytest -q`
Expected: PASS — svi postojeći testovi koji assert-uju tačan tekst poruke moraju biti ažurirani na novi šablon.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "feat: unifikovane poruke gresaka (greska + format + primer + preduzlov)"
```

---

### Task 10: Template kao polazna tačka u setup wizardu

**Files:**
- Modify: `src/handlers/guidance_owner.py` (`start_owner_wizard` — prvo pita za template; nove faze)
- Modify: `tests/unit/test_guidance_owner.py`, `tests/unit/test_onboarding.py`

**Interfaces:**
- Consumes: `list_templates()`, `load_template(name)`, `merge_template_additive`, `sync_config_to_db` (svi postoje).
- Produces: wizard faze: `ask_template` → `load_template` (ako da) ili postojeći tok; `_wizard_next_step` grana za `ask_template`.

- [ ] **Step 1: Write the failing test** — `tests/unit/test_guidance_owner.py`

```python
async def test_wizard_asks_for_template_first():
    from src.handlers.guidance_owner import start_owner_wizard

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {"guidance": MagicMock(active=True)}
    context.bot_data = {}

    with patch("src.handlers.guidance_owner.list_templates", return_value=["frizer", "zubar"]):
        await start_owner_wizard(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "šablon" in text or "template" in text
    assert "frizer" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_guidance_owner.py -k "template" -v`
Expected: FAIL — `start_owner_wizard` ne pita za template.

- [ ] **Step 3: Implement u `start_owner_wizard`**

```python
from src.templates import list_templates, load_template
from src.profile_loader import merge_template_additive
from src.services.onboarding import sync_config_to_db

async def start_owner_wizard(update, context) -> None:
    start_guidance(context, "owner", "wizard", "welcome")
    templates = list_templates()
    if templates:
        await update.message.reply_text(
            "Dobrodošli! Želite li da učitate šablon delatnosti?\n"
            f"Dostupni: {', '.join(templates)}\n"
            "Pošaljite naziv šablona ili napišite *ne* za ručno podešavanje."
        )
        context.user_data["guidance"].step = "ask_template"
        context.user_data["guidance"].data["templates"] = templates
        return
    await update.message.reply_text(
        "Dobrodošli! Prvo da dodamo usluge koje nudite.\n"
        "Pošaljite uslugu u formatu: Ime Trajanje Cena\n"
        "Primer: Šišanje 30 800\n"
        "Kad završite, napišite *gotovo*."
    )
    context.user_data["guidance"].step = "add_service"
    context.user_data["guidance"].data["services"] = []
```

U `handle_wizard_input` dodaj granu `elif step == "ask_template": return await _wizard_apply_template(update, context)`.

```python
async def _wizard_apply_template(update, context) -> bool:
    session = context.user_data["guidance"]
    text = update.message.text.strip().lower()
    if text == "ne":
        session.step = "add_service"
        session.data["services"] = []
        await update.message.reply_text(
            "U redu, idemo ručno. Prvo usluge.\n"
            "Pošaljite uslugu u formatu: Ime Trajanje Cena\nPrimer: Šišanje 30 800\nKad završite, napišite *gotovo*."
        )
        return True
    name = text
    if name not in session.data.get("templates", []):
        await update.message.reply_text(
            f"Nepoznat šablon: {name}. Dostupni: {', '.join(session.data['templates'])}"
        )
        return True
    try:
        template_data = load_template(name)
    except FileNotFoundError:
        await update.message.reply_text(f"Šablon '{name}' nije pronađen.")
        return True
    sm = context.bot_data.get("_sessionmaker")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if sm:
        path = Path(f"config/{context.bot_data.get('_bot_id', 'config')}.toml")
        if not path.exists():
            path = Path("config/config.toml")
        import toml
        raw = toml.load(path)
        raw = merge_template_additive(template_data, raw)
        raw["bot"]["template"] = name
        from src.profile_loader import atomic_toml_write
        atomic_toml_write(path, raw)
        async with sm() as db_session:
            await sync_config_to_db(load_config(context.bot_data.get("_bot_id", "config")), db_session)
    session.step = "ask_employees"
    await update.message.reply_text(
        f"✅ Šablon '{name}' učitan. Sada zaposleni.\nŽelite li da dodate zaposlene? (da/ne)"
    )
    return True
```

- [ ] **Step 4: Run tests to verify**

Run: `python -m pytest tests/unit/test_guidance_owner.py tests/unit/test_onboarding.py -v`
Expected: PASS. Postojeći onboarding testovi koji direktno pokreću wizard moraju biti ažurirani da prođu kroz `ask_template` fazu (ili da mock-uju `list_templates` da vrati `[]`).

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "feat: setup wizard nudi template delatnosti kao polaznu tacku"
```

---

### Task 11: Cleanup mrtvog koda (Minor #6)

**Files:**
- Modify: `src/handlers/employee_schedule.py` (ukloniti `schedule_handler` + neiskorišćene importe)
- Modify: `src/handlers/unmet_demand.py` (ukloniti `unmet_demand_handler` + neiskorišćene importe)
- Modify: `tests/unit/test_employee_schedule.py`, `tests/unit/test_unmet_demand.py`

**Interfaces:**
- Produces: `employee_schedule.py` i `unmet_demand.py` više ne eksportuju module-level `MessageHandler`-e; `cmd_employee_schedule` i `_neostvareni_cmd` ostaju (registrovani preko registra).

- [ ] **Step 1: Grep potvrda da se handleri ne registruju**

Run: `rg -n "schedule_handler|unmet_demand_handler" src/ --include="*.py" | grep -v __pycache__`
Expected: samo definicije u `employee_schedule.py:240` i `unmet_demand.py:112` (ne u `main.py`).

- [ ] **Step 2: Ukloni `schedule_handler` iz `src/handlers/employee_schedule.py`**

Ukloni:
```python
schedule_handler = MessageHandler(
    filters.COMMAND & filters.Regex(r"^/raspored_zaposlenog"), cmd_employee_schedule
)
```
I ukloni neiskorišćene importe (`MessageHandler`, `filters` ako ih ništa drugo ne koristi).

- [ ] **Step 3: Ukloni `unmet_demand_handler` iz `src/handlers/unmet_demand.py`**

Ukloni:
```python
unmet_demand_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND,
    handle_unmet_demand,
)
```
I ukloni neiskorišćene importe. Proveri da `handle_unmet_demand` koristi drugo mesto (ako je registrovano u main.py — proveri; ako jeste, zadrži funkciju).

- [ ] **Step 4: Proveri `/radno_vreme`**

Run: `rg -n "radno_vreme|radno_vreme" src/ tests/ --include="*.py" | grep -v __pycache__`
Ako postoji registrovana komanda — zadrži; ako je samo tekst — ukloni ili registruj. Potvrdi da `cmd_employee_schedule` ima sr ime `raspored_zaposlenog` (nema `/radno_vreme`) — tekst iz review-a je zastareo, ništa ne raditi osim potvrde.

- [ ] **Step 5: Run tests to verify**

Run: `python -m pytest tests/unit/test_employee_schedule.py tests/unit/test_unmet_demand.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "refactor: uklonjeni mrtvi module-level handleri (Minor #6)"
```

---

### Task 12: Dokumentacija — `docs/vlasnik-komande.md` i dizajn status

**Files:**
- Modify: `docs/vlasnik-komande.md`
- Modify: `docs/superpowers/plans/2026-08-09-owner-child-bot-dizajn.md` (status → REALIZOVANO)

- [ ] **Step 1: Ažuriraj `docs/vlasnik-komande.md`**

- §1.1 Meni vlasnika: novi `MENU_LAYOUT["owner"]` (Termini / Usluge / Izveštaji / Podešavanja) + InlineKeyboard podmeniji.
- §2.8 Izveštaji i backup: ukloni `/rezervna_kopija`; dodaj `/statistika`.
- Dodaj sekciju za lokacije (`/dodaj_lokaciju`, `/lista_lokacija`, `/obrisi_lokaciju`).
- Dodaj kalendar termina u §2.9 (ili novu sekciju).

- [ ] **Step 2: Ažuriraj dizajn status**

U `2026-08-09-owner-child-bot-dizajn.md` promeni Status u `REALIZOVANO` (osim stavki izvan opsega).

- [ ] **Step 3: Verify**

Run: `python -m pytest tests/unit/test_verify_commands.py -v` (verify da dokumentovane komande postoje u registru)
Run: `python -m pytest -q` (ceo suite)
Expected: PASS, coverage ≥ 90.

- [ ] **Step 4: Commit**

```bash
git add -A && git commit -m "docs: vlasnicki deo child bota — novi meni, statistika, lokacije, kalendar"
```

---

## Self-Review (izvršava kontroler pre Task 1)

**Spec coverage:**
- §2.1-2.3 (meni + podmeniji + /pomoc) → Task 4, Task 5.
- §2.4 (autorizacija) → Task 4 Step 6.
- §2.5 (meniji iz registra) → Task 4 (`_owner_commands_text` iz `CHILD_COMMANDS`).
- §2.6 (uklanjanje backup) → Task 1.
- §2.7 (/statistika) → Task 2.
- §2.8 (stale KEYBOARD, Minor #3) → Task 3.
- §2.9 (konsolidacija + Zatvori, Minor #4) → Task 5.
- §2.10 (kalendar termina) → Task 6.
- §2.11 (opisi + greške) → Task 8 + Task 9.
- §2.12 (edit tok) → Task 6 (kalendar → `edit_sel:<id>`), postojeći tok zadržan.
- §2.13 (onboarding) → Task 10 (wizard proširen template fazom, oba ulaza zadržana).
- §2.14 (template usklađenost) → Task 10.
- §2.15 (lokacije) → Task 7.
- §2.16 (Minor #6) → Task 11.
- Docs → Task 12.

**Napomena za Task 9 (najveći):** unifikacija poruka grešaka je rasprostranjen posao; ako single task premaši praktičan obim, kontroler može razbiti na podtask-ove po kategorijama (usluge+zaposleni / raspored+izuzeci / uvoz+klijenti+blacklist / profil+promo+report+setup). Redosled zavisi: svaki podtask commit-uje zasebno.

**Ordering:** Task 8 (opisi) pre Task 9 (greške) — opisi su u registru, greške u handler-ima; Task 4 zavisi od Task 1/2/3 (čist registar); Task 6 zavisi od Task 4 (ulaz u podmeni).
