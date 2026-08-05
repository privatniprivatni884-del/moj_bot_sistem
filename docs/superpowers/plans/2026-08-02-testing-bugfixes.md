# Testiranje Bug Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Popraviti 4 bug-a iz ručnog testiranja vlasničkih funkcija child bota „frizer-e276ed25".

**Architecture:** Četiri nezavisna mala fixa u postojećim fajlovima — config (booking horizon), list usluga (ID pri dodavanju), kalendar datuma (samo radni dani), i AttributeError u /pomoc meniju. Svaki ima TDD test.

**Tech Stack:** Python, python-telegram-bot v20+, SQLAlchemy async, pytest, ruff.

## Global Constraints

- Venv: `.venv/bin/python`. Test komanda: `.venv/bin/pytest tests/unit -q`. Lint: `.venv/bin/ruff check src tests`.
- Svaka promena mora imati test (AGENTS.md pravilo).
- Model atribut za trajanje je `duration_minutes` (NE `duration_min`).
- Working dir: `/home/dju/ai-workspace/development/moj_bot_sistem` (grana `main`, bez remote).
- Config child bota: `config/frizer-e276ed25.toml`.
- Raspored radnog vremena (config `[[bot.schedule]]`): dani 1–5 (Pon–Pet), 09:00–17:00. Dan 0 = Nedelja, 6 = Subota.
- Postojeća pomoćna funkcija: `src/handlers/booking/keyboards.py:_build_date_keyboard(days_ahead, has_employee, has_location)`.

---

### Task 1: Booking horizon — postaviti 30 dana u config

**Files:**
- Modify: `config/frizer-e276ed25.toml` (dodati `booking_horizon_days` u `[bot]` sekciju)
- Test: `tests/unit/test_config.py`

**Interfaces:**
- Produces: `BotConfig.booking_horizon_days == 30` za fajl `config/frizer-e276ed25.toml`.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_config.py` dodati test koji učitava realni config fajl child bota i proverava horizon:

```python
def test_frizer_config_booking_horizon_is_30_days():
    cfg = load_config("frizer-e276ed25")
    assert cfg.bot.booking_horizon_days == 30
```

> Prvo proveri signature funkcije `load_config` (npr. `load_config(bot_id)` ili slično) u `src/config.py` i prilagodi poziv; ako `load_config` traži putanju, koristi postojeći test iz `test_config.py` kao predložak.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_config.py -q`
Expected: FAIL — `assert 90 == 30` (trenutni default).

- [ ] **Step 3: Write minimal implementation**

U `config/frizer-e276ed25.toml`, u sekciju `[bot]` (posle `language = "sr"`) dodati:

```toml
booking_horizon_days = 30
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_config.py -q`
Expected: PASS (1284+ pass ukupno).

- [ ] **Step 5: Commit**

```bash
git add config/frizer-e276ed25.toml tests/unit/test_config.py
git commit -m "fix: set booking horizon to 30 days for frizer bot"
```

---

### Task 2: Lista usluga — prikazati ID pri dodavanju usluge

**Files:**
- Modify: `src/handlers/services.py:123-126` (poruka posle `cmd_add_service`)
- Test: `tests/unit/test_services.py` (ako postoji; inače `tests/unit/test_child_handlers.py` — pronađi postojeći test fajl za services handler)

**Interfaces:**
- Consumes: `cmd_add_service` već vraća poruku `msg` (linije 123–126).
- Produces: poruka posle dodavanja sadrži `📌 {name}` sa ID-em usluge.

- [ ] **Step 1: Write the failing test**

Pronađi postojeći test koji pokriva `cmd_add_service` (grep `cmd_add_service` u `tests/`). Ako postoji, dodaj assert na ID u poruci. Ako ne postoji, napiši test sa mock `update`/`context` (prati uzorak iz `tests/unit/test_child_handlers.py`). Test treba da proveri da poruka posle uspešnog dodavanja sadrži `ID:` ili `id=`:

```python
async def test_add_service_reply_includes_id(mocker, ...):
    # postavi mockove: context.bot_data["_sessionmaker"], load_config, Update
    # pokreni cmd_add_service
    # assert "id" in reply.text.lower()  # ili konkretno "ID:"
```

> Ako mock setup postane komplikovan, lakši pristup: unit-test na novu pomoćnu funkciju `_format_service_added_msg(service)` (vidi Step 3) bez Telegram mockova.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit -q -k "add_service or service"`
Expected: FAIL — poruka ne sadrži ID.

- [ ] **Step 3: Write minimal implementation**

U `src/handlers/services.py` u `cmd_add_service`, posle `await session.commit()` (linija 119), dohvati ID novo-dodate usluge i uključi ga u poruku. Zameni blok na linijama 123–126:

```python
    service_id = service.id
    msg = f"Usluga dodata:\n📌 {name} (ID: {service_id})\n⏱ {duration} min\n💰 {price:.2f}"
