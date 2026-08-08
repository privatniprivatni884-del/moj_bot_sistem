# Centralni registar komandi i i18n — Implementacioni plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ujednačiti imena svih komandi (child + godfather) po konvenciji `glagol_imenica` i omogućiti prepoznavanje komandi na više jezika kroz centralni registar komandi (C2 + C5).

**Architecture:** Novi paket `src/commands/` je jedini izvor istine: `CommandSpec`-ovi definišu kanon-ID, imena po jeziku, alias-e, owner gate i kategorije. `wiring.py` registruje `CommandHandler`-e za sva imena/alias-e i automatski omota `require_owner` za vlasničke komande. `/help`, meni i `/jezik` se generišu iz registra. Nepoznata komanda dobija lokalizovanu poruku u zasebnoj handler grupi.

**Tech Stack:** Python 3.12, python-telegram-bot (v21+, `Application`, `CommandHandler`, `ConversationHandler`, `filters`), SQLAlchemy (postojeći `DBPersistence`), pytest, ruff.

## Global Constraints

- **Pokrivenost ≥ 90%** (`--cov-fail-under=90`), ceo suite zelen pre svakog commit-a: `python -m pytest -q`.
- **`src/*.py` max 400 linija** — `spec_data` se deli na više fajlova.
- **ruff čisto:** `ruff check src/ tests/`.
- Kućni red: `scripts/check_house_rules.sh` 7/7 pre merge-a; code review pre merge-a.
- **Bez komentara** u kodu osim ako se traže; korisnički vidljive poruke srpski (potvrde).
- `@require_owner` se **ne dodaje** na funkcije; gate ide preko registra.
- Stara imena komandi = skriveni aliasi (rade, nisu u `/help`).
- **Interfaces se moraju držati tačno** — kasniji task-ovi zavise od imena tipova ispod.
- Svaki commit nepotpisan (GPG ključ ne postoji — očekivano, kao istorija).

---

### Task 1: `src/commands/` jezgro — registry, languages, spec_data, wiring + testovi

**Files:**
- Create: `src/commands/__init__.py`
- Create: `src/commands/languages.py`
- Create: `src/commands/registry.py`
- Create: `src/commands/spec_data.py`
- Create: `src/commands/spec_data_child.py`
- Create: `src/commands/spec_data_godfather.py`
- Create: `src/commands/wiring.py`
- Create: `tests/unit/test_command_registry.py`
- Create: `tests/unit/test_command_wiring.py`
- Create: `tests/unit/test_language.py`

**Interfaces:**
- Produces (kasniji task-ovi koriste OVOČNO ovo):
  - `src.commands.languages`: `SUPPORTED_LANGUAGES: list[str] = ["sr", "en"]`, `DEFAULT_LANGUAGE = "sr"`, `get_user_language(context) -> str`, `cmd_language(update, context)`.
  - `src.commands.registry`: `CommandSpec` dataclass, `registry: CommandRegistry` singleton. Metode: `get(id) -> CommandSpec`, `for_bot(bot) -> list[CommandSpec]`, `names(id) -> list[str]`, `lookup(command: str) -> CommandSpec | None`, `help_text(lang: str, is_owner: bool) -> str`, `build_menu(lang: str, role: str) -> list[list[str]]`.
  - `src.commands.wiring`: `register_commands(application, bot: str) -> None`, `register_unknown_command(application) -> None`.
  - `src.commands.spec_data`: `COMMANDS: list[CommandSpec]` (child + godfather).
- Consumes: postojeće callback funkcije iz handler modula (importuju se u spec_data) i postojeći `require_owner` iz `src.decorators.owner_check`.

- [ ] **Step 1: Write the failing tests** — `tests/unit/test_command_registry.py`

```python
from src.commands.registry import registry
from src.commands.spec_data import COMMANDS


def test_unique_ids():
    ids = [s.id for s in COMMANDS]
    assert len(ids) == len(set(ids))


def test_all_commands_have_sr_and_en():
    for s in COMMANDS:
        assert "sr" in s.names and "en" in s.names, s.id


def test_lookup_by_name_and_language():
    spec = registry.lookup("dodaj_uslugu")
    assert spec is not None and spec.id == "add_service"
    assert registry.lookup("add_service").id == "add_service"


def test_lookup_by_legacy_alias():
    assert registry.lookup("dodaj_usluga").id == "add_service"


def test_lookup_unknown_returns_none():
    assert registry.lookup("ne_postojim") is None


def test_names_includes_all_forms():
    names = registry.names("help")
    assert {"pomoc", "help"} <= set(names)


def test_help_text_filters_owner_and_hidden():
    client_help = registry.help_text("sr", is_owner=False)
    owner_help = registry.help_text("sr", is_owner=True)
    assert "/dodaj_uslugu" in owner_help
    assert "/dodaj_uslugu" not in client_help
    assert "otkazi" in client_help or "pomoc" in client_help


def test_menu_built_per_role():
    menu = registry.build_menu("sr", "client")
    assert isinstance(menu, list)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_command_registry.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.commands'`

- [ ] **Step 3: Write minimal implementation**

