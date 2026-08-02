# Calendar Picker & Promotions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dodati reusable mesečni kalendar picker (za `/neradni_dan`) i promocije sa periodom, popustom (procenat/fiksni iznos/konkretna cena), izabranim uslugama i automatskom primenom cene pri zakazivanju.

**Architecture:** Novi modul `src/handlers/calendar.py` (reusable mesečni kalendar sa callback protokolom `cal:{token}:{action}:{payload}`, stanje u `context.user_data["calendar"]`). `/neradni_dan` prelazi sa tekstualnog unosa na kalendar (mode=single). Novi modeli `Promotion` + `PromotionService` (many-to-many) u `src/models/child.py`. Wizard za `/promocija` vodi kroz: tekst → kalendar (2+ dana) → vrsta umanjenja → vrednost → izbor usluga → potvrda. Klijentska vidljivost na `/start` + automatska promo cena u booking konfirmaciji.

**Tech Stack:** Python, python-telegram-bot v20+, SQLAlchemy async, pytest, ruff.

## Global Constraints

- Venv: `.venv/bin/python`. Test komanda: `.venv/bin/pytest tests/unit -q`. Lint: `.venv/bin/ruff check src tests`.
- Svaka promena mora imati test (AGENTS.md pravilo). TDD.
- Model atribut za trajanje je `duration_minutes`. Cena usluge: `Service.price` (float, EUR).
- Working dir: `/home/dju/ai-workspace/development/moj_bot_sistem` (grana `main`, bez remote).
- Schema: `create_all` kreira nove tabele pri startu child bota (nove tabele `promotions`, `promotion_services` će biti kreirane automatski; nema potrebe za ručnim ALTER jer su nove tabele).
- Postojeći handleri se registruju u `src/bot/child/main.py` (linije ~146–160); CallbackQueryHandler ima `pattern` arg.
- Postojeće pomoćne funkcije: `src/handlers/booking/keyboards.py:_build_date_keyboard`; `src/handlers/schedule_override.py` (`cmd_non_working_day`, `_parse_date`, `_get_owner_db_id`); `src/handlers/promotion.py` (`cmd_promotion`, `handle_promo_callback`, `SPAM_DAYS`).
- Praznični/očekivani dani: nedelja=6, subota=5 (Python `date.weekday()`: pon=0..ned=6).

---

### Task 1: Calendar modul — mesečni prikaz i stanje

**Files:**
- Create: `src/handlers/calendar.py`
- Test: `tests/unit/test_calendar.py`

**Interfaces:**
- Produces:
  - `start_calendar(update, context, mode: str, title: str, min_days: int = 1, max_days: int = 31) -> None` — pokreće kalendar, čuva stanje u `context.user_data["calendar"]`.
  - `handle_calendar_callback(update, context) -> list[date] | None` — obrađuje callback; vraća listu izabranih datuma kad vlasnik pritisne „Primeni", `None` kad pritisne „Otkazi", a `False` ako callback nije kalendarski (da bi ga CallbackQueryHandler ignorisao).
  - `_build_month_view(year: int, month: int, selected: set[date]) -> tuple[list[list[InlineKeyboardButton]], str]` — testabilna čista funkcija: vraća (redovi dugmadi, naslov "Jul 2026").

Callback protokol:
- `cal:{token}:nav:{±1}` — promeni mesec
- `cal:{token}:day:{YYYY-MM-DD}` — togglovanje dana
- `cal:{token}:done` — pritisnut „Primeni"
- `cal:{token}:cancel` — pritisnut „Otkazi"
- token je `secrets.token_hex(4)` generisan u `start_calendar`.

Stanje u `context.user_data["calendar"][token]`:
```python
{
    "mode": "single" | "multi",
    "title": str,
    "min_days": int,
    "max_days": int,
    "year": int,
    "month": int,
    "selected": list[date],  # ISO string ili date objekti
    "user_id": int,  # da samo isti vlasnik može da klikće
}
```

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_calendar.py`:

```python
from datetime import date

import pytest

from src.handlers.calendar import _build_month_view


def test_build_month_view_has_navigation_and_days():
    buttons, title = _build_month_view(2026, 8, set())
    assert "Avgust 2026" in title
    flat = [b for row in buttons for b in row]
    # prva kolona moze biti nav, nadji bar 28 dana
    day_buttons = [b for b in flat if b.callback_data.startswith("cal:")]
    assert len(day_buttons) >= 28


def test_build_month_view_marks_selected_day():
    sel = {date(2026, 8, 15)}
    buttons, _ = _build_month_view(2026, 8, sel)
    flat = [b for row in buttons for b in row]
    target = next(
        b for b in flat if b.callback_data == f"cal:T:d:{date(2026, 8, 15).isoformat()}"
    )
    assert "✅" in target.text
```

> Token u callback-data će biti placeholder `T` (zamena da se lakše testira); pravi token ide kroz stanje.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_calendar.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.handlers.calendar'`.

- [ ] **Step 3: Write minimal implementation**

Create `src/handlers/calendar.py`:

```python
from __future__ import annotations

import calendar
import logging
import secrets
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_MONTHS_SR = [
    "Januar", "Februar", "Mart", "April", "Maj", "Jun",
    "Jul", "Avgust", "Septembar", "Oktobar", "Novembar", "Decembar",
]


def _month_title(year: int, month: int) -> str:
    return f"{_MONTHS_SR[month - 1]} {year}"


def _build_month_view(
    year: int, month: int, selected: set[date]
) -> tuple[list[list[InlineKeyboardButton]], str]:
    cal = calendar.Calendar(firstweekday=0)  # ponedeljak prvi
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton("◀️", callback_data="cal:T:nav:-1"),
            InlineKeyboardButton(f"{_month_title(year, month)}", callback_data="cal:noop"),
            InlineKeyboardButton("▶️", callback_data="cal:T:nav:1"),
        ]
    ]
    weekday_row = [
        InlineKeyboardButton(w, callback_data="cal:noop")
        for w in ["Po", "Ut", "Sr", "Če", "Pe", "Su", "Ne"]
    ]
    rows.append(weekday_row)

    for week in cal.monthdayscalendar(year, month):
        row: list[InlineKeyboardButton] = []
        for day_num in week:
            if day_num == 0:
                row.append(InlineKeyboardButton(" ", callback_data="cal:noop"))
                continue
            d = date(year, month, day_num)
            mark = "✅ " if d in selected else ""
            row.append(
                InlineKeyboardButton(
                    f"{mark}{day_num}", callback_data=f"cal:T:day:{d.isoformat()}"
                )
            )
        rows.append(row)

    return rows, _month_title(year, month)


async def start_calendar(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    mode: str = "single",
    title: str = "Izaberite datum:",
    min_days: int = 1,
    max_days: int = 31,
) -> None:
    token = secrets.token_hex(4)
    today = date.today()
    state = {
        "mode": mode,
        "title": title,
        "min_days": min_days,
        "max_days": max_days,
        "year": today.year,
        "month": today.month,
        "selected": [],
        "user_id": update.effective_user.id if update.effective_user else None,
    }
    context.user_data["calendar"] = {token: state}
    context.user_data["calendar_token"] = token

    rows, _ = _build_month_view(today.year, today.month, set())
    rows = [_replace_token(r, token) for r in rows]
    rows.append([InlineKeyboardButton("✅ Primeni", callback_data=f"cal:{token}:done")])
    rows.append([InlineKeyboardButton("❌ Otkazi", callback_data=f"cal:{token}:cancel")])

    reply_markup = InlineKeyboardMarkup(rows)
    if update.callback_query:
        await update.callback_query.edit_message_text(title, reply_markup=reply_markup)
    else:
        await update.message.reply_text(title, reply_markup=reply_markup)


def _replace_token(row: list[InlineKeyboardButton], token: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(b.text, callback_data=b.callback_data.replace("cal:T:", f"cal:{token}:"))
        for b in row
    ]


async def handle_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    if not data.startswith("cal:"):
        return False

    parts = data.split(":", 2)
    if len(parts) != 3:
        return False
    _, token, action = parts

    cal_state = (context.user_data.get("calendar") or {}).get(token)
    if not cal_state:
        await query.answer("Sesija kalendara je istekla.")
        return None
    user_id = update.effective_user.id if update.effective_user else None
    if cal_state["user_id"] != user_id:
        await query.answer("Nije tvoj kalendar.")
        return False

    await query.answer()

    if action == "noop":
        return False

    if action.startswith("nav:"):
        offset = int(action.split(":")[1])
        new_month = cal_state["month"] + offset
        new_year = cal_state["year"]
        if new_month < 1:
            new_month = 12
            new_year -= 1
        elif new_month > 12:
            new_month = 1
            new_year += 1
        cal_state["year"] = new_year
        cal_state["month"] = new_month
        await _render_calendar(query, context, cal_state, token)
        return False

    if action.startswith("day:"):
        d = date.fromisoformat(action.split(":")[1])
        if d < date.today():
            await query.answer("Ne možete izabrati datum u prošlosti.")
            return False
        selected = cal_state["selected"]
        if d in selected:
            selected.remove(d)
        else:
            if len(selected) >= cal_state["max_days"]:
                await query.answer(f"Maksimum {cal_state['max_days']} dana.")
                return False
            selected.append(d)
        await _render_calendar(query, context, cal_state, token)
        return False

    if action == "done":
        selected = cal_state["selected"]
        if len(selected) < cal_state["min_days"]:
            await query.answer(f"Izaberite bar {cal_state['min_days']} dan(a).")
            return False
        selected.sort()
        context.user_data["calendar"].pop(token, None)
        return selected

    if action == "cancel":
        context.user_data["calendar"].pop(token, None)
        return None

    return False


async def _render_calendar(query, context, cal_state, token) -> None:
    rows, _ = _build_month_view(
        cal_state["year"], cal_state["month"], set(cal_state["selected"])
    )
    rows = [_replace_token(r, token) for r in rows]
    count = len(cal_state["selected"])
    footer = f"✅ Primeni ({count})"
    rows.append([InlineKeyboardButton(footer, callback_data=f"cal:{token}:done")])
    rows.append([InlineKeyboardButton("❌ Otkazi", callback_data=f"cal:{token}:cancel")])
    await query.edit_message_text(
        f"{cal_state['title']}\n\nIzabrano: {count} dan(a)",
        reply_markup=InlineKeyboardMarkup(rows),
    )


calendar_callback_handler = CallbackQueryHandler(handle_calendar_callback, pattern=r"^cal:")
```

