# Klijentski deo child bota Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Klijentski meni 3×2 sa 6 stavki, izlazna dugmad, prikaz usluga sa promocijama, i akcije u "Moji termini" — zahtev za izmenu i ponovno zakazivanje.

**Architecture:** (1) Proširiti `MENU_LAYOUT["client"]` na 3×2 i dodati `info`/`language` rute. (2) Novi modul `client_views.py` sa `show_client_info`, `show_my_appointments_view` (sa akcijama) i premeštenim `show_services` (sa promocijama). (3) `edit_request` — klijentski smer postojećeg edit toka. (4) `rebook` — ponovno zakazivanje kroz postojeći booking tok.

**Tech Stack:** Python 3.12, python-telegram-bot, SQLAlchemy (async), pytest, ruff.

**Povezani dokumenti:** [2026-08-11-client-child-bot-design.md](../specs/2026-08-11-client-child-bot-design.md) (spec), [2026-08-10-button-redesign-design.md](../specs/2026-08-10-button-redesign-design.md) (emoji/izlaz konvencija), [2026-08-11-employee-child-bot-design.md](../specs/2026-08-11-employee-child-bot-design.md) (radnički deo, uzor).

## Global Constraints

- Emoji prefiks na svim dugmićima; etikete sr + en (spec §Emoji konvencija iz button-redesign).
- Izlaz: InlineKeyboard podmeniji uvek imaju "❌ Zatvori" — koristi zajednički `close_markup()` iz `src/bot/child/ui_labels.py` (već postoji iz cleanup refaktora). `sub:close` radi za sve role (već popravljeno).
- Klijentski meni 3×2 (spec §1): `[["services", "book"], ["cancel_apt", "my_appts"], ["info", "language"]]`.
- "Moji termini" akcije: `✏️ Izmeni` (zahtev) + `🔄 Zakaži ponovo` pored svakog termina (spec §2, §3, §4).
- Edit tok je trenutno owner-only (`edit_select_handler` proverava owner) — klijentski `edit_request` mora imati poseban ulaz BEZ owner check-a.
- Kućna pravila: bez komentara; `src/*.py` ≤ 400 linija; coverage ≥ 90%; ceo suite `python -m pytest -q` zelen; `ruff check src/ tests/` čist; korisnički vidljive poruke srpski; commit-i nepotpisani.

---

### Task 1: Klijentski meni 3×2 + `info`/`language`/`my_appts` rute

**Files:**
- Modify: `src/commands/spec_data.py` (`MENU_LAYOUT["client"]`, `MENU_LABELS`)
- Modify: `src/bot/child/handlers.py` (`on_menu_text` — rute `info`, `language`, `my_appts`)
- Test: `tests/unit/test_menu.py`

**Interfaces:**
- Consumes: `MENU_LAYOUT`/`MENU_LABELS` strukturu, `_menu_action`, `send_language_keyboard` (postoji u handlers.py), `_child.show_client_info`/`show_my_appointments_view` (Task 2).
- Produces: `MENU_LAYOUT["client"] = [["services", "book"], ["cancel_apt", "my_appts"], ["info", "language"]]`; `MENU_LABELS["info"]`/`["language"]`; rute u `on_menu_text`.

- [ ] **Step 1: Write the failing test**

```python
def test_client_menu_layout_is_3x2():
    from src.commands.spec_data import MENU_LAYOUT, MENU_LABELS

    assert MENU_LAYOUT["client"] == [
        ["services", "book"],
        ["cancel_apt", "my_appts"],
        ["info", "language"],
    ]
    assert "info" in MENU_LABELS["sr"]
    assert "info" in MENU_LABELS["en"]
    assert "language" in MENU_LABELS["sr"]
    assert "language" in MENU_LABELS["en"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_menu.py -k "client_menu_layout" -v`
Expected: FAIL — `info`/`language` nisu u layout.

- [ ] **Step 3: Update `spec_data.py`**