```

> Ako `service.id` nije popunjen posle commit-a, koristi `await session.refresh(service)` pre čitanja `service.id`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit -q -k "add_service or service"`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/handlers/services.py tests/
git commit -m "fix: show service id after adding service"
```

---

### Task 3: Datum keyboard — prikazivati samo radne dane

**Files:**
- Modify: `src/handlers/booking/keyboards.py:33-52` (`_build_date_keyboard`)
- Modify: `src/handlers/booking/queries.py:136-159` (opciono: fallback poruka) — uglavnom keyboards.py
- Test: `tests/unit/test_booking_keyboards.py` (ako postoji) ili prati postojeći test uzorak

**Interfaces:**
- Consumes: `cfg.bot.schedule` (list `ScheduleItem` sa `day_of_week`, `start_time`, `end_time`).
- Produces: `_build_date_keyboard` prima novi opcioni parametar `schedule` i prikazuje samo dane čiji `day_of_week` postoji u rasporedu.

**Root cause:** `_build_date_keyboard` generiše sve dane od danas do `days_ahead`, uključujući vikende. Dan bez radnog vremena → `generate_slots` vrati prazno → „Nema slobodnih termina". Fix: filter na radne dane.

- [ ] **Step 1: Write the failing test**

Dodaj test u postojeći test fajl za booking keyboards (grep `_build_date_keyboard` u `tests/`). Ako ne postoji, kreiraj `tests/unit/test_booking_keyboards.py`:

```python
from datetime import date
from src.handlers.booking.keyboards import _build_date_keyboard


class _Sched:
    def __init__(self, dow):
        self.day_of_week = dow


def test_build_date_keyboard_only_working_days():
    # raspored: samo ponedeljak (1) i utorak (2)
    schedule = [_Sched(1), _Sched(2)]
    kb = _build_date_keyboard(days_ahead=30, schedule=schedule)
    data = [b.callback_data for row in kb.inline_keyboard for b in row]
    dates = [d for d in data if d.startswith("date:")]
    assert dates, "nema datuma"
    for d in dates:
        day = date.fromisoformat(d.split(":")[1]).weekday()
        assert day in (1, 2)
    # ne sme biti vikend
    assert all(date.fromisoformat(x.split(":")[1]).weekday() not in (5, 6) for x in dates)
```

> Napomena: `ScheduleItem` je pydantic model (`src/config.py`) — test može koristiti stvarni `ScheduleItem(day_of_week=1, start_time="09:00", end_time="17:00")` umesto `_Sched` klase, da bi bio bliži produkciji.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit -q -k "build_date_keyboard"`
Expected: FAIL — vikend dani su prisutni u keyboard-u.

- [ ] **Step 3: Write minimal implementation**

U `src/handlers/booking/keyboards.py`, promeni potpis `_build_date_keyboard` da prihvati `schedule` i preskoči neradne dane:

```python
def _build_date_keyboard(
    days_ahead: int = 14,
    has_employee: bool = False,
    has_location: bool = False,
    schedule: list | None = None,
) -> InlineKeyboardMarkup:
    today = date.today()
    working_days = {s.day_of_week for s in schedule} if schedule else None
    buttons = []
    row = []
    shown = 0
    i = 0
    while shown < days_ahead and i < days_ahead * 3:
        d = today + timedelta(days=i)
        i += 1
        if working_days is not None and d.weekday() not in working_days:
            continue
        label = d.strftime("%d.%m")
        row.append(InlineKeyboardButton(label, callback_data=f"date:{d.isoformat()}"))
        shown += 1
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton("🔙 Nazad", callback_data=_back_data(has_location, has_employee))]
    )
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)
```

> Napomena: `schedule` (prazan ili `None`) → prikazuje sve dane (fallback ponašanje). Poziv za date u `src/handlers/booking/booking_core.py` već ima `cfg` pri ruci na mestima poziva `_build_date_keyboard` (linije 121, 145, 158, 185) — na SVIM pozivima dodaj argument `schedule=cfg.bot.schedule`.

- [ ] **Step 4: Ažuriraj pozivaoce da proslede schedule**

U `src/handlers/booking/booking_core.py`, na svim pozivima `_build_date_keyboard(...)` (linije ~121, ~145, ~158, ~185) dodaj `schedule=cfg.bot.schedule`. Primer (linija ~121):

```python
        await query.edit_message_text(
            f"Izabrali ste: {cfg.bot.services[idx].name}\nIzaberite datum:",
            reply_markup=_booking._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=has_emp,
                schedule=cfg.bot.schedule,
            ),
        )
```

- [ ] **Step 5: Run all booking tests to verify**