`src/commands/languages.py`:
```python
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

SUPPORTED_LANGUAGES: list[str] = ["sr", "en"]
DEFAULT_LANGUAGE = "sr"

_LANG_NAMES = {"sr": "srpski", "en": "engleski"}


def get_user_language(context: ContextTypes.DEFAULT_TYPE) -> str:
    ud = context.user_data or {}
    lang = ud.get("lang")
    return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = (context.args or [])
    if not args:
        available = ", ".join(f"{c} ({_LANG_NAMES[c]})" for c in SUPPORTED_LANGUAGES)
        await update.message.reply_text(f"Aktivni jezici: {available}")
        return
    lang = args[0].lower()
    if lang not in SUPPORTED_LANGUAGES:
        available = ", ".join(SUPPORTED_LANGUAGES)
        await update.message.reply_text(f"Nepoznat jezik. Podržani: {available}")
        return
    context.user_data["lang"] = lang
    await update.message.reply_text(f"Jezik promenjen na: {_LANG_NAMES[lang]}.")
```

`src/commands/registry.py`:
```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from src.commands.languages import SUPPORTED_LANGUAGES


@dataclass
class CommandSpec:
    id: str
    bot: str
    handler: Callable
    names: dict[str, str]
    aliases: list[str] = field(default_factory=list)
    owner_only: bool = False
    category: str = "sistem"
    help: dict[str, str] = field(default_factory=dict)
    hidden: bool = False


class CommandRegistry:
    def __init__(self, specs: list[CommandSpec]) -> None:
        self._specs = specs
        self._by_id = {s.id: s for s in specs}
        self._inverse: dict[str, str] = {}
        for s in specs:
            for lang in SUPPORTED_LANGUAGES:
                self._inverse.setdefault(s.names[lang], s.id)
            for alias in s.aliases:
                self._inverse.setdefault(alias, s.id)

    def get(self, cid: str) -> CommandSpec | None:
        return self._by_id.get(cid)

    def for_bot(self, bot: str) -> list[CommandSpec]:
        return [s for s in self._specs if s.bot in (bot, "both")]

    def names(self, cid: str) -> list[str]:
        s = self._by_id[cid]
        return [s.names[lang] for lang in SUPPORTED_LANGUAGES] + s.aliases

    def lookup(self, command: str) -> CommandSpec | None:
        cid = self._inverse.get(command)
        return self._by_id.get(cid) if cid else None

    def help_text(self, lang: str, is_owner: bool) -> str:
        lines = ["Dostupne komande:"]
        for s in self._specs:
            if s.hidden:
                continue
            if s.owner_only and not is_owner:
                continue
            desc = s.help.get(lang) or ""
            lines.append(f"/{s.names.get(lang, s.names['sr'])} — {desc}")
        return "\n".join(lines)

    def build_menu(self, lang: str, role: str) -> list[list[str]]:
        from src.commands.spec_data import MENU_LABELS, MENU_LAYOUT

        layout = MENU_LAYOUT.get(role, [])
        return [
            [MENU_LABELS[lang].get(a, a) for a in row]
            for row in layout
        ]
```

`src/commands/spec_data_godfather.py` (svaka komanda kao CommandSpec; handler je postojeći callback):
```python
from __future__ import annotations

from src.commands.registry import CommandSpec
from src.godfather.telegram.handlers import (
    cmd_alert, cmd_analytics, cmd_dashboard, cmd_father, cmd_reports,
    cmd_start, cmd_template, cmd_templates,
)
from src.godfather.telegram.pagination import cmd_fathers, cmd_features
from src.godfather.telegram.confirm import (
    cmd_cancel, cmd_propagiraj_start, cmd_toggle_father_start,
)

GODFATHER_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="start", bot="godfather", handler=cmd_start,
                names={"sr": "start", "en": "start"}, category="sistem",
                help={"sr": "Pokretanje bota", "en": "Start the bot"}),
    CommandSpec(id="dashboard", bot="godfather", handler=cmd_dashboard,
                names={"sr": "pregled", "en": "dashboard"}, category="botovi",
                help={"sr": "Glavni pregled", "en": "Main overview"}),
    CommandSpec(id="fathers", bot="godfather", handler=cmd_fathers,
                names={"sr": "lista_botova", "en": "fathers"}, category="botovi",
                help={"sr": "Lista child botova", "en": "List child bots"}),
    CommandSpec(id="father", bot="godfather", handler=cmd_father,
                names={"sr": "izaberi_bota", "en": "father"}, category="botovi",
                help={"sr": "Izbor aktivnog bota", "en": "Select active bot"}),
    CommandSpec(id="reports", bot="godfather", handler=cmd_reports,
                names={"sr": "izvestaji", "en": "reports"}, category="izvestaji",
                help={"sr": "Izveštaji", "en": "Reports"}),
    CommandSpec(id="analytics", bot="godfather", handler=cmd_analytics,
                names={"sr": "analitika", "en": "analytics"}, category="izvestaji",
                help={"sr": "Analitika", "en": "Analytics"}),
    CommandSpec(id="features", bot="godfather", handler=cmd_features,
                names={"sr": "funkcije", "en": "features"}, category="botovi",
                help={"sr": "Funkcije botova", "en": "Bot features"}),
    CommandSpec(id="templates", bot="godfather", handler=cmd_templates,
                names={"sr": "sabloni", "en": "templates"}, category="sistem",
                help={"sr": "Lista šablona", "en": "List templates"}),
    CommandSpec(id="template", bot="godfather", handler=cmd_template,
                names={"sr": "sablon", "en": "template"}, category="sistem",
                help={"sr": "Šablon", "en": "Template"}),
    CommandSpec(id="alert", bot="godfather", handler=cmd_alert,
                names={"sr": "upozorenje", "en": "alert"}, category="sistem",
                help={"sr": "Pošalji upozorenje", "en": "Send alert"}),
    CommandSpec(id="toggle_father", bot="godfather", handler=cmd_toggle_father_start,
                names={"sr": "promeni_rezim", "en": "toggle_father"},
                aliases=["toggle_father"], category="sistem",
                help={"sr": "Promena režima", "en": "Toggle father mode"}),
    CommandSpec(id="propagate", bot="godfather", handler=cmd_propagiraj_start,
                names={"sr": "propagiraj", "en": "propagate"},
                aliases=["propagiraj"], category="sistem",
                help={"sr": "Propagacija konfiguracije", "en": "Propagate config"}),
    CommandSpec(id="cancel", bot="godfather", handler=cmd_cancel,
                names={"sr": "otkazi", "en": "cancel"}, category="sistem",
                help={"sr": "Otkaži", "en": "Cancel"}, hidden=True),
]
```