```python
MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["termini", "usluge"], ["izvestaji", "podesavanja"]],
    "employee": [["my_schedule", "my_appts"], ["my_services", "my_profile"]],
    "client": [
        ["services", "book"],
        ["cancel_apt", "my_appts"],
        ["info", "language"],
    ],
}
```

U `MENU_LABELS["sr"]` dodaj `"info": "ℹ️ Info", "language": "🌐 Jezik"`; u `["en"]` dodaj `"info": "ℹ️ Info", "language": "🌐 Language"`.

- [ ] **Step 4: Add routes in `on_menu_text`**

U `src/bot/child/handlers.py`, u `on_menu_text`, dodaj grane (pored postojećih `services`/`book`/`cancel_apt`):

```python
    elif action == "my_appts":
        await _child.show_my_appointments_view(update, context)
    elif action == "info":
        await _child.show_client_info(update, context)
    elif action == "language":
        await send_language_keyboard(update, context)
```

Napomena: postojeća grana `my_appts` u `on_menu_text` (koja rutira prema role) već postoji — ako role == "client" trenutno zove `show_my_appointments` (otkazivanje). Sada klijentski `my_appts` treba da zove `show_my_appointments_view` (pregled sa akcijama). Proveri postojeću logiku i usmeri klijenta na `show_my_appointments_view`, a owner/employee grana neka ostane kako je bila.

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_menu.py -k "client_menu_layout" -q`
Expected: PASS (rute testove koji zavise od `show_my_appointments_view`/`show_client_info` prebaci u Task 2 ako fale — tada će FAIL na nepostojećoj funkciji).

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/commands/spec_data.py src/bot/child/handlers.py tests/unit/test_menu.py
git commit -m "feat: klijentski meni 3x2 sa Info i Jezik stavkom"
```

---

### Task 2: `client_views.py` — Info, Moji termini (sa akcijama), Usluge sa promocijama

**Files:**
- Create: `src/bot/child/client_views.py`
- Modify: `src/bot/child/handlers.py` (`show_services` premestiti + dodati promocije; rute)
- Modify: `src/bot/child/__init__.py` (export novih funkcija)
- Test: `tests/unit/test_client_views.py`

**Interfaces:**
- Consumes: `close_markup()` iz `src/bot/child/ui_labels.py`, `cfg.bot` (services, location, phone, schedule), `_get_active_promotions` iz `src.handlers.promotion`, `Appointment` model, `_child.load_config`.
- Produces:
  - `show_client_info(update, context) -> None` — adresa, telefon, radno vreme, lokacija + `close_markup()`.
  - `show_my_appointments_view(update, context) -> None` — klijentovi termini grupisani po danu, pored svakog dugmad `client_edit:<id>` i `rebook:<id>`, na dnu `close_markup()`.
  - `show_services(update, context) -> None` — usluge + aktivne promocije + `close_markup()`.

- [ ] **Step 1: Write the failing test**

```python
async def test_client_info_shows_location_and_hours():
    from src.bot.child.client_views import show_client_info
    from unittest.mock import AsyncMock, MagicMock

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    cfg = MagicMock()
    cfg.bot.location = "Knez Mihailova 5, Beograd"
    cfg.bot.phone = "+38160123456"
    cfg.bot.schedule = []
    context.bot_data = {"_bot_id": "config"}
    from src.bot.child.client_views import _child

    with MagicMock() as m:
        import src.bot.child as pkg
        pkg.load_config = MagicMock(return_value=cfg)
        await show_client_info(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "Knez Mihailova" in text
    assert "+38160123456" in text
    kwargs = update.message.reply_text.call_args[1]
    assert "sub:close" in str(kwargs["reply_markup"])
```

Napomena: prilagodi mock prema stvarnoj strukturi `load_config` poziva (pogledaj kako `show_services` u handlers.py zove `_child.load_config`). Kada radiš, dodaj i test za `show_my_appointments_view` (grupisanje + dugmad `client_edit:`/`rebook:`) i za `show_services` (promocije + close).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_client_views.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Create `src/bot/child/client_views.py`**

