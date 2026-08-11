# Radnički deo child bota Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Radnički meni 2×2 sa 🧑‍🔧 Moj profil, izlazna dugmad na svim radničkim prikazima, termini grupisani po danu, i puni profil radnika sa skrivenom mogućnošću izmene.

**Architecture:** (1) Proširiti `MENU_LAYOUT["employee"]` na 2×2 i dodati `my_profile` rute. (2) Popraviti `sub:close` da radi za sve role (trenutno je owner-only — blokira izlaz na radničkim prikazima). (3) Dodati `show_employee_profile` + grupisanje termina u `guidance_employee_view.py`. (4) Skrivena izmena profila kroz `EDIT_PROFILE_ENABLED` flag (default False).

**Tech Stack:** Python 3.12, python-telegram-bot (ReplyKeyboard/InlineKeyboard), SQLAlchemy (async), pytest, ruff.

**Povezani dokumenti:** [2026-08-11-employee-child-bot-design.md](../specs/2026-08-11-employee-child-bot-design.md) (spec), [2026-08-10-button-redesign-design.md](../specs/2026-08-10-button-redesign-design.md) (emoji/izlaz konvencija).

## Global Constraints

- Emoji prefiks na svim dugmićima; etikete sr + en (spec §Emoji konvencija iz button-redesign).
- Izlaz: InlineKeyboard podmeniji uvek imaju "❌ Zatvori" (`sub:close`); ReplyKeyboard glavni meni trajan (spec §ReplyKeyboard vs InlineKeyboard).
- `sub:close` mora raditi za SVE role (employee/owner/client) — trenutno je owner-only, Task 1 to popravlja.
- Grupisanje termina: "📅 Danas", "📅 Sutra", pa "🗓 dd.mm.yyyy" (spec §3).
- Profil prikazuje: ime, usluge, raspored, Telegram ID; vlasnik-radnik oznaka; skrivena izmena `EDIT_PROFILE_ENABLED` default `False` (spec §4).
- Kućna pravila: bez komentara; `src/*.py` ≤ 400 linija; coverage ≥ 90% (`--cov-fail-under=90`); ceo suite `python -m pytest -q` zelen; `ruff check src/ tests/` čist; korisnički vidljive poruke srpski; commit-i nepotpisani.

---

### Task 1: `sub:close` radi za sve role (preduzlov za izlaz)

**Files:**
- Modify: `src/bot/child/handlers.py` (`handle_owner_submenu_callback` — close grana)
- Test: `tests/unit/test_menu.py`

**Interfaces:**
- Consumes: postojeći `handle_owner_submenu_callback` (pattern `^sub:`).
- Produces: `sub:close` callback izvršava "Meni zatvoren." za SVE role; owner podmeni grane (`sub:back`, `sub:<section>`) ostaju owner-only.

- [ ] **Step 1: Write the failing test**

```python
async def test_sub_close_works_for_employee():
    from src.bot.child.handlers import handle_owner_submenu_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:close"
    context = MagicMock()
    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")):
        await handle_owner_submenu_callback(update, context)
    text = q.edit_message_text.call_args[0][0]
    assert "Meni zatvoren" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "sub_close_works_for_employee" -v`
Expected: FAIL — trenutno se odbija sa "Nedovoljne privilegije." (role check na vrhu).

- [ ] **Step 3: Restructure `handle_owner_submenu_callback`**

Trenutno funkcija počinje sa `if await resolve_role(...) != "owner": answer("Nedovoljne privilegije."); return`, što blokira i `sub:close`. Promeni da se role check primenjuje SAMO na owner-specific grane:

```python
async def handle_owner_submenu_callback(update, context):
    query = update.callback_query
    data = query.data
    is_owner = await resolve_role(update, context) == "owner"

    if data == "sub:close":
        await query.answer()
        await query.edit_message_text("Meni zatvoren.")
        return

    if not is_owner:
        await query.answer("Nedovoljne privilegije.")
        return

    await query.answer()
    section = data.split(":", 1)[1]
    if section.startswith("back"):
        origin = section.split(":", 1)[1] if ":" in section else "podesavanja"
        kb = _termini_keyboard() if origin == "termini" else _owner_podesavanja_keyboard()
        title = "📅 Termini:" if origin == "termini" else "⚙️ Podešavanja:"
        await query.edit_message_text(title, reply_markup=kb)
        return
    kb = _owner_command_keyboard(section)
    if kb is None:
        await query.edit_message_text("Nema komandi u ovoj sekciji.")
        return
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    await query.edit_message_text(f"{title}:", reply_markup=kb)
```