> Napomena: `handle_calendar_callback` vraća `list[date] | None | False`. Pozivaoči (`cmd_non_working_day`, promo wizard) moraju da ignorišu `False` (nije gotovo) i da razlikuju `None` (otkazano) od liste (primenjeno). Zbog asinhronog poziva, pozivaoč ne može lako da dobije povratnu vrednost preko handlera — **zato se rezultat čuva u `context.user_data["calendar_result"]`** (vidi Task 2/4; način: pozivaoč postavi `pending_action`, a calendar modul u `done`/`cancel` upiše rezultat u `context.user_data["calendar_result"]` i pozivaoc to pokupi). Prilagodi `handle_calendar_callback` u Step 3 prema tome (vidi Task 2 za finalni protokol rezultata).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/unit/test_calendar.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/handlers/calendar.py tests/unit/test_calendar.py
git commit -m "feat: reusable month calendar picker component"
```

---

### Task 2: `/neradni_dan` prelazi na kalendar

**Files:**
- Modify: `src/handlers/schedule_override.py` (dodati granu za kalendar; zadržati tekstualni fallback)
- Modify: `src/bot/child/main.py` (registrovati `calendar_callback_handler`)
- Test: `tests/unit/test_schedule_override.py`, `tests/unit/test_calendar.py`

**Interfaces:**
- Consumes: `src.handlers.calendar.start_calendar`, `handle_calendar_callback`, `calendar_callback_handler`.
- Produces: `/neradni_dan` bez argumenata otvara kalendar; po „Primeni" poziva postojeću logiku kreiranja `ScheduleOverride(is_closed=True)`.
- **Rezultat protokol (final):** calendar modul u `done` upisuje `context.user_data["calendar_result"] = [dates]`; u `cancel` piše `None`. Pozivaoč u svom callback handleru čita `context.user_data.pop("calendar_result", None)` i resetuje stanje. `handle_calendar_callback` NE vraća vrednost pozivaoču (asinhrono), već ga pozivaoč pokupi iz `calendar_result`.

- [ ] **Step 1: Izmeni calendar modul za rezultat protokol**

U `src/handlers/calendar.py`:
- U `done` grani: pre `return selected`, upiši `context.user_data["calendar_result"] = selected`.
- U `cancel` grani: `context.user_data["calendar_result"] = None`.
- Povratne vrednosti funkcije svodi na `bool` (True=obrađeno, False=ignoriši) — ukloni `None`/`list` povratke.

- [ ] **Step 2: Write the failing test**

U `tests/unit/test_calendar.py` dodati:

```python
def test_handle_done_writes_calendar_result(mocker):
    from src.handlers.calendar import handle_calendar_callback

    update = mocker.Mock()
    update.callback_query.data = "cal:tok:done"
    update.callback_query.answer = mocker.AsyncMock()
    update.effective_user.id = 1
    context = mocker.Mock()
    context.user_data = {
        "calendar": {
            "tok": {
                "mode": "single", "min_days": 1, "max_days": 31,
                "year": 2026, "month": 8,
                "selected": [__import__("datetime").date(2026, 8, 15)],
                "user_id": 1,
            }
        },
        "calendar_result": None,
    }
    import asyncio
    asyncio.run(handle_calendar_callback(update, context))
    assert context.user_data["calendar_result"] == [__import__("datetime").date(2026, 8, 15)]
```

- [ ] **Step 3: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_calendar.py -q`
Expected: FAIL — `calendar_result` nije postavljen.

- [ ] **Step 4: Implement rezultat protokol u calendar modulu**

U `src/handlers/calendar.py`, `done` grana:

```python
    if action == "done":
        selected = cal_state["selected"]
        if len(selected) < cal_state["min_days"]:
            await query.answer(f"Izaberite bar {cal_state['min_days']} dan(a).")
            return False
        selected.sort()
        context.user_data["calendar"].pop(token, None)
        context.user_data["calendar_result"] = selected
        return True
```

`cancel` grana:

```python
    if action == "cancel":
        context.user_data["calendar"].pop(token, None)
        context.user_data["calendar_result"] = None
        return True
```

- [ ] **Step 5: Poveži `/neradni_dan` sa kalendarom**

U `src/handlers/schedule_override.py`:

1. Dodaj import na vrhu: `from src.handlers.calendar import start_calendar`.
2. U `cmd_non_working_day`, zameni početni blok `if not context.args:` sa:

```python
    if not context.args:
        context.user_data["calendar_action"] = "non_working_day"
        await start_calendar(
            update, context, mode="single", title="Izaberite neradni dan:"
        )
        return
```

3. Dodaj novu funkciju:

```python
async def _handle_calendar_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    result = context.user_data.pop("calendar_result", None)
    context.user_data.pop("calendar_action", None)
    if result is None:
        await query.edit_message_text("Otkazano.")
        return
    d = result[0]
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
    reason = ""
    async with sm() as session:
        existing = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        existing_ov = existing.scalar_one_or_none()
        if existing_ov:
            existing_ov.is_closed = True
            existing_ov.start_time = None
            existing_ov.end_time = None
            existing_ov.reason = reason
        else:
            session.add(
                ScheduleOverride(
                    owner_id=owner_id, override_date=d, is_closed=True, reason=reason
                )
            )
        await session.commit()
    await query.edit_message_text(f"📅 {d.strftime('%d.%m.%Y')} označen kao neradni dan.")
```

4. Registruj u `src/bot/child/main.py` (pored `non_working_day_handler`):

```python
    app.add_handler(calendar_callback_handler)
    app.add_handler(
        CallbackQueryHandler(_handle_calendar_pick, pattern=r"^cal:")
    )
```