```python
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.bot.child.ui_labels import BUTTON_LABELS, close_markup
from src.models.child import Appointment


async def show_client_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    lines = ["ℹ️ Informacije o salonu:", ""]
    if cfg.bot.location:
        lines.append(f"📍 Adresa: {cfg.bot.location}")
    if cfg.bot.phone:
        lines.append(f"📞 Telefon: {cfg.bot.phone}")
    if cfg.bot.schedule:
        from src.services.scheduler import WorkingHours

        lines.append("🕒 Radno vreme:")
        for sch in cfg.bot.schedule:
            lines.append(
                f"  {WorkingHours.DAY_NAMES.get(sch.day_of_week, sch.day_of_week)}: "
                f"{sch.start_time} — {sch.end_time}"
            )
    else:
        lines.append("🕒 Radno vreme: po dogovoru")
    await update.message.reply_text("\n".join(lines), reply_markup=close_markup())


async def show_my_appointments_view(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.client_telegram_id == user.id)
            .where(Appointment.status == "confirmed")
            .where(Appointment.appointment_date >= date.today())
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nemate zakazanih termina.", reply_markup=close_markup())
        return
    today = date.today()
    lines = ["📅 Vaši termini:", ""]
    buttons = []
    current_label = None
    for a in apts:
        if a.appointment_date == today:
            label = f"📅 Danas ({a.appointment_date.strftime('%d.%m.%Y')}):"
        elif a.appointment_date == today + timedelta(days=1):
            label = f"📅 Sutra ({a.appointment_date.strftime('%d.%m.%Y')}):"
        else:
            label = f"🗓 {a.appointment_date.strftime('%d.%m.%Y')}:"
        if label != current_label:
            lines.append(label)
            current_label = label
        lines.append(
            f"  • {a.start_time.strftime('%H:%M')} — {a.client_name or 'Vi'}"
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    f"✏️ {a.start_time.strftime('%H:%M')}", callback_data=f"client_edit:{a.id}"
                ),
                InlineKeyboardButton(
                    "🔄 Zakaži ponovo", callback_data=f"rebook:{a.id}"
                ),
            ]
        )
    buttons.append(
        [InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data="sub:close")]
    )
    await update.message.reply_text(
        "\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons)
    )


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    if not cfg.bot.services:
        await update.message.reply_text(
            "Trenutno nema dostupnih usluga.", reply_markup=close_markup()
        )
        return
    from src.services.currency import format_price

    lines = ["Dostupne usluge:"]
    for s in cfg.bot.services:
        price_s = f" ({await format_price(s.price, cfg)})" if s.price else ""
        lines.append(f"• {s.name} — {s.duration_minutes}min{price_s}")
    lines.append("")
    sm = context.bot_data.get("_sessionmaker")
    promo_lines = []
    if sm:
        from src.handlers.promotion import _get_active_promotions

        try:
            from src.models.child import Owner

            async with sm() as session:
                owner = await session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    promos = await _get_active_promotions(sm, owner_obj.id)
                    for p in promos:
                        promo_lines.append(f"🎁 {p.title or p.description or 'Akcija'}")
        except Exception:
            promo_lines = []
    if promo_lines:
        lines.append("🎁 Aktuelne akcije:")
        lines.extend(f"  {x}" for x in promo_lines)
    await update.message.reply_text("\n".join(lines), reply_markup=close_markup())
```

Napomena: proveri `WorkingHours.DAY_NAMES` ili kako se radno vreme formatira u `_get_working_hours` (schedule_overrides.py) — prilagodi. Takođe proveri `_get_active_promotions` povratni tip (lista promocija sa `.title`/`.description`) i `p.title or p.description` — prilagodi realnim atributima.

- [ ] **Step 4: Premesti `show_services` iz `handlers.py`**