Run: `.venv/bin/pytest tests/unit -q -k "booking or build_date_keyboard or slot"`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/booking/keyboards.py src/handlers/booking/booking_core.py tests/
git commit -m "fix: offer only working days in booking date keyboard"
```

---

### Task 4: /pomoc meni — popraviti AttributeError (duration_min)

**Files:**
- Modify: `src/handlers/guidance.py:100` (`s.duration_min` → `s.duration_minutes`)
- Test: `tests/unit/test_guidance.py` (ako postoji) ili pronađi postojeći test za guidance

**Interfaces:**
- Produces: `_handle_owner_help_action` action=="services" prikazuje `s.duration_minutes` bez izuzetka.

**Root cause:** `src/handlers/guidance.py:100` koristi `s.duration_min`, ali `Service` model (src/models/child.py:79) definiše `duration_minutes`. Python property `duration_min` ne postoji → AttributeError → Telegram ne odgovara → „nijedna funkcionalnost ne radi".

- [ ] **Step 1: Write the failing test**

Pronađi postojeći test za guidance (`grep -rn "guidance\|_handle_owner_help_action\|duration_min" tests/`). Ako postoji `test_guidance.py`, dodaj test. Ako ne, kreiraj test koji poziva `_handle_owner_help_action(query, context, "services")` sa mock session-om koji vraća jednu uslugu, i assert da ne baca izuzetak i da je poruka sadrži `min`:

```python
class _Svc:
    def __init__(self, name, duration_minutes, price):
        self.id = 1
        self.name = name
        self.duration_minutes = duration_minutes
        self.price = price


def test_owner_help_services_lists_duration(mocker):
    query = mocker.Mock()
    query.edit_message_text = mocker.AsyncMock()
    sm = mocker.Mock()
    # session koji vraća jednu uslugu
    session = mocker.AsyncMock()
    session.execute.return_value.scalars.return_value.all.return_value = [_Svc("Šišanje", 30, 15.0)]
    sm().__aenter__.return_value = session
    context = mocker.Mock()
    context.bot_data = {"_sessionmaker": sm, "_bot_id": "config"}
    import asyncio
    from src.handlers.guidance import _handle_owner_help_action
    asyncio.run(_handle_owner_help_action(query, context, "services"))
    text = query.edit_message_text.await_args.args[0]
    assert "30min" in text
```

> Ovaj test koristi pravi `_handle_owner_help_action` iz `src/handlers/guidance.py` (čita cfg preko `load_config`). Prilagodi po potrebi da cfg mock-uješ ako `load_config("config")` nije čitljivo u testu (npr. koristi mock na `src.handlers.guidance.load_config`).

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit -q -k "owner_help or guidance"`
Expected: FAIL — AttributeError `'Service' object has no attribute 'duration_min'`.

- [ ] **Step 3: Write minimal implementation**

U `src/handlers/guidance.py:100`, zameni:

```python
            f"{s.id}. {s.name} — {s.duration_min}min" + (f" ({s.price}€)" if s.price else "")
```

sa:

```python
            f"{s.id}. {s.name} — {s.duration_minutes}min" + (f" ({s.price}€)" if s.price else "")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit -q -k "owner_help or guidance"`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/handlers/guidance.py tests/
git commit -m "fix: correct duration attribute name in owner help services"
```

---

### Task 5: Ceo suite + lint + restart bota

**Files:**
- nema izmena koda (samo verifikacija i restart)

**Interfaces:**
- Consumes: svi Task 1–4.

- [ ] **Step 1: Run full test suite**

Run: `.venv/bin/pytest tests/unit -q`
Expected: 1288+ passed (4 nova testa), 6 skipped, 0 failed.

- [ ] **Step 2: Run lint**

Run: `.venv/bin/ruff check src tests`
Expected: No errors.

- [ ] **Step 3: Restart child bota**

Child bot: PID u /tmp logovima. Restart po postojećem pattern-u (`setsid` + `disown`; env iz `/tmp/opencode/keys.json`; log `/tmp/child_frizer.log`). Potvrdi da u logu nema grešaka i da piše „Application started".

- [ ] **Step 4: Verify live**

Pošalji vlasniku `/pomoc` → klikni „📋 Usluge" → treba da prikaže listu sa `min`. Pošalji `/dodaj_usluga` test uslugu → poruka sadrži `(ID: ...)`. Otvori zakazivanje → datum keyboard prikazuje samo radne dane.

- [ ] **Step 5: Commit (ako ima nekomitovanih promena od verifikacije)**

```bash
git status
git log --oneline -6
```

Očekivano: 4 nova commita (Task 1–4), stablo čisto.

---

## Self-Review

- **Spec coverage:** Bug 1 (horizon 30) = Task 1. Bug 2 (nema liste/ID pri dodavanju) = Task 2. Bug 3 (datum ne nudi vreme → samo radni dani) = Task 3. Bug 4 (/pomoc AttributeError) = Task 4. ✓
- **Placeholder scan:** Step „Pronađi postojeći test" ostavlja istraživanje — svesno, jer se test fajl lokacija mora proveriti u repou; kodovi testova su dati u potpunosti kao predlošci. ✓
- **Type consistency:** `duration_minutes` koristi konzistentno; `_build_date_keyboard` novi parametar `schedule` konzistentan kroz Task 3. ✓