`src/commands/spec_data_child.py` — child komande (istom šablonu, potpun spisak u nastavku). **Obavezno sve sledeće** (ID / handler / sr / en / alias / owner / kategorija):

```
start       start                       start / start                       owner=False  sistem
health      health                      health / health                     owner=False  sistem
help        cmd_help                    pomoc / help                        owner=False  sistem
cancel      cmd_cancel                  otkazi / cancel                     owner=False  sistem  hidden=True
language    cmd_language                jezik / language                    owner=False  sistem
online_payment  handle_online_payment_toggle  online_placanje / online_payment  owner=True  sistem
setup       cmd_setup                   podesavanje / setup  alias:[setup]      owner=True  sistem
backup      cmd_backup                  rezervna_kopija / backup alias:[backup] owner=True  sistem
add_service cmd_add_service             dodaj_uslugu / add_service alias:[dodaj_usluga] owner=True usluge
list_services cmd_list_services         lista_usluga / list_services            owner=True usluge
remove_service cmd_remove_service       obrisi_uslugu / remove_service alias:[obrisi_usluga] owner=True usluge
client      cmd_client                  klijent / client                        owner=False klijenti
my_clients  cmd_my_clients              moji_klijenti / my_clients              owner=False klijenti
mark_arrival cmd_mark_arrival           oznaci_dolazak / mark_arrival           owner=False klijenti
client_search cmd_client_search         klijent_pretraga / client_search        owner=False klijenti
unmet_requests _neostvareni_cmd         neostvareni_zahtevi / unmet_requests     owner=False klijenti
block       cmd_block                   blokiraj / block                        owner=True  blacklist
unblock     cmd_unblock                 odblokiraj / unblock                    owner=True  blacklist
list_blocked cmd_list_blocked           lista_blokiranih / list_blocked         owner=True  blacklist
add_employee cmd_add_employee           dodaj_zaposlenog / add_employee         owner=True  zaposleni
remove_employee cmd_remove_employee     ukloni_zaposlenog / remove_employee     owner=True  zaposleni
list_employees cmd_list_employees       lista_zaposlenih / list_employees       owner=True  zaposleni
add_employee_service cmd_add_employee_service  dodaj_uslugu_zaposlenom / add_employee_service  owner=True zaposleni
link_services cmd_link_services         povezi_usluge / link_services           owner=True  zaposleni
employee_schedule cmd_employee_schedule raspored_zaposlenog / employee_schedule owner=True  raspored
working_day  cmd_working_day            radni_dan / working_day                 owner=True  raspored
non_working_day cmd_non_working_day     neradni_dan / non_working_day           owner=True  raspored
non_working_period cmd_non_working_period neradni_period / non_working_period   owner=True  raspored
modify_day   cmd_modify_day             izmeni_dan / modify_day                 owner=True  raspored
schedule_override cmd_list_overrides    raspored_override / schedule_override   owner=True  raspored
delete_override cmd_delete_override     obrisi_izuzetak / delete_override       owner=True  raspored
promotion    cmd_promotion              promocija / promotion                   owner=True  promo
remove_promotion cmd_remove_promotion   obrisi_promociju / remove_promotion     owner=True  promo
notify_clients cmd_notify_clients       obavesti_klijente / notify_clients      owner=True  promo
profile      cmd_profile_load           profil / profile                        owner=False profil
profile_completeness cmd_profile_completeness popunjenost_profila / profile_completeness alias:[popunjenost] owner=False profil
daily_report cmd_daily_report           dnevni_izvestaj / daily_report           owner=False izvestaji
import       cmd_import                 uvoz / import alias:[import]            owner=True  uvoz
export       cmd_export                 izvoz / export alias:[export]            owner=True  uvoz
import_log   cmd_import_log             uvoz_log / import_log alias:[import_log] owner=True  uvoz
cancel_import cmd_undo_import           ponisti_uvoz / cancel_import alias:[ponisti_import] owner=True uvoz
template_csv cmd_template_csv           sablon_csv / template_csv alias:[template_csv] owner=True uvoz
template_json cmd_template_json         sablon_json / template_json alias:[template_json] owner=True uvoz
import_appointments cmd_import_appointments uvoz_termina / import_appointments alias:[import_termini] owner=True uvoz
import_appointments_log cmd_appointment_import_log uvoz_termina_log / import_appointments_log alias:[import_termini_log] owner=True uvoz
cancel_appointments_import cmd_undo_appointment_import ponisti_uvoz_termina / cancel_appointments_import alias:[ponisti_import_termina] owner=True uvoz
```