Napomena: sačuvaj postojeće ponašanje owner grana tačno kao što je bilo (back/close/section) — samo premesti `sub:close` pre role check-a. Pogledaj trenutnu funkciju i zadrži njene postojeće owner grane netaknute.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -k "close or submenu or back" -q`
Expected: PASS (uključujući postojeće testove `test_sub_close_edits_closed_message`, `test_non_owner_callback_does_not_edit_message` — proveri da `test_non_owner_callback_does_not_edit_message` i dalje prolazi, jer koristi `sub:zaposleni` ne `sub:close`).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q` (expected green), `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/handlers.py tests/unit/test_menu.py
git commit -m "fix: sub:close radi za sve role (izlaz iz radnickih prikaza)"
```

---

### Task 2: Radnički meni 2×2 + `my_profile` ruta

**Files:**
- Modify: `src/commands/spec_data.py` (`MENU_LAYOUT["employee"]`, `MENU_LABELS`)
- Modify: `src/bot/child/handlers.py` (`on_menu_text` — ruta `my_profile`)
- Test: `tests/unit/test_menu.py`

**Interfaces:**
- Consumes: `MENU_LABELS`/`MENU_LAYOUT` strukturu, `_menu_action` (automatski mapira label → key).
- Produces: `MENU_LAYOUT["employee"] = [["my_schedule", "my_appts"], ["my_services", "my_profile"]]`; `my_profile` label sr/en; ruta `my_profile` → `show_employee_profile` (Task 3); `MENU_LABELS["my_profile"]`.

- [ ] **Step 1: Write the failing test**

```python
def test_employee_menu_layout_is_2x2():
    from src.commands.spec_data import MENU_LAYOUT, MENU_LABELS

    assert MENU_LAYOUT["employee"] == [
        ["my_schedule", "my_appts"],
        ["my_services", "my_profile"],
    ]
    assert "my_profile" in MENU_LABELS["sr"]
    assert "my_profile" in MENU_LABELS["en"]


async def test_routes_my_profile():
    from src.bot.child.handlers import on_menu_text
    from unittest.mock import AsyncMock, MagicMock, patch

    update = MagicMock()
    update.message.text = "🧑‍🔧 Moj profil"
    context = MagicMock()
    with patch("src.bot.child.show_employee_profile", new=AsyncMock()) as mock:
        await on_menu_text(update, context)
    mock.assert_awaited_once_with(update, context)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "employee_menu_layout or routes_my_profile" -v`
Expected: FAIL — `my_profile` nije u layout; ruta ne postoji.

- [ ] **Step 3: Update `spec_data.py`**

```python
MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["termini", "usluge"], ["izvestaji", "podesavanja"]],
    "employee": [["my_schedule", "my_appts"], ["my_services", "my_profile"]],
    "client": [["services", "book", "cancel_apt"]],
}
```

U `MENU_LABELS["sr"]` dodaj `"my_profile": "🧑‍🔧 Moj profil"`, a u `["en"]` `"my_profile": "🧑‍🔧 My profile"`.

- [ ] **Step 4: Update `on_menu_text` u `handlers.py`**

U `on_menu_text`, pored postojećih `my_schedule`/`my_services` grana, dodaj:

```python
    elif action == "my_profile":
        await _child.show_employee_profile(update, context)
```

(ili `show_employee_profile` ako je direktno importovano — prati postojeći pattern za `my_schedule`.)

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -k "employee_menu_layout or routes_my_profile" -q`
Expected: PASS (napomena: `test_routes_my_profile` će FAIL na import `show_employee_profile` dok Task 3 ne doda funkciju — ovaj test se može prebaciti u Task 3; u Task 2 samo potvrdi layout test prolazi, a ruta test je TDD za Task 3).

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/commands/spec_data.py src/bot/child/handlers.py tests/unit/test_menu.py
git commit -m "feat: radnicki meni 2x2 sa Moj profil stavkom"
```

---

### Task 3: `show_employee_profile` — puni profil + skrivena izmena

**Files:**
- Modify: `src/handlers/guidance_employee_view.py` (`show_employee_profile`)
- Modify: `src/bot/child/ui_labels.py` (ako treba `my_profile` ključ — proveri da li već postoji)
- Test: `tests/unit/test_employee_view.py`