Ukloni staru `show_services` iz `src/bot/child/handlers.py` i re-export iz `client_views.py` (ili ažuriraj `__init__.py` da importuje `show_services` iz `client_views`). Pazi na export lanac — proveri da li `__init__.py` ili drugo mesto importuje `show_services` iz `handlers`.

- [ ] **Step 5: Update exports u `__init__.py`**

U `src/bot/child/__init__.py`, osiguraj da su `show_client_info`, `show_my_appointments_view`, `show_services` dostupni kroz `_child.` (import iz `client_views`).

- [ ] **Step 6: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_client_views.py tests/unit/test_menu.py -q`
Expected: PASS (ažuriraj postojeće testove koji testiraju `show_services` ako je premestana — patch target se menja na `client_views`).

- [ ] **Step 7: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 8: Commit**

```bash
git add src/bot/child/client_views.py src/bot/child/handlers.py src/bot/child/__init__.py tests/unit/test_client_views.py tests/unit/test_menu.py
git commit -m "feat: klijentski prikazi - Info, Moji termini sa akcijama, Usluge sa promocijama"
```

---

### Task 3: `edit_request` — klijentski zahtev za izmenu termina

**Files:**
- Modify: `src/handlers/edit/select.py` (`edit_select_handler` ili novi ulaz `edit_client_request_handler`)
- Modify: `src/bot/child/main.py` (registracija callback-a)
- Modify: `src/bot/child/client_views.py` (callback `client_edit:<id>` → edit tok)
- Test: `tests/unit/test_edit.py`

**Interfaces:**
- Consumes: postojeći edit tok (`edit_date:`, `edit_slot_pick:`, `edit_submit:`, `_show_what_menu`), `edit_sel:` handler (owner).
- Produces: `client_edit:<id>` callback → ulazi u edit tok u **klijentskom smeru** (bez owner check-a); postojeći edit tok nastavlja (klijent bira novo datum/vreme, bot šalje vlasniku zahtev).

- [ ] **Step 1: Write the failing test**

```python
async def test_client_edit_enters_edit_flow():
    from src.handlers.edit.select import handle_client_edit_request
    from unittest.mock import AsyncMock, MagicMock, patch

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "client_edit:42"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    context = MagicMock()
    context.bot_data = {"_bot_id": "config", "_sessionmaker": MagicMock()}

    session = AsyncMock()
    session.__aenter__.return_value = session
    apt = MagicMock()
    apt.id = 42
    apt.status = "confirmed"
    apt.appointment_date = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = apt
    session.execute = AsyncMock(return_value=result)
    context.bot_data["_sessionmaker"] = MagicMock(return_value=session)

    with patch("src.handlers.edit.select._show_what_menu", new=AsyncMock()):
        await handle_client_edit_request(update, context)
    q.answer.assert_awaited()
    # NE proverava owner — ulazi u edit flow
```

Prilagodi prema stvarnoj strukturi (možda poziva `edit_select_handler` ali bez owner check-a, ili `_show_what_menu` direktno). Ključno: klijent (ne-owner) može da pokrene edit svog termina.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_edit.py -k "client_edit" -v`
Expected: FAIL — `handle_client_edit_request` ne postoji.

- [ ] **Step 3: Implement `handle_client_edit_request`**

U `src/handlers/edit/select.py`, dodaj funkciju koja radi isto što `edit_select_handler` ali **bez owner check-a** (klijent menja SVOJ termin):

```python
async def handle_client_edit_request(update, context):
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return
    from datetime import date

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne možete menjadi prošle termine.")
        return
    # proveri da je to klijentov termin
    if update.effective_user.id != apt.client_telegram_id:
        await query.edit_message_text("Ovo nije vaš termin.")
        return
    context.user_data["edit_appointment_id"] = appt_id
    context.user_data["edit_changes"] = {}
    await _show_what_menu(query, context, apt)
```