Handler importi u `spec_data_child.py` (dodatno `start`/`health` — sistemske, nisu owner):
```python
from src.bot.child.handlers import health, start
from src.handlers.blacklist import cmd_block, cmd_list_blocked, cmd_unblock
from src.handlers.cancel import cmd_cancel
from src.handlers.client_commands import (
    cmd_client, cmd_client_search, cmd_mark_arrival, cmd_my_clients,
)
from src.handlers.employee_services import cmd_add_employee_service, cmd_link_services
from src.handlers.employees import cmd_add_employee, cmd_list_employees, cmd_remove_employee
from src.handlers.guidance import cmd_help
from src.handlers.import_appointments import (
    cmd_appointment_import_log, cmd_import_appointments, cmd_undo_appointment_import,
)
from src.handlers.notify_clients import cmd_notify_clients
from src.handlers.profile_completeness import cmd_profile_completeness
from src.handlers.profile_load import cmd_profile_load
from src.handlers.promotion import cmd_promotion, cmd_remove_promotion
from src.handlers.report import cmd_daily_report
from src.handlers.schedule_override import (
    cmd_non_working_day, cmd_non_working_period, cmd_working_day,
)
from src.handlers.schedule_overrides import cmd_delete_override, cmd_list_overrides, cmd_modify_day
from src.handlers.services import cmd_add_service, cmd_list_services, cmd_remove_service
from src.handlers.unmet_demand import _neostvareni_cmd
from src.handlers.backup_cmd import cmd_backup
from src.handlers.bulk_import import (
    cmd_export, cmd_import, cmd_import_log, cmd_template_csv,
    cmd_template_json, cmd_undo_import,
)
from src.handlers.employee_schedule import cmd_employee_schedule
from src.handlers.guidance_owner import cmd_setup
from src.handlers.online_payment import handle_online_payment_toggle
```
Napomena: `cmd_employee_schedule` trenutno se registruje kroz `MessageHandler(filters.Regex(...))`; u Task 2 postaje CommandHandler — ovde ga samo importujemo.

`src/commands/spec_data.py`:
```python
from __future__ import annotations

from src.commands.registry import CommandRegistry, CommandSpec
from src.commands.spec_data_child import CHILD_COMMANDS
from src.commands.spec_data_godfather import GODFATHER_COMMANDS

COMMANDS: list[CommandSpec] = CHILD_COMMANDS + GODFATHER_COMMANDS

registry: CommandRegistry = CommandRegistry(COMMANDS)

MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "services": "📋 Usluge", "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "owner_services": "🛠 Usluge", "reports": "📊 Izveštaji",
        "settings": "⚙️ Podešavanja", "my_schedule": "🗓 Moj raspored",
        "my_services": "🛠 Moje usluge",
    },
    "en": {
        "services": "📋 Services", "book": "📅 Book appointment",
        "cancel_apt": "❌ Cancel appointment", "my_appts": "📅 My appointments",
        "owner_services": "🛠 Services", "reports": "📊 Reports",
        "settings": "⚙️ Settings", "my_schedule": "🗓 My schedule",
        "my_services": "🛠 My services",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["services", "book", "cancel_apt"], ["my_appts", "owner_services", "reports"], ["settings"]],
    "employee": [["my_schedule", "my_appts"], ["my_services"]],
    "client": [["services", "book", "cancel_apt"]],
}
```

`src/commands/wiring.py`:
```python
from __future__ import annotations

from telegram.ext import CommandHandler, MessageHandler, filters

from src.commands.languages import SUPPORTED_LANGUAGES
from src.commands.spec_data import registry
from src.decorators.owner_check import require_owner


def _mk_handler(spec):
    names = [spec.names[l] for l in SUPPORTED_LANGUAGES] + spec.aliases
    handler = spec.handler
    if spec.owner_only:
        handler = require_owner(handler)
    return CommandHandler(names, handler)


def register_commands(application, bot: str) -> None:
    for spec in registry.for_bot(bot):
        application.add_handler(_mk_handler(spec))


async def cmd_unknown(update, context):
    from src.commands.languages import get_user_language

    lang = get_user_language(context)
    text = {"sr": "Nepoznata komanda. Pogledaj /pomoc.",
            "en": "Unknown command. See /help."}.get(lang, "Nepoznata komanda. Pogledaj /pomoc.")
    await update.message.reply_text(text)


def register_unknown_command(application) -> None:
    application.add_handler(
        MessageHandler(filters.COMMAND, cmd_unknown), group=10
    )
```