**Interfaces:**
- Consumes: `_resolve_worker_identity(update, context, session) -> _WorkerIdentity | None` (postoji), `EmployeeService`, `EmployeeSchedule`, `Service` modele, `BUTTON_LABELS["close"]`.
- Produces: `show_employee_profile(update, context) -> None` — prikazuje profil radnika sa `sub:close` izlazom; `EDIT_PROFILE_ENABLED` flag (module-level konstanta, default `False`); kad je `True`, dodaje "✏️ Izmeni profil" dugme (callback `edit_profile` placeholder — handler se registruje u Task 4 ili ostaje no-op).

- [ ] **Step 1: Write the failing test**

```python
async def test_employee_profile_shows_full_info():
    from src.handlers.guidance_employee_view import show_employee_profile
    from unittest.mock import AsyncMock, MagicMock, patch

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock()}

    session = AsyncMock()
    session.__aenter__.return_value = session
    worker = MagicMock()
    worker.id = 5
    worker.name = "Ana"
    worker.is_owner_as_worker = False
    session.execute = AsyncMock()

    def _side(stmt):
        res = MagicMock()
        if "EmployeeService" in str(stmt) or "from services" in str(stmt):
            res.scalars.return_value.all.return_value = [
                MagicMock(name="Šišanje", duration_minutes=30),
                MagicMock(name="Brada", duration_minutes=15),
            ]
        elif "EmployeeSchedule" in str(stmt):
            res.scalars.return_value.all.return_value = []
        else:
            res.scalars.return_value.all.return_value = []
        return res

    session.execute = AsyncMock(side_effect=_side)
    sm = MagicMock(return_value=session)
    context.bot_data["_sessionmaker"] = sm

    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=worker),
    ):
        await show_employee_profile(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "Ana" in text
    assert "Telegram ID" in text
    assert "Šišanje" in text
    kwargs = update.message.reply_text.call_args[1]
    assert "sub:close" in str(kwargs["reply_markup"])
```

Prilagodi mock prema stvarnoj strukturi upita (pogledaj kako `show_employee_services`/`show_employee_schedule` rade upite i prati isti pattern).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_employee_view.py -k "profile_shows_full_info" -v`
Expected: FAIL — `show_employee_profile` ne postoji.

- [ ] **Step 3: Implement `show_employee_profile`**

U `guidance_employee_view.py`:

```python
EDIT_PROFILE_ENABLED = False


def _close_markup():
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from src.bot.child.ui_labels import BUTTON_LABELS

    buttons = [[InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data="sub:close")]]
    if EDIT_PROFILE_ENABLED:
        buttons.insert(0, [InlineKeyboardButton("✏️ Izmeni profil", callback_data="edit_profile")])
    return InlineKeyboardMarkup(buttons)


async def show_employee_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        worker = await _resolve_worker_identity(update, context, session)
        if not worker:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        lines = [f"🧑‍🔧 Profil: {worker.name}", ""]
        if worker.is_owner_as_worker:
            lines.append("👑 Vlasnik (radnički mod)")
        lines.append(f"👤 Telegram ID: {update.effective_user.id}")
        lines.append("")
        # usluge
        if worker.is_owner_as_worker:
            result = await session.execute(
                select(Service)
                .where(Service.owner_id == worker.id, Service.is_active)
                .order_by(Service.name)
            )
        else:
            result = await session.execute(
                select(Service)
                .join(EmployeeService, EmployeeService.service_id == Service.id)
                .where(EmployeeService.employee_id == worker.id, Service.is_active)
                .order_by(Service.name)
            )
        services = result.scalars().all()
        lines.append("🛠 Usluge:")
        if services:
            for s in services:
                lines.append(f"  • {s.name} — {s.duration_minutes}min")
        else:
            lines.append("  (nema definisanih usluga)")
        lines.append("")
        # raspored
        if worker.is_owner_as_worker:
            entries = []
        else:
            rows = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == worker.id)
            )
            entries = rows.scalars().all()
        lines.append("🗓 Raspored:")
        if entries:
            for e in entries:
                day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
                s = e.start_time.strftime("%H:%M") if hasattr(e.start_time, "strftime") else str(e.start_time)
                es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
                lines.append(f"  {day_name}: {s} — {es}")
        else:
            lines.append("  (koristi se globalni raspored)")
    await update.message.reply_text("\n".join(lines), reply_markup=_close_markup())