Napomena: `_show_what_menu` vodi na `edit_date:`/`edit_slot_pick:` tok koji šalje vlasniku predlog preko `edit_submit` — već postoji. Proveri da `edit_submit` (koji šalje klijentu potvrdu) radi i za klijentski pokrenut tok — možda je potreban mali prilagodak u `edit_submit_handler` da pošalje vlasniku umesto klijentu (obrati pažnju: `edit_submit` trenutno šalje `client_telegram_id` — klijentski tok treba da pošalje vlasniku). Pročitaj `edit/submit.py` i `edit/client.py` i razjasni smer.

- [ ] **Step 4: Register callback u `main.py`**

```python
from src.handlers.edit.select import handle_client_edit_request
app.add_handler(CallbackQueryHandler(handle_client_edit_request, pattern=r"^client_edit:"))
```

- [ ] **Step 5: Wire `client_edit:<id>` u client_views.py**

U `show_my_appointments_view`, dugme `✏️` već šalje `client_edit:<id>` — samo potvrdi da callback registracija postoji (Task 2 je stavio `client_edit:` u dugmad).

- [ ] **Step 6: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_edit.py tests/unit/test_client_views.py -q`
Expected: PASS.

- [ ] **Step 7: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 8: Commit**

```bash
git add src/handlers/edit/select.py src/bot/child/main.py tests/unit/test_edit.py
git commit -m "feat: klijentski zahtev za izmenu termina"
```

---

### Task 4: `rebook` — ponovno zakazivanje

**Files:**
- Modify: `src/handlers/booking/booking_core.py` (`handle_rebook_callback` ili u `handle_booking_callback`)
- Modify: `src/bot/child/main.py` (registracija callback-a)
- Modify: `src/bot/child/client_views.py` (dugme `rebook:<id>` već postoji)
- Test: `tests/unit/test_booking.py`

**Interfaces:**
- Consumes: `handle_booking_callback` (postojeći booking tok), `context.user_data` (`selected_service`, `selected_employee_id`), `Appointment` model.
- Produces: `rebook:<id>` callback → preselektuje uslugu/zaposlenog iz termina i ulazi u booking tok (izbor datuma).

- [ ] **Step 1: Write the failing test**

```python
async def test_rebook_preselects_service():
    from src.handlers.booking.booking_core import handle_rebook_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    q = MagicMock()
    q.answer = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "rebook:42"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    context = MagicMock()
    context.bot_data = {"_bot_id": "config", "_sessionmaker": MagicMock()}
    context.user_data = {}

    session = AsyncMock()
    session.__aenter__.return_value = session
    apt = MagicMock()
    apt.id = 42
    apt.client_telegram_id = 123
    apt.service_id = 7
    apt.employee_id = 3
    result = MagicMock()
    result.scalar_one_or_none.return_value = apt
    session.execute = AsyncMock(return_value=result)
    context.bot_data["_sessionmaker"] = MagicMock(return_value=session)

    with patch(
        "src.handlers.booking.booking_core.show_services_for_booking", new=AsyncMock()
    ) as mock_show:
        await handle_rebook_callback(update, context)
    assert context.user_data["selected_service_id"] == 7
    assert context.user_data["selected_employee_id"] == 3
    mock_show.assert_awaited()
```

Prilagodi prema stvarnoj strukturi — ključno: rebook postavlja `selected_service`/`selected_employee_id` u user_data i ulazi u booking tok (možda direktno u `handle_booking_callback` sa `date:` fazom).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_booking.py -k "rebook" -v`
Expected: FAIL — `handle_rebook_callback` ne postoji.

- [ ] **Step 3: Implement `handle_rebook_callback`**

U `src/handlers/booking/booking_core.py`:

```python
async def handle_rebook_callback(update, context):
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return
    from sqlalchemy import select
    from src.models.child import Appointment

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
    if not apt or apt.client_telegram_id != update.effective_user.id:
        await query.edit_message_text("Ovo nije vaš termin.")
        return
    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    service_item = None
    for s in cfg.bot.services:
        if s.id == apt.service_id:
            service_item = s
            break
    if service_item is None:
        await query.edit_message_text("Usluga više nije dostupna.")
        return
    context.user_data["selected_service"] = service_item
    context.user_data["selected_employee_id"] = apt.employee_id
    context.user_data["selected_employee_name"] = None
    # ulazi u booking tok — izbor datuma
    from src.handlers.booking import _show_date_selection  # ili ekvivalent

    await _show_date_selection(query, context, cfg)
```

Napomena: proveri kako `handle_booking_callback` ulazi u fazu datuma (`date:` callback) i reuse tu putanju. `_show_date_selection` je primer — prilagodi pravom imenu. Možda je dovoljno pozvati `handle_booking_callback` sa `query.data = "date:"` logikom ili direktno prikazati datume.

- [ ] **Step 4: Register callback u `main.py`**

```python
from src.handlers.booking.booking_core import handle_rebook_callback
app.add_handler(CallbackQueryHandler(handle_rebook_callback, pattern=r"^rebook:"))
```

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_booking.py -k "rebook" -q`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/handlers/booking/booking_core.py src/bot/child/main.py tests/unit/test_booking.py
git commit -m "feat: ponovno zakazivanje (rebook) iz Moji termini"
```

---

### Task 5: Izlazna dugmad na `show_my_appointments` (otkazivanje) + `show_services` close

**Files:**
- Modify: `src/handlers/cancel.py` (`show_my_appointments` — dodati `close_markup()`)
- Modify: `src/bot/child/client_views.py` (`show_services` — već ima `close_markup()` iz Task 2; potvrdi)
- Test: `tests/unit/test_cancel.py`

**Interfaces:**
- Consumes: `close_markup()` iz `src/bot/child/ui_labels.py`.
- Produces: lista termina za otkazivanje ima `close_markup()`; usluge imaju close.

- [ ] **Step 1: Write the failing test**

```python
async def test_cancel_list_has_close_button():
    from src.handlers.cancel import show_my_appointments
    from unittest.mock import AsyncMock, MagicMock, patch

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock()}
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    await show_my_appointments(update, context)
    kwargs = update.message.reply_text.call_args[1]
    assert "sub:close" in str(kwargs["reply_markup"])
```