`src/commands/__init__.py`:
```python
from src.commands.languages import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, get_user_language
from src.commands.registry import CommandRegistry, CommandSpec
from src.commands.spec_data import COMMANDS, registry
from src.commands.wiring import register_commands, register_unknown_command
```

Napomena: `registry` singleton se kreira u `spec_data.py` (ima `COMMANDS`). `registry.py` ne importuje `spec_data` na nivou modula — `build_menu`/`menu_inverse` uvoze `MENU_LABELS` lenjo (izbegava cirkularni import).

Testovi za language (u `tests/unit/test_language.py`): default je `sr` kad `user_data` nema `lang`; `/jezik en` postavlja; `/jezik fr` javlja grešku. Test `cmd_language` pozivom sa `update.message.text` i `context.args`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/unit/test_command_registry.py tests/unit/test_command_wiring.py tests/unit/test_language.py -v`
Expected: PASS. Zatim ceo suite: `python -m pytest -q` → svi zeleni (postojeći main.py se još nije menjao, tako da ništa ne puca).

- [ ] **Step 5: Commit**

```bash
git add src/commands tests/unit/test_command_registry.py tests/unit/test_command_wiring.py tests/unit/test_language.py
git commit -m "feat: centralni registar komandi i i18n (C2+C5) - jezgro"
```

---

### Task 2: Child `main.py` → `register_commands` + `DBPersistence` + nepoznata komanda

**Files:**
- Modify: `src/bot/child/main.py`
- Modify: `tests/unit/test_verify_commands.py` (ako puca)
- Test: `tests/unit/test_bot_child_main.py` (novi, registracija)

**Interfaces:**
- Consumes: `register_commands`, `register_unknown_command` iz Task 1.
- Produces: `build_app(bot_id)` nastavlja da vraća potpun `Application` sa svim handler-ima.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_bot_child_main.py
from src.bot.child.main import build_app


def test_child_registers_commands_from_registry():
    app = build_app("test")
    commands = app.handlers[0]
    names = set()
    for h in commands:
        if hasattr(h, "commands"):
            names.update(h.commands)
    assert "dodaj_uslugu" in names
    assert "pomoc" in names and "help" in names
    assert "otkazi" in names and "cancel" in names
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_bot_child_main.py -v`
Expected: FAIL — `build_app("test")` ne sadrži `dodaj_uslugu` (još uvek je `dodaj_usluga`).

- [ ] **Step 3: Implement**

U `src/bot/child/main.py`:
1. Ukloni import-e svih `*_handler` konstanti koje više neće biti korišćene direktno (blok_handler, unblock_handler, list_blocked_handler, cancel_handler, add_service_handler, ...). **Zadrži** CallbackQueryHandler-e i MessageHandler-e koji ne idu u registar (npr. `booking_callback_handler`, `handle_payment_choice`, `guidance_text_handler`, `fallback_handler`, `_dispatch_document`, callback-e za kalendar/editing).
2. Zameni sve `app.add_handler(CommandHandler(...))` za komande iz registra sa:
```python
    from src.commands.wiring import register_commands, register_unknown_command
    register_commands(app, "child")
    register_unknown_command(app)
```
Postavi ovo na mestu gde su bile komande (pre CallbackQueryHandler-a koji moraju da presretnu, ako je potrebno).
3. Ukloni stari `CommandHandler("pomoc", cmd_help)` i `CommandHandler("health", ...)`/`CommandHandler("start", ...)` — start/health ostaju kao `_child.start`/`_child.health`; dodaj ih u registar? **Ne** — start i health su sistemske i vezane za `_child`; dodaj ih u `spec_data_child.py` kao `CommandSpec` sa `handler=_child.start`/`_child.health` (task 1 napomena: dodajte ova dva u CHILD_COMMANDS sa bot="child", owner=False, kategorija "sistem"). Time i oni prolaze kroz registar.
4. Prikači persistence u builder (postojeći `DBPersistence` iz `src.persistence`):
```python
    from src.persistence import DBPersistence
    app = (
        Application.builder()
        .token(cfg.bot.token)
        ...
        .persistence(DBPersistence())
        .build()
    )
```
Napomena: `DBPersistence()` konstruktor prima opcioni `db_cfg`; koristi default kao i godfather. Proveri da `.build()` ne zahteva `update_interval`.
5. `MessageHandler(filters.Text(list(_child.MENU_HANDLERS)), _child.on_menu_text)` — zameni statički list sa svim labelama iz `MENU_LABELS` (sr + en), kako bi tekst menija funkcionisao na oba jezika (Task 5 menja generator menija; ovde samo proširi filter).

- [ ] **Step 4: Run tests**