```

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_employee_view.py -k "profile" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance_employee_view.py tests/unit/test_employee_view.py
git commit -m "feat: Moj profil - puni prikaz + skrivena izmena (EDIT_PROFILE_ENABLED)"
```

---

### Task 4: Izlazna dugmad na postojećim radničkim prikazima

**Files:**
- Modify: `src/handlers/guidance_employee_view.py` (`show_employee_schedule`, `show_employee_appointments`, `show_employee_services`)
- Test: `tests/unit/test_guidance.py`, `tests/unit/test_employee_view.py`

**Interfaces:**
- Consumes: `_close_markup()` iz Task 3.
- Produces: sva tri radnička prikaza vraćaju `reply_markup=_close_markup()` (❌ Zatvori dugme).

- [ ] **Step 1: Write the failing test**

```python
async def test_employee_schedule_has_close_button():
    from src.handlers.guidance_employee_view import show_employee_schedule
    from unittest.mock import AsyncMock, MagicMock, patch

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock()}
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=MagicMock())
    context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
    worker = MagicMock()
    worker.id = 5
    worker.name = "Ana"
    worker.is_owner_as_worker = False
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=worker),
    ):
        await show_employee_schedule(update, context)
    kwargs = update.message.reply_text.call_args[1]
    assert "sub:close" in str(kwargs["reply_markup"])
```