> **Napomena (važno):** `handle_calendar_callback` mora biti registrovana PRE `_handle_calendar_pick`, jer obe hvataju `^cal:`. Telegram poziva prvi handler čiji pattern odgovara. `handle_calendar_callback` obrađuje `nav`/`day`/`done`/`cancel` i postavlja `calendar_result`; `_handle_calendar_pick` onda obradi pritisak. Ali pošto oba hvataju isti callback, raspored je: prvo `calendar_callback_handler` (obrađuje i `done` — postavi rezultat), a `_handle_calendar_pick` se više ne poziva za `done` (prvi handler ga je potrošio). **Rešenje:** `_handle_calendar_pick` se poziva samo za `cancel` rezultat; za `done`, calendar modul postavi `calendar_result` i odmah edituje poruku (Task 2 Step 1: `done` grana edit-uje poruku „...primenjeno" preko `query.edit_message_text`). Alternativa: `_handle_calendar_pick` poziva `handle_calendar_callback` interno pa čita rezultat. **Izaberi jedno:** implementiraj `_handle_calendar_pick` tako da interno poziva `handle_calendar_callback(update, context)` pa onda čita `calendar_result`; a registruj samo `_handle_calendar_pick` (koji delegira). Ovo izbegava dupli CallbackQueryHandler na isti pattern.

**Finalna arhitektura Task 2:**
- U `src/handlers/calendar.py`: dodaj opcioni parametar `on_done: str | None = None` u `start_calendar` i `_render_calendar`, čime se poruka po pritisku `done` menja na `f"{title}\n\nPritisnite 'Primeni' ponovo da potvrdite."` — NE, jednostavnije: `done` samo postavi `calendar_result` i vrati `True`; poruku edit-uje `_handle_calendar_pick` na osnovu rezultata.
- `_handle_calendar_pick(update, context)` poziva `await handle_calendar_callback(update, context)`, pa čita `context.user_data.pop("calendar_result", None)`.
- U `main.py` registruj SAMO `_handle_calendar_pick` pod pattern `^cal:` (ne i `calendar_callback_handler` direktno), osim ako `calendar_callback_handler` već nije registrovan drugde — u tom slučaju `_handle_calendar_pick` NE sme da delega ako bi došlo do duplog odgovora. **Najbezbednije:** `_handle_calendar_pick` je jedini CallbackQueryHandler za `^cal:` i interno delegira na `handle_calendar_callback`.

- [ ] **Step 6: Write the failing test za cmd_non_working_day bez argumenata**

U `tests/unit/test_schedule_override.py`:

```python
def test_cmd_non_working_day_without_args_opens_calendar(mocker):
    from src.handlers.schedule_override import cmd_non_working_day

    update = mocker.Mock()
    update.effective_user.id = 1
    update.message.reply_text = mocker.AsyncMock()
    context = mocker.Mock()
    context.args = []
    context.user_data = {}
    import asyncio
    from src.handlers import calendar as cal_mod

    started = mocker.patch.object(cal_mod, "start_calendar", mocker.AsyncMock())
    asyncio.run(cmd_non_working_day(update, context))
    started.assert_awaited_once()
```

> Napomena: `cmd_non_working_day` ima `@require_owner` dekorator koji proverava vlasnika; test mora da postavi `context.user_data`/mocking dekoratora ili da pozove `cmd_non_working_day.__wrapped__`. Proveri kako postojeći test_schedule_override.py zove handler i prati isti uzorak.

- [ ] **Step 7: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/unit/test_schedule_override.py tests/unit/test_calendar.py -q`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add src/handlers/calendar.py src/handlers/schedule_override.py src/bot/child/main.py tests/
git commit -m "feat: use calendar picker for non-working day command"
```

---

### Task 3: Promocije — model i migracija

**Files:**
- Modify: `src/models/child.py` (dodati `Promotion` + `PromotionService`)
- Test: `tests/unit/test_models.py` (ako postoji) ili novi `tests/unit/test_promotion_model.py`

**Interfaces:**
- Produces:
  - `Promotion`: id, owner_id (FK), title (str), description (Text), start_date (Date), end_date (Date), discount_type (String(20): "percent"|"amount"|"fixed_price"), discount_value (Float), is_active (Bool), created_at (TimestampMixin).
  - `PromotionService`: promotion_id (FK), service_id (FK) — asocijativna tabela.
  - Veza `Promotion.services` (relationship preko `PromotionService`).

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_promotion_model.py`:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.models.base import Base
from src.models.child import Promotion, PromotionService


def test_promotion_model_columns():
    promo = Promotion(
        owner_id=1,
        title="Letnja akcija",
        description="10% na šišanje",
        start_date=__import__("datetime").date(2026, 8, 1),
        end_date=__import__("datetime").date(2026, 8, 31),
        discount_type="percent",
        discount_value=10.0,
        is_active=True,
    )
    assert promo.discount_type == "percent"
    assert promo.discount_value == 10.0


def test_promotion_service_association_columns():
    ps = PromotionService(promotion_id=1, service_id=2)
    assert ps.promotion_id == 1
    assert ps.service_id == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_promotion_model.py -q`
Expected: FAIL — `ImportError: cannot import name 'Promotion'`.

- [ ] **Step 3: Write minimal implementation**

U `src/models/child.py`, posle klase `Service`, dodati:

```python
class Promotion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "promotions"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), default="percent")
    discount_value: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    services = relationship(
        "Service",
        secondary="promotion_services",
        back_populates="promotions",
    )


class PromotionService(Base):
    __tablename__ = "promotion_services"

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id"), primary_key=True
    )
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), primary_key=True)
```

Dodati i na `Service` klasu (posle `employee_services` relationship):

```python
    promotions = relationship(
        "Promotion", secondary="promotion_services", back_populates="services"
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_promotion_model.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/models/child.py tests/unit/test_promotion_model.py
git commit -m "feat: add promotion and promotion_service models"
```

---

### Task 4: Promocija wizard — tekst, kalendar, umanjenje, usluge, potvrda

**Files:**
- Modify: `src/handlers/promotion.py` (kompletna izmena wizard-a)
- Modify: `src/bot/child/main.py` (registracija)
- Test: `tests/unit/test_promotion.py`

**Interfaces:**
- Consumes: `src.handlers.calendar.start_calendar`, `handle_calendar_callback`, `_build_month_view`, `_replace_token` (preko kalendara); `Service` model; `Promotion`, `PromotionService` model.
- Produces: `/promocija` vodi wizard; čuva `Promotion` sa izabranim uslugama.

Wizard koraci (stanje u `context.user_data["promo"]`):
1. `/promocija <tekst>` ili `/promocija` → poruka (tekst; ako prazan, pita).
2. Kalendar (mode=multi, min_days=2) za period.
3. Vrsta umanjenja: dugmad `discount:percent`, `discount:amount`, `discount:fixed_price`.
4. Vrednost: vlasnik unese broj (poruka) — parse.
5. Izbor usluga: lista iz DB sa checkbox toggle `svc:{id}` + „Primeni".
6. Potvrda: prikaz perioda, popusta, usluga → `promo_final_confirm` / `promo_final_cancel`.
7. Čuvanje u DB.

Callback protokoli (novi):
- `promo_cal_pick` — delegira kalendar
- `promo_discount:{type}`
- `promo_svc:{id}` (toggle)
- `promo_svc_done`
- `promo_final_confirm` / `promo_final_cancel`

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_promotion.py`, dodati test koji proverava da `/promocija` bez teksta traži tekst, a sa tekstom pokreće kalendar:

```python
def test_cmd_promotion_no_args_prompts_text(mocker):
    from src.handlers.promotion import cmd_promotion

    update = mocker.Mock()
    update.effective_user.id = 1
    update.message.reply_text = mocker.AsyncMock()
    context = mocker.Mock()
    context.args = []
    context.bot_data = {}
    context.user_data = {}
    import asyncio
    asyncio.run(cmd_promotion(update, context))
    update.message.reply_text.assert_awaited_once()
```

> `cmd_promotion` proverava `user.id != _get_owner_id(context)`; `_get_owner_id` čita `load_config(...)` — test mora da mock-uje `load_config` iz `src.handlers.promotion` da vrati `bot.owner_id = 1`. Pogledaj postojeći test_promotion.py za uzorak.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q`
Expected: FAIL (ako nova grana nedostaje) ili PASS (ako pokriva postojeću logiku).

- [ ] **Step 3: Rewrite `src/handlers/promotion.py`**

Kompletna zamena sadržaja (wizard + čuvanje):

```python
from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Owner, Promotion, PromotionService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


def _promo_state(context: ContextTypes.DEFAULT_TYPE) -> dict:
    return context.user_data.setdefault("promo", {})


async def cmd_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    if not context.args:
        await update.message.reply_text(
            "Koristi: /promocija <naslov>\nPrimer: /promocija Letnja akcija"
        )
        return

    title = " ".join(context.args)
    state = _promo_state(context)
    state.clear()
    state["title"] = title

    from src.handlers.calendar import start_calendar

    context.user_data["calendar_action"] = "promo_period"
    await start_calendar(
        update,
        context,
        mode="multi",
        title="Izaberite period promocije (početak i kraj, 2+ dana):",
        min_days=2,
        max_days=365,
    )


async def _pick_promo_period(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.handlers.calendar import handle_calendar_callback

    await handle_calendar_callback(update, context)
    result = context.user_data.pop("calendar_result", None)
    context.user_data.pop("calendar_action", None)
    if result is None:
        await update.callback_query.edit_message_text("Promocija otkazana.")
        context.user_data.pop("promo", None)
        return
    state = _promo_state(context)
    state["start_date"] = result[0]
    state["end_date"] = result[-1]
    buttons = [
        [InlineKeyboardButton("📉 Procenat (npr. 10%)", callback_data="promo_discount:percent")],
        [InlineKeyboardButton("💶 Fiksni iznos (npr. 5)", callback_data="promo_discount:amount")],
        [InlineKeyboardButton("🏷 Konkretna cena", callback_data="promo_discount:fixed_price")],
        [InlineKeyboardButton("❌ Otkazi", callback_data="promo_discount:cancel")],
    ]
    await update.callback_query.edit_message_text(
        "Izaberite vrstu umanjenja:", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def handle_promo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    data = query.data

    if data.startswith("promo_discount:"):
        await query.answer()
        d_type = data.split(":")[1]
        if d_type == "cancel":
            context.user_data.pop("promo", None)
            await query.edit_message_text("Promocija otkazana.")
            return
        state = _promo_state(context)
        state["discount_type"] = d_type
        await query.edit_message_text(
            "Unesite vrednost umanjenja (broj):\n"
            "• percent → procenat (npr. 10 = 10% niže)\n"
            "• amount → fiksan iznos (npr. 5 = 5 EUR niže)\n"
            "• fixed_price → nova cena (npr. 12 = 12 EUR)"
        )
        return

    if data == "promo_svc_done":
        await query.answer()
        state = _promo_state(context)
        service_ids = state.get("service_ids", [])
        if not service_ids:
            await query.answer("Izaberite bar jednu uslugu.")
            return
        await _confirm_promotion(query, context, state)
        return

    if data == "promo_svc:":
        await query.answer()
        return

    if data.startswith("promo_svc:"):
        await query.answer()
        svc_id = int(data.split(":")[1])
        state = _promo_state(context)
        ids = state.setdefault("service_ids", [])
        if svc_id in ids:
            ids.remove(svc_id)
        else:
            ids.append(svc_id)
        await _render_service_picker(query, context, state)
        return

    if data == "promo_final_confirm":
        await query.answer()
        await _save_promotion(update, context)
        return

    if data == "promo_final_cancel":
        await query.answer()
        context.user_data.pop("promo", None)
        await query.edit_message_text("Promocija otkazana.")
        return


async def _render_service_picker(query, context, state) -> None:
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_obj.id, Service.is_active)
        )
        services = result.scalars().all()
    selected = set(state.get("service_ids", []))
    buttons = []
    for s in services:
        mark = "✅ " if s.id in selected else ""
        buttons.append(
            [InlineKeyboardButton(f"{mark}{s.name}", callback_data=f"promo_svc:{s.id}")]
        )
    buttons.append([InlineKeyboardButton("✅ Primeni", callback_data="promo_svc_done")])
    buttons.append([InlineKeyboardButton("❌ Otkazi", callback_data="promo_discount:cancel")])
    await query.edit_message_text(
        "Izaberite usluge za promociju:", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def _confirm_promotion(query, context, state) -> None:
    start_s = state["start_date"].strftime("%d.%m.%Y")
    end_s = state["end_date"].strftime("%d.%m.%Y")
    d_type = state["discount_type"]
    value = state.get("discount_value", 0)
    buttons = [
        [InlineKeyboardButton("✅ Potvrdi", callback_data="promo_final_confirm")],
        [InlineKeyboardButton("❌ Otkazi", callback_data="promo_final_cancel")],
    ]
    await query.edit_message_text(
        f"📢 Promocija:\n"
        f"Naslov: {state['title']}\n"
        f"Period: {start_s} — {end_s}\n"
        f"Umanjenje: {d_type} ({value})\n"
        f"Usluge: {len(state.get('service_ids', []))}",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def _save_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    state = _promo_state(context)
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
        promo = Promotion(
            owner_id=owner_obj.id,
            title=state["title"],
            description="",
            start_date=state["start_date"],
            end_date=state["end_date"],
            discount_type=state["discount_type"],
            discount_value=float(state.get("discount_value", 0)),
            is_active=True,
        )
        session.add(promo)
        await session.flush()
        for svc_id in state.get("service_ids", []):
            session.add(PromotionService(promotion_id=promo.id, service_id=svc_id))
        await session.commit()
    context.user_data.pop("promo", None)
    await query.edit_message_text(
        f"✅ Promocija sačuvana:\n{state['title']}\n"
        f"Period: {state['start_date'].strftime('%d.%m.%Y')} — {state['end_date'].strftime('%d.%m.%Y')}"
    )


# Prijem vrednosti umanjenja putem tekst poruke
async def _handle_promo_value_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    state = _promo_state(context)
    if "discount_type" not in state:
        return
    try:
        value = float(update.message.text.strip().replace(",", "."))
    except ValueError:
        await update.message.reply_text("Unesite broj.")
        return
    state["discount_value"] = value
    await _render_service_picker(update.message, context, state)


promotion_handler = CommandHandler("promocija", cmd_promotion)
promotion_callback_handler = CallbackQueryHandler(
    handle_promo_callback, pattern=r"^promo_"
)
promo_period_callback_handler = CallbackQueryHandler(_pick_promo_period, pattern=r"^cal:")
promo_value_message_handler = None  # registruje se kao MessageHandler u main.py
```

> **Napomena:** `_handle_promo_value_message` mora da registruje MessageHandler za tekst kad je u stanju `discount_type` postavljen ali `discount_value` nije. Ovo se radi u `main.py` kao `MessageHandler(filters.TEXT & ~filters.COMMAND, _handle_promo_value_message)`. Ali to bi presrelo sve tekst poruke — zato funkcija proverava stanje i vraća `None` ako nije u promo wizard-u (prvi red funkcije to radi). Pošto postojeći MessageHandler za tekst već postoji, najjednostavnije je dodati proveru promo stanja na POČETKU tog postojećeg teksta-handlera (gde god je `_dispatch_text` ili sl.) — vidi Task 6. Za sada, registruj kao dodatni MessageHandler iznad postojećeg.

- [ ] **Step 4: Run tests**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q`
Expected: PASS.

- [ ] **Step 5: Registruj u main.py**

U `src/bot/child/main.py`, pored postojećih:

```python
    app.add_handler(promo_period_callback_handler)   # pattern ^cal:
    app.add_handler(promotion_callback_handler)      # pattern ^promo_
```

> **Napomena:** `promo_period_callback_handler` hvata `^cal:` i delega na `handle_calendar_callback`. Ali `_handle_calendar_pick` iz Task 2 takođe hvata `^cal:`. Dva CallbackQueryHandler-a sa istim pattern-om: Telegram ih poziva redom dok neki ne vrati odgovor; bezbednije je da **jedan** handler `^cal:` interno razgrana po `calendar_action`. Zato: u `main.py` registruj JEDAN `CallbackQueryHandler` pod `^cal:` koji zove `_handle_calendar_pick` (Task 2), a unutar njega razgranaj po `context.user_data["calendar_action"]` na `non_working_day` ili `promo_period`. Prilagodi `_handle_calendar_pick` iz Task 2 da to radi, ili dodaj razgranavanje u samom `_pick_promo_period`. **Finalno:** `_handle_calendar_pick` interno poziva `handle_calendar_callback`, pa čita `calendar_result`; zatim po `calendar_action` zove `_pick_promo_period(update, context)` ili obrađuje neradni dan. Implementiraj ovo kao jedinstven callback router u Task 5 (refaktor).

- [ ] **Step 6: Commit**

```bash
git add src/handlers/promotion.py src/bot/child/main.py tests/unit/test_promotion.py
git commit -m "feat: promotion wizard with period, discount and services"
```

---

### Task 5: Jedinstveni kalendar callback router

**Files:**
- Modify: `src/handlers/calendar.py` (dodati `route_calendar_callback`)
- Modify: `src/handlers/schedule_override.py` (koristiti router)
- Modify: `src/handlers/promotion.py` (koristiti router)
- Modify: `src/bot/child/main.py` (jedan CallbackQueryHandler za `^cal:`)
- Test: `tests/unit/test_calendar.py`

**Interfaces:**
- Produces: `route_calendar_callback(update, context) -> None` — razgranava po `context.user_data["calendar_action"]` i zove odgovarajući picker.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_calendar.py`:

```python
def test_route_dispatches_by_calendar_action(mocker):
    from src.handlers.calendar import route_calendar_callback
    import src.handlers.calendar as cal

    update = mocker.Mock()
    context = mocker.Mock()
    context.user_data = {"calendar_action": "non_working_day"}
    cal.handle_calendar_callback = mocker.AsyncMock()
    import asyncio
    asyncio.run(route_calendar_callback(update, context))
    cal.handle_calendar_callback.assert_awaited_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_calendar.py -q`
Expected: FAIL — `route_calendar_callback` ne postoji.

- [ ] **Step 3: Implement router**

U `src/handlers/calendar.py`:

```python
async def route_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    action = context.user_data.get("calendar_action")
    if action == "non_working_day":
        from src.handlers.schedule_override import _handle_calendar_pick

        await _handle_calendar_pick(update, context)
    elif action == "promo_period":
        from src.handlers.promotion import _pick_promo_period

        await _pick_promo_period(update, context)
    else:
        await handle_calendar_callback(update, context)
```

- [ ] **Step 4: Refaktor `_handle_calendar_pick` i `_pick_promo_period` da NE delega na `handle_calendar_callback`**

U `src/handlers/schedule_override.py` `_handle_calendar_pick` — skini poziv `handle_calendar_callback`, ostavi samo čitanje `calendar_result` i kreiranje override (od Task 2). U `src/handlers/promotion.py` `_pick_promo_period` — skini poziv `handle_calendar_callback`, ostavi samo čitanje `calendar_result` i prikaz vrste umanjenja.

- [ ] **Step 5: Registruj jedan handler u main.py**

U `src/bot/child/main.py` zameni dotadašnje `^cal:` registracije (Task 2 + Task 4) sa jednom:

```python
    from src.handlers.calendar import route_calendar_callback

    app.add_handler(CallbackQueryHandler(route_calendar_callback, pattern=r"^cal:"))
```

- [ ] **Step 6: Run tests**

Run: `.venv/bin/pytest tests/unit/test_calendar.py tests/unit/test_schedule_override.py tests/unit/test_promotion.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add src/handlers/calendar.py src/handlers/schedule_override.py src/handlers/promotion.py src/bot/child/main.py tests/
git commit -m "refactor: single calendar callback router"
```

---

### Task 6: Klijentska vidljivost promocije

**Files:**
- Modify: `src/handlers/guidance.py` (start/help prikaz aktivnih promocija) ili gde se klijentu prikazuje početni meni
- Modify: `src/bot/child/handlers.py` (početni meni / start za klijenta)
- Test: `tests/unit/test_promotion.py` (ili `test_guidance.py`)

**Interfaces:**
- Consumes: `Promotion` model.
- Produces: `_get_active_promotions(sm, owner_id, on_date=None) -> list[Promotion]` — pomoćna funkcija (u `src/handlers/promotion.py`), vraća aktivne promocije (is_active, start_date<=on_date<=end_date).
- Ponašanje: kad klijent uđe (start/help/booking), ako postoji aktivna promocija za danas, prikazuje se poruka sa listom promocija.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_promotion.py`:

```python
def test_get_active_promotions_filters_by_date(mocker):
    from src.handlers.promotion import _get_active_promotions
    from datetime import date

    promo = mocker.Mock()
    promo.start_date = date(2026, 8, 1)
    promo.end_date = date(2026, 8, 31)
    promo.is_active = True
    sm = mocker.Mock()
    session = mocker.AsyncMock()
    session.execute.return_value.scalars.return_value.all.return_value = [promo]
    sm().__aenter__.return_value = session
    import asyncio
    res = asyncio.run(_get_active_promotions(sm, owner_id=1, on_date=date(2026, 8, 15)))
    assert res == [promo]
    res2 = asyncio.run(_get_active_promotions(sm, owner_id=1, on_date=date(2026, 9, 15)))
    assert res2 == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q -k "active_promotions"`
Expected: FAIL — funkcija ne postoji.

- [ ] **Step 3: Implement `_get_active_promotions`**

U `src/handlers/promotion.py`:

```python
async def _get_active_promotions(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    on_date: date | None = None,
) -> list[Promotion]:
    if not sm:
        return []
    day = on_date or date.today()
    async with sm() as session:
        result = await session.execute(
            select(Promotion)
            .where(
                Promotion.owner_id == owner_id,
                Promotion.is_active.is_(True),
                Promotion.start_date <= day,
                Promotion.end_date >= day,
            )
            .order_by(Promotion.end_date)
        )
        return list(result.scalars().all())
```

- [ ] **Step 4: Poveži u start/help**

U `src/handlers/guidance.py` `cmd_help` (ili u klijentski start handler), pre prikaza menija, učitaj aktivne promocije i dodaj u poruku. Primer u `cmd_help`:

```python
async def _append_promotions_text(context, text: str, role: str) -> str:
    if role != "client":
        return text
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return text
    from src.handlers.promotion import _get_active_promotions

    promos = await _get_active_promotions(sm, owner_id)
    if not promos:
        return text
    lines = ["", "📢 AKTIVNE PROMOCIJE:", ""]
    for p in promos:
        period = f"{p.start_date.strftime('%d.%m')} — {p.end_date.strftime('%d.%m')}"
        lines.append(f"• {p.title} ({period})")
    return text + "\n".join(lines)
```

I pozovi je u `cmd_help` posle formiranja `menu["title"]`, pre `reply_text`. Prilagodi poziciju uključivanja prema stvarnom klijentskom flow-u (grep `CLIENT_KEYBOARD` u `src/bot/child/handlers.py` — klijentski početni meni; ako je tamo, ubaci i tamo).

- [ ] **Step 5: Run tests**

Run: `.venv/bin/pytest tests/unit/test_promotion.py tests/unit/test_guidance.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/promotion.py src/handlers/guidance.py src/bot/child/handlers.py tests/
git commit -m "feat: show active promotions to clients"
```

---

### Task 7: Promo cena u booking konfirmaciji

**Files:**
- Modify: `src/handlers/booking/booking_utils.py` (prikaz cene u konfirmaciji)
- Modify: `src/handlers/booking/booking_core.py` (`_confirm_booking` — čuvanje promo cene)
- Modify: `src/handlers/booking/queries.py` (ili nova funkcija) — `_get_promo_price_for_service`
- Test: `tests/unit/test_booking.py`, `tests/unit/test_promotion.py`

**Interfaces:**
- Consumes: `Promotion`, `PromotionService`; `_get_active_promotions`.
- Produces: `_get_promo_price_for_service(sm, owner_id, service_id, on_date) -> float | None` — vraća promo cenu ako usluga ima aktivnu promociju, inače `None`.
  - percent: `price * (1 - discount_value/100)`
  - amount: `max(0, price - discount_value)`
  - fixed_price: `discount_value`

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_promotion.py`:

```python
def test_compute_promo_price():
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(20.0, "percent", 10.0) == 18.0
    assert _compute_promo_price(20.0, "amount", 5.0) == 15.0
    assert _compute_promo_price(20.0, "fixed_price", 12.0) == 12.0


def test_compute_promo_price_never_negative():
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(3.0, "amount", 10.0) == 0.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q -k "promo_price"`
Expected: FAIL — `_compute_promo_price` ne postoji.

- [ ] **Step 3: Implement `_compute_promo_price` i `_get_promo_price_for_service`**

U `src/handlers/promotion.py`:

```python
def _compute_promo_price(price: float, discount_type: str, discount_value: float) -> float:
    if discount_type == "percent":
        return round(price * (1 - discount_value / 100.0), 2)
    if discount_type == "amount":
        return max(0.0, round(price - discount_value, 2))
    if discount_type == "fixed_price":
        return round(discount_value, 2)
    return price


async def _get_promo_price_for_service(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    service_id: int,
    on_date: date | None = None,
) -> float | None:
    if not sm:
        return None
    promos = await _get_active_promotions(sm, owner_id, on_date=on_date)
    if not promos:
        return None
    async with sm() as session:
        promo_ids = [p.id for p in promos]
        result = await session.execute(
            select(PromotionService.service_id).where(
                PromotionService.promotion_id.in_(promo_ids),
                PromotionService.service_id == service_id,
            )
        )
        matched = result.all()
    if not matched:
        return None
    promo = promos[0]
    price = float(service_price)  # potrebno; proslediti ili dohvatiti
    return _compute_promo_price(price, promo.discount_type, promo.discount_value)
```

> `service_price` mora biti poznata — izmeni potpis da prihvata `service_price: float`:

```python
async def _get_promo_price_for_service(
    sm, owner_id, service_id, service_price: float, on_date: date | None = None
) -> float | None:
```

- [ ] **Step 4: Poveži u booking konfirmaciju**

U `src/handlers/booking/booking_utils.py` `_show_confirmation` — dohvati promo cenu i prikaži je:

```python
async def _show_confirmation(query, context) -> None:
    service = context.user_data["selected_service"]
    slot = context.user_data["selected_slot"]
    loc_name = context.user_data.get("selected_location")
    price = service.price
    promo_price = context.user_data.get("promo_price")
    if promo_price is not None:
        price = promo_price
    lines = [
        "Potvrda zakazivanja:",
        "",
        f"Usluga: {service.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {price}€",
    ]
    if promo_price is not None and promo_price != service.price:
        lines.append(f"🔥 Promo cena (ušteda {round(service.price - promo_price, 2)}€)")
    if loc_name:
        lines.append(f"Lokacija: {loc_name}")
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    await query.edit_message_text("\n".join(lines), reply_markup=_build_confirm_keyboard())
```

Gde se `selected_slot` bira (u `booking_core.py` `slot:` grana), dohvati promo cenu:

```python
    if data.startswith("slot:"):
        # ... postojeći kod bira slot ...
        slot = ...  # postojeći
        context.user_data["selected_slot"] = slot
        sm = context.bot_data.get("_sessionmaker")
        service_item = context.user_data["selected_service"]
        db_svc_id = ...  # dohvati Service.id iz DB po imenu
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        owner = ...  # dohvati Owner.id
        from src.handlers.promotion import _get_promo_price_for_service

        promo_price = await _get_promo_price_for_service(
            sm, owner.id, db_svc_id, service_item.price, on_date=slot.day
        )
        context.user_data["promo_price"] = promo_price
        await _booking._show_confirmation(query, context)
        return
```

> Tačnu lokaciju i promenljive (slot grana, dohvatanje `db_svc_id`, `owner.id`) proveri u `booking_core.py` (grane za `slot:`); prati postojeći tok dohvatanja `Service`/`Owner` kao u `_confirm_booking` (linije ~214–260).

U `_confirm_booking`, pri čuvanju `update_client_history` (linija ~279), koristi promo cenu:

```python
        promo_price = context.user_data.get("promo_price")
        paid_price = promo_price if promo_price is not None else service_item.price
        await _booking.update_client_history(
            session,
            owner.id,
            user.id if user else None,
            user.full_name if user else "",
            "",
            paid_price,
        )
```

- [ ] **Step 5: Run tests**

Run: `.venv/bin/pytest tests/unit/test_booking.py tests/unit/test_promotion.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/handlers/promotion.py src/handlers/booking/booking_utils.py src/handlers/booking/booking_core.py tests/
git commit -m "feat: apply promotion price at booking confirmation"
```

---

### Task 8: Ceo suite + lint + restart bota

**Files:**
- nema izmena koda

**Interfaces:**
- Consumes: Task 1–7.

- [ ] **Step 1: Run full test suite**

Run: `.venv/bin/pytest tests/unit -q`
Expected: 1300+ passed, 6 skipped, 0 failed.

- [ ] **Step 2: Run lint**

Run: `.venv/bin/ruff check src tests`
Expected: No errors.

- [ ] **Step 3: Restart child bota**

Restart po `setsid` + `disown` pattern; env iz `/tmp/opencode/keys.json`; log `/tmp/child_frizer.log`. Potvrdi „Application started", 0 grešaka. Proveri da su nove tabele `promotions`/`promotion_services` kreirane u shemi `frizer_e276ed25` (psql `\dt` ili upit).

- [ ] **Step 4: Verify live**

1. `/neradni_dan` → kalendar → klikni dan → „Primeni" → poruka potvrde.
2. `/promocija Test akcija` → kalendar (2+ dana) → vrsta umanjenja → vrednost → usluge → potvrdi.
3. Klijent uđe u bot → vidi „📢 AKTIVNE PROMOCIJE".
4. Klijent zakazuje uslugu sa promocijom → konfirmacija pokazuje promo cenu.

- [ ] **Step 5: Commit (ako ima nekomitovanih promena)**

```bash
git status
git log --oneline -10
```

Očekivano: 7 commita (Task 1–7), stablo čisto.

---

## Self-Review

- **Spec coverage:** Calendar picker (spec sekcija 1) = Task 1–2, 5. `/neradni_dan` = Task 2. Promocije model (sekcija 3) = Task 3. Wizard sa svim vrstama umanjenja (sekcija Odluke 4) = Task 4. Izabrane usluge (Odluka 5) = Task 4/7. Klijentska vidljivost + nestajanje (Odluke 2–3) = Task 6. Automatska promo cena (Odluka 6) = Task 7. ✓
- **Placeholder scan:** Task 2 Step 6 i Task 7 Step 4 sadrže „gde tačno / prilagodi" uputstva jer zavise od stvarnih imena promenljivih u postojećim fajlovima; ključni kod je dat. Task 4 Step 3 sadrži napomenu o MessageHandler-u koja se rešava u Task 6. ✓
- **Type consistency:** `_get_active_promotions(sm, owner_id, on_date)` i `_compute_promo_price(price, type, value)` konzistentni kroz Task 6–7. `Promotion.discount_type` vrednosti `percent|amount|fixed_price` konzistentne u Task 3–7. `_handle_calendar_pick` i `_pick_promo_period` čitaju `calendar_result` posle router-a (Task 5). ✓