Run: `python -m pytest -q`
Expected: ceo suite zelen. Ako neki test poziva stare nazive i nema alias → dodaj alias u spec (check tabelu imena). Ukoliko `test_verify_commands` puca (dokument vs kod) → samo ga tranzitno uskladi tako što dokument zadrži sve nazive (Task 6 radi finalno čišćenje).

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/main.py tests/unit/test_bot_child_main.py
git commit -m "feat: child bot koristi registar komandi + DBPersistence"
```

---

### Task 3: Godfather → registar (CommandHandler-i + ConversationHandler imena)

**Files:**
- Modify: `src/godfather/telegram/__init__.py`
- Test: `tests/unit/test_godfather_telegram.py` (novi)

**Interfaces:**
- Consumes: `registry.names(cid)` iz Task 1.
- Produces: `register_handlers(application)` i dalje postoji (isti naziv), koristi registar.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_godfather_telegram.py
from src.godfather.telegram import register_handlers
from src.commands.registry import registry


class FakeApp:
    def __init__(self):
        self.handlers = []

    def add_handler(self, h, group=0):
        self.handlers.append(h)


def test_godfather_commands_registered():
    app = FakeApp()
    register_handlers(app)
    names = set()
    for h in app.handlers:
        if hasattr(h, "commands"):
            names.update(h.commands)
    assert "pregled" in names and "dashboard" in names
    assert "lista_botova" in names
    assert "cancel" in names and "otkazi" in names


def test_conversation_entry_points_use_registry_names():
    assert "promeni_rezim" in registry.names("toggle_father")
    assert "propagiraj" in registry.names("propagate")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_godfather_telegram.py -v`
Expected: FAIL — godfather još koristi samo engleska imena (`pregled` ne postoji).

- [ ] **Step 3: Implement**

U `src/godfather/telegram/__init__.py` zameni ručne `CommandHandler` pozive:
```python
from src.commands.registry import registry
from src.commands.wiring import register_commands

def register_handlers(application) -> None:
    register_commands(application, "godfather")
    application.add_handler(
        CallbackQueryHandler(pagination_callback, pattern=r"^(fathers|features):\d+$")
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler(registry.names("toggle_father"), cmd_toggle_father_start)],
            states={CONFIRM_TOGGLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_toggle_father_confirm)]},
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler(registry.names("propagate"), cmd_propagiraj_start)],
            states={CONFIRM_PROPAGATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_propagiraj_confirm)]},
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )
```
Ukloni sada nepotrebne import-e `cmd_alert`... samo one koji se više ne referenciraju direktno (neke su i dalje u ConversationHandler-ima). `registry.names()` vraća listu — `CommandHandler` prihvata `commands` kao listu.

- [ ] **Step 4: Run tests**

Run: `python -m pytest -q`
Expected: ceo suite zelen.

- [ ] **Step 5: Commit**

```bash
git add src/godfather/telegram/__init__.py tests/unit/test_godfather_telegram.py
git commit -m "feat: godfather koristi registar komandi"
```

---

### Task 4: Ukloni `@require_owner` iz handler fajlova

**Files:**
- Modify (svaki gde postoji dekorator): `src/handlers/services.py`, `blacklist.py`, `employees.py`, `employee_services.py`, `client_commands.py` (ako ima), `promotion.py`, `notify_clients.py`, `profile_load.py`, `profile_completeness.py`, `employee_schedule.py`, `schedule_override.py`, `schedule_overrides.py`, `guidance_owner.py`, `bulk_import/__init__.py`, `import_appointments.py`, `unmet_demand.py` (proveriti), `backup_cmd.py`
- Test: postojeći `tests/unit/test_*.py` (autouse fixture `_owner_gate_cfg` ostaje — gate je sada u `wiring` preko istog `require_owner`)

**Interfaces:**
- Consumes: ništa novo; oslanja se na to da `wiring` omota `require_owner` (Task 1/2).
- Produces: handler funkcije postaju čiste (bez dekoratora), što znači da su pozivi u spec_data-u direktno na čiste funkcije.

- [ ] **Step 1: Write a safety test first (red)**

```python
# tests/unit/test_owner_gate_single_source.py
from src.commands.registry import registry


def test_owner_commands_marked_in_registry():
    owner_ids = {s.id for s in registry.for_bot("child") if s.owner_only}
    assert "add_service" in owner_ids
    assert "block" in owner_ids
    assert "import" in owner_ids


def test_client_commands_not_owner():
    assert not registry.get("client").owner_only
    assert not registry.get("help").owner_only
```

- [ ] **Step 2: Run test to verify it fails (pre-edit stanje)**

Run: `python -m pytest tests/unit/test_owner_gate_single_source.py -v`
Expected: FAIL — registar još nema oznake (Task 1 ih mora imati; ako su već tu, ovaj test je već zelen i služi kao guard).

- [ ] **Step 3: Implement**

Za svaki handler fajl iz liste, ukloni `@require_owner` iznad svih `async def cmd_*` funkcija i ukloni `from src.decorators.owner_check import require_owner` import ako više nije korišćen. Ne menjaj telo funkcija. Primer (svaki fajl isti mehanički postupak):