Prilagodi prema stvarnoj strukturi (worker sa is_owner_as_worker=False i prazan raspored → "koristi se globalni"; test assertuje da reply ima Zatvori markup).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_guidance.py -k "schedule_has_close" -v`
Expected: FAIL — prikazi nemaju reply_markup.

- [ ] **Step 3: Dodaj `_close_markup()` na sva tri prikaza**

U `show_employee_schedule`, `show_employee_appointments`, `show_employee_services` — svaki `reply_text`/`_reply(...)` poziv koji šalje sadržaj dobija `reply_markup=_close_markup()`. Napomena: `show_employee_services` koristi `_reply()` helper koji radi i za callback i za message — dodaj markup u oba slučaja.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_guidance.py -k "schedule" tests/unit/test_employee_view.py -q`
Expected: PASS (ažuriraj postojeće testove ako assert-uju `reply_text.assert_awaited_once_with(text)` bez kwargs — dodaj `reply_markup=`).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance_employee_view.py tests/unit/test_guidance.py tests/unit/test_employee_view.py
git commit -m "feat: izlazna dugmad na radnickim prikazima"
```

---

### Task 5: Termini grupisani po danu

**Files:**
- Modify: `src/handlers/guidance_employee_view.py` (`show_employee_appointments`)
- Test: `tests/unit/test_guidance.py`

**Interfaces:**
- Consumes: `show_employee_appointments` (postoji), `Appointment` model.
- Produces: termini grupisani: "📅 Danas", "📅 Sutra", "🗓 dd.mm.yyyy".

- [ ] **Step 1: Write the failing test**

```python
async def test_employee_appointments_grouped_by_day():
    from datetime import date, time, timedelta
    from src.handlers.guidance_employee_view import show_employee_appointments
    from unittest.mock import AsyncMock, MagicMock, patch

    today = date.today()
    tomorrow = today + timedelta(days=1)
    later = today + timedelta(days=5)

    def _apt(d, start, name):
        a = MagicMock()
        a.appointment_date = d
        a.start_time = start
        a.client_name = name
        return a

    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = [
        _apt(today, time(10, 0), "Marko"),
        _apt(tomorrow, time(9, 0), "Ana"),
        _apt(later, time(11, 0), "Pera"),
    ]
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": sm}
    worker = MagicMock()
    worker.id = 5
    worker.is_owner_as_worker = False
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=worker),
    ):
        await show_employee_appointments(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "Danas" in text
    assert "Sutra" in text
    assert "Marko" in text and "Ana" in text and "Pera" in text
    assert text.index("Danas") < text.index("Sutra") < text.index(later.strftime("%d.%m.%Y"))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_guidance.py -k "appointments_grouped_by_day" -v`
Expected: FAIL — trenutno je ravna lista bez grupa.

- [ ] **Step 3: Implement grupisanje**

U `show_employee_appointments`, nakon što dobiješ `apts` (sortirane po datumu/vremenu — već postoji ORDER BY), grupiši:

```python
    if not apts:
        await update.message.reply_text("Nemate predstojećih termina.", reply_markup=_close_markup())
        return
    today = date.today()
    lines = ["📅 Vaši termini:", ""]
    current_label = None
    for a in apts:
        if a.appointment_date == today:
            label = "📅 Danas"
        elif a.appointment_date == today + timedelta(days=1):
            label = "📅 Sutra"
        else:
            label = f"🗓 {a.appointment_date.strftime('%d.%m.%Y')}"
        if label != current_label:
            lines.append(label + " (" + a.appointment_date.strftime("%d.%m.%Y") + "):")
            current_label = label
        lines.append(f"  • {a.start_time.strftime('%H:%M')} — {a.client_name}")
    await update.message.reply_text("\n".join(lines), reply_markup=_close_markup())
```

Napomena: izostavi " (dd.mm.yyyy)" za Danas/Sutra ako je redundantno — ali zadrži konzistentnost. Prati spec primer: Danas (11.08.2026):, Sutra (12.08.2026):, 15.08.2026:.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_guidance.py -k "appointments_grouped" -q`
Expected: PASS (ažuriraj postojeće testove koji assert-uju stari format ako treba).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance_employee_view.py tests/unit/test_guidance.py
git commit -m "feat: termini grupisan po danu (Danas/Sutra/datum)"
```

---

### Task 6: Dokumentacija + finalna verifikacija

**Files:**
- Modify: `docs/superpowers/specs/2026-08-11-employee-child-bot-design.md` (status → REALIZOVANO)
- Modify: `docs/vlasnik-komande.md` (ako je potrebno — proveri da li treba radnički meni opis)
- Test: ceo suite + kućni red

**Interfaces:**
- Consumes: sve prethodne taskove.
- Produces: spec označen realizovan; dokumentacija sinhronizovana; kućni red PASS.

- [ ] **Step 1: Ažuriraj dizajn spec status**

U `docs/superpowers/specs/2026-08-11-employee-child-bot-design.md` promeni `Status: DIZAJN` → `Status: REALIZOVANO`.

- [ ] **Step 2: Ažuriraj docs ako je potrebno**

Proveri `docs/vlasnik-komande.md` §1.2 (Meni zaposlenog) — dodaj 🧑‍🔧 Moj profil ako nije; proveri da li treba pomenuti radničke prikaze sa izlazom. `python scripts/verify_commands.py` mora proći.

- [ ] **Step 3: Finalna verifikacija**

Run: `python -m pytest -q` (green), `ruff check src/ tests/`, `bash scripts/check_house_rules.sh` (PASS 7/0), `python scripts/verify_commands.py` (OK).

- [ ] **Step 4: Commit**

```bash
git add docs/
git commit -m "docs: radnicki deo child bota realizovan"
```

---

## Self-Review

**Spec coverage:**
- §1 (meni 2×2) → Task 2.
- §2 (izlazna dugmad) → Task 1 (sub:close za sve role) + Task 4 (markup na prikazima).
- §3 (termini grupisan) → Task 5.
- §4 (profil + skrivena izmena) → Task 3.
- §5 (fajlovi) → raspoređeno kroz Task 1-5.
- §Testiranje → svaki task ima testove; §Kućna pravila → globalne.
- §Van opsega → nije u planu.

**Redosled:** Task 1 (sub:close fix) mora biti PRVI — bez njega izlazna dugmad na radničkim prikazima (Task 4) ne bi radila. Task 2/3 (meni + profil) su nezavisni; Task 5 (grupisanje) može paralelno sa Task 3/4.

**Type consistency:** `_close_markup()` (Task 3) koristi se u Task 4 i Task 5; `EDIT_PROFILE_ENABLED` (Task 3) u Task 3; `my_profile` label (Task 2) → `show_employee_profile` (Task 3). Svi konzistentni.

**Napomene za implementera:**
- `_resolve_worker_identity` vraća `_WorkerIdentity` dataclass sa poljima `id`, `name`, `is_owner_as_worker`.
- `DAY_NAMES_REVERSE` postoji u `guidance_employee_view.py` (mapa 0-6 → "pon"-"ned").
- Ako test za `routes_my_profile` (Task 2) padne jer `show_employee_profile` ne postoji još, premesti ga u Task 3.