Prilagodi prema stvarnoj strukturi (kad nema termina → "Nemate zakazanih termina." sa `close_markup()`; kad ima → lista + close).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_cancel.py -k "cancel_list_has_close" -v`
Expected: FAIL — nema `close_markup()`.

- [ ] **Step 3: Add `close_markup()` u `show_my_appointments`**

U `src/handlers/cancel.py`, dodaj `from src.bot.child.ui_labels import close_markup` i dodaj `reply_markup=close_markup()` na:
- "Nemate zakazanih termina." poruku
- listu termina (InlineKeyboardMarkup sa `myapt:confirm` — kombinuj postojeće dugmad + `close_markup()`)

Napomena: postojeća lista već ima `myapt:cancel` dugme kao poslednje — dodaj `close_markup()` kao zaseban red ili zameni zadnji red. Proveri postojeći kod i zadrži `myapt:cancel` ponašanje.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_cancel.py -q`
Expected: PASS (ažuriraj postojeće testove ako assert-uju bez kwargs).

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/cancel.py tests/unit/test_cancel.py
git commit -m "feat: izlazna dugmad na otkazivanje i uslugama"
```

---

### Task 6: Sync testova + novi testovi za klijentske akcije

**Files:**
- Modify: svi test fajlovi koji assert-uju stari tekst/ponašanje (prema padovima)
- Test: ceo suite

**Interfaces:**
- Consumes: sve prethodne promene.
- Produces: ceo suite zelen sa novim klijentskim testovima (meni 3×2, info, jezik, promocije, izmena, rebook, izlaz).

- [ ] **Step 1: Run full suite da vidiš koji testovi padaju**

Run: `python -m pytest -q`
Expected: lista padova (stari assert na `show_services` u handlers, otkazivanje bez close, itd.).

- [ ] **Step 2: Ažuriraj svaki padajući test**

Za svaki FAIL: ažuriraj assert da odgovara novom ponašanju (premešten `show_services` u client_views, `close_markup()` dodat, itd.). Ako test patch-uje `src.bot.child.handlers.show_services` — promeni target na `src.bot.child.client_views.show_services`.

- [ ] **Step 3: Verify full suite**

Run: `python -m pytest -q`
Expected: zelen.

- [ ] **Step 4: Commit**

```bash
git add tests/unit/
git commit -m "test: uskladjivanje testova sa klijentskim menijem i akcijama"
```

---

### Task 7: Dokumentacija + finalna verifikacija

**Files:**
- Modify: `docs/superpowers/specs/2026-08-11-client-child-bot-design.md` (status → REALIZOVANO)
- Modify: `docs/vlasnik-komande.md` (ako treba klijentski meni opis)
- Test: ceo suite + kućni red

**Interfaces:**
- Consumes: sve prethodne taskove.
- Produces: spec označen realizovan; dokumentacija sinhronizovana; kućni red PASS.

- [ ] **Step 1: Ažuriraj dizajn spec status**

U `docs/superpowers/specs/2026-08-11-client-child-bot-design.md` promeni `Status: DIZAJN` → `Status: REALIZOVANO`.

- [ ] **Step 2: Ažuriraj docs ako je potrebno**

Proveri `docs/vlasnik-komande.md` §1.3 (Meni klijenta) — dodaj 📅 Moji termini, ℹ️ Info, 🌐 Jezik; pomeni akcije izmena/rebook. `python scripts/verify_commands.py` mora proći.

- [ ] **Step 3: Finalna verifikacija**

Run: `python -m pytest -q` (green), `ruff check src/ tests/`, `bash scripts/check_house_rules.sh` (PASS 7/0), `python scripts/verify_commands.py` (OK).

- [ ] **Step 4: Commit**

```bash
git add docs/
git commit -m "docs: klijentski deo child bota realizovan"
```

---

## Self-Review

**Spec coverage:**
- §1 (meni 3×2) → Task 1.
- §2 (prikazi: usluge+promo, zakaži, otkaži, moji termini, info, jezik) → Task 2 (info/moji termini/usluge), Task 5 (otkaži close), booking tok netaknut, jezik reuse.
- §3 (✏️ izmena zahtev) → Task 3.
- §4 (🔄 rebook) → Task 4.
- §5 (fajlovi) → raspoređeno kroz Task 1-5.
- §Testiranje → Task 6; §Kućna pravila → globalne.
- §Van opsega → nije u planu.

**Redosled:** Task 1 (meni+rute) → Task 2 (client_views, stubovi za rute) → Task 3/4 (akcije) → Task 5 (izlaz) → Task 6 (sync) → Task 7 (docs). Task 2 mora doći pre Task 3/4 (akcije zavise od `client_edit:`/`rebook:` dugmadi).

**Type consistency:** `close_markup()` (postoji), `show_client_info`/`show_my_appointments_view`/`show_services` (Task 2), `handle_client_edit_request` (Task 3), `handle_rebook_callback` (Task 4). Svi konzistentni.

**Napomene za implementera:**
- `close_markup()` je u `src/bot/child/ui_labels.py` (iz cleanup refaktora) — reuse, ne redefiniši.
- `edit_select_handler` u `edit/select.py` ima owner check — klijentski `handle_client_edit_request` mora biti poseban, bez njega, ali sa proverom da je to klijentov termin.
- `edit_submit` tok trenutno šalje predlog `client_telegram_id`-u — za klijentski zahtev, predlog treba da ide vlasniku (ili postojeći `client_accept/reject` tok radi obrnuto). Proveri `edit/submit.py` i `edit/client.py` i razjasni smer.
- `show_services` se premesta iz `handlers.py` u `client_views.py` — ažuriraj sve patch targete u testovima.