`src/handlers/services.py`:
- ukloni liniju `from src.decorators.owner_check import require_owner`
- ukloni `@require_owner` iznad `cmd_add_service`, `cmd_remove_service`, `cmd_list_services`

**Napomena:** Nakon ovoga, sami handleri više NEMAJU gate. Gate dodaje `wiring.register_commands` kroz `require_owner(spec.handler)` za `owner_only=True`. Testovi koji zovu handler direktno (jedinični) sada ne idu kroz gate — ako neki test zavisi od toga da je handler gated, proveri da li poziva preko aplikacije (wiring) ili direktno; ako direktno, ponašanje ostaje (handler prima update sa ef. korisnikom). Alias-i (npr. `dodaj_usluga`) i dalje rade kroz registar.

- [ ] **Step 4: Run tests**

Run: `python -m pytest -q`
Expected: ceo suite zelen. Ukoliko neki test koristi staro ime preko CommandHandler-a sa stari dekoratorom — sad prolazi kroz novi gate; prilagodi samo ako test očekuje poruku „Samo vlasnik...".

- [ ] **Step 5: Commit**

```bash
git add src/handlers tests/unit/test_owner_gate_single_source.py
git commit -m "refactor: @require_owner iz handlera u registar (wiring)"
```

---

### Task 5: `/jezik`, `/help` iz registra, meni i nepoznata komanda — korisnički deo

**Files:**
- Modify: `src/commands/spec_data.py` (ako treba dodati `language` komandu — već u Task 1)
- Modify: `src/handlers/guidance.py` (`cmd_help` — dodati opciju „Sve komande" koja prikazuje `registry.help_text`)
- Modify: `src/bot/child/handlers.py` (`MENU_HANDLERS`/`on_menu_text` — koristi `registry.build_menu` i `MENU_LABELS`)
- Test: `tests/unit/test_help_i18n.py` (novi), `tests/unit/test_unknown_command.py` (novi)

**Interfaces:**
- Consumes: `registry.help_text`, `registry.build_menu`, `MENU_LABELS`, `get_user_language`, `cmd_language`.
- Produces: `/pomoc` i `/help`; meni lokalizovan; `/jezik`/`/language`; nepoznata komanda odgovara.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_help_i18n.py
import pytest
from src.commands.registry import registry
from src.commands.languages import cmd_language, get_user_language


def test_help_text_localized():
    sr = registry.help_text("sr", is_owner=True)
    en = registry.help_text("en", is_owner=True)
    assert "/dodaj_uslugu" in sr
    assert "/add_service" in en
    assert "/dodaj_uslugu" not in en


@pytest.mark.asyncio
async def test_cmd_language_sets_user_lang(mocker, context):
    context.user_data = {}
    update = mocker.Mock()
    update.message.reply_text = mocker.AsyncMock()
    context.args = ["en"]
    await cmd_language(update, context)
    assert context.user_data["lang"] == "en"
    assert "engleski" in update.message.reply_text.await_args.args[0]


def test_unknown_returns_none_for_garbage():
    assert registry.lookup("nepostojeci_prefiks_xyz") is None
```

```python
# tests/unit/test_unknown_command.py
from src.commands.wiring import cmd_unknown


async def test_unknown_localized_serbian(mocker):
    update = mocker.Mock()
    update.message.reply_text = mocker.AsyncMock()
    context = mocker.Mock()
    context.user_data = {}
    await cmd_unknown(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Nepoznata komanda" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_help_i18n.py tests/unit/test_unknown_command.py -v`
Expected: FAIL — `cmd_language`/`help_text` možda postoje (Task 1), ali `MENU_LABELS`/`build_menu` za role nisu povezani, pa testovi na meniju i cmd_unknown padaju.

- [ ] **Step 3: Implement**

1. `src/handlers/guidance.py` — `cmd_help` ostaje interaktivni meni, ali dodaj opciju `("📋 Sve komande", "help_all")` u sve `HELP_MENUS`; u `handle_help_callback` za `data == "help_all"` prikaži `registry.help_text(lang, is_owner=role=="owner")`. Lokalizuj naslov opcije kroz `MENU_LABELS`.
2. `src/bot/child/handlers.py`:
   - `MENU_HANDLERS` → zamena: `_menu_inverse` mapa labela→action, izgrađena iz `MENU_LABELS` (sr+en). `on_menu_text` koristi `_menu_inverse.get(text)` pa postojeće grananje po action ID-ovima.
   - Keyboard generator: `build_role_keyboard(lang, role)` → `ReplyKeyboardMarkup(registry.build_menu(lang, role))`; pozovi u `start()` i pri promeni jezika (Task 5 korak: posle `cmd_language` pošalji novi keyboard).
   - `cmd_language` u `languages.py`: nakon postavljanja jezika, pošalji odgovarajući `ReplyKeyboardMarkup` na osnovu role (`resolve_role`).
3. `src/commands/registry.py` — `build_menu` već vraća labele; dodaj `menu_inverse(lang=None) -> dict[str,str]`:
```python
    def menu_inverse(self) -> dict[str, str]:
        from src.commands.spec_data import MENU_LABELS
        inv: dict[str, str] = {}
        for labels in MENU_LABELS.values():
            for action, label in labels.items():
                inv.setdefault(label, action)
        return inv
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest -q`
Expected: ceo suite zelen. (Postojeći testovi za meni/`on_menu_text` — proveri da ne koriste hardkodovane srpske labele; ako koriste, prilagodi test na `_menu_inverse`.)

- [ ] **Step 5: Commit**

```bash
git add src/commands src/handlers/guidance.py src/bot/child/handlers.py tests/unit/test_help_i18n.py tests/unit/test_unknown_command.py
git commit -m "feat: /jezik, /help i meni iz registra + nepoznata komanda"
```

---

### Task 6: `verify_commands.py` i docs prebaciti na registar

**Files:**
- Modify: `scripts/verify_commands.py`
- Modify: `docs/vlasnik-komande.md` (ažurirati na nova imena + aliasi)
- Modify: `tests/unit/test_verify_commands.py`

**Interfaces:**
- Consumes: `registry` i `registry.names(id)`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_verify_commands.py (dopuna)
from src.commands.registry import registry


def test_registry_matches_documented_commands():
    import re
    from pathlib import Path
    doc = Path("docs/vlasnik-komande.md").read_text(encoding="utf-8")
    doc_cmds = set(re.findall(r"`/([a-z][a-z0-9_]*)`", doc))
    reg_cmds = {name for s in registry.for_bot("child") for name in registry.names(s.id)}
    missing = reg_cmds - doc_cmds
    assert not missing, f"Nedokumentovane: {sorted(missing)}"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_verify_commands.py -v`
Expected: FAIL — nova imena (npr. `dodaj_uslugu`) nisu u dokumentu.

- [ ] **Step 3: Implement**

1. `scripts/verify_commands.py`: umesto regex ekstrakcije iz koda, izvor postaje `registry` — `extract_code_commands()` vraća `{name for s in registry.for_bot("child") for name in registry.names(s.id)}` (i za godfather ako se proverava). Dokument i dalje čita regex `/(...)`.
2. `docs/vlasnik-komande.md`: zameniti spisak sa tabelom imena (novo `sr` ime + `en` + stari aliasi). Sve komande koje je verify provjeravao moraju biti prisutne (i nova i stara imena, jer aliasi i dalje rade).

- [ ] **Step 4: Run tests**

Run: `python -m pytest -q && python scripts/verify_commands.py`
Expected: oba zelena (`OK: svih N komandi dokumentovano`).

- [ ] **Step 5: Commit**

```bash
git add scripts/verify_commands.py docs/vlasnik-komande.md tests/unit/test_verify_commands.py
git commit -m "docs: verify_commands i dokumentacija na bazi registra"
```

---

### Task 7: Finalna verifikacija i code review

**Files:** nema izmena (samo provera).

- [ ] **Step 1: Ceo suite + pokrivenost**

Run: `python -m pytest -q --cov=src --cov-fail-under=90`
Expected: svi testovi zeleni, pokrivenost ≥ 90%.

- [ ] **Step 2: ruff + kućni red**

Run: `ruff check src/ tests/` → čisto; `scripts/check_house_rules.sh quick` → 7/7 PASS. Proveriti da nijedan fajl u `src/commands/` ne prelazi 400 linija (`spec_data_child.py` najveći — potvrditi).

- [ ] **Step 3: Ukloni stara imena ako ostala negde u src/ (osim kao aliasi u registru)**

Run: `rg -n 'CommandHandler\("dodaj_usluga|CommandHandler\("import"|CommandHandler\("help"' src/` → očekivano nema rezultata (sve ide kroz registar).

- [ ] **Step 4: Code review + merge**

Izvrši `code-review` skill dvosnu proveru (Standards + Spec). Ako nema Critical/Important nalaza → merge na `main`. Health-score gate pre merge-a.

- [ ] **Step 5: Po zahtevu korisnika — pregled „početak → kraj"**

Nakon svake veće izmene (task-ovi 1–6) prikazati kratak diff pregled: šta je bilo (stari naziv/red) → šta je sada (novi naziv/red).

---

## Self-Review

- **Spec pokrivenost:** Task 1 (registar+jezici+wiring), Task 2 (child), Task 3 (godfather), Task 4 (owner gate), Task 5 (jezik/help/meni/nepoznata), Task 6 (verify+docs), Task 7 (verifikacija). Pokriva sve sekcije spec-a.
- **Placeholder-i:** Nema TBD/TODO; sve faze imaju stvarni kod ili tačne mehaničke korake. Tabela imena je puna (iz odobrenog spec-a).
- **Tipovi:** `CommandSpec`, `registry.names()`, `registry.help_text()`, `registry.build_menu()`, `MENU_LABELS`, `MENU_LAYOUT`, `get_user_language`, `cmd_language`, `register_commands`, `register_unknown_command` — dosledno korišćeni u svim task-ovima.
- **Otklonjene nepoznanice tokom pisanja:** DBPersistence nije bila prikačena nijednom botu → Task 2 je prikači. `cmd_employee_schedule` postaje CommandHandler (Task 2/1). `cmd_help` ostaje interaktivni meni + dodaje „Sve komande" iz registra (Task 5).
