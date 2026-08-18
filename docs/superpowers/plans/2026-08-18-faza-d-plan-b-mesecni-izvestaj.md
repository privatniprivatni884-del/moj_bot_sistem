# Faza D — Plan B: D-7 Client metrics u mesečni izveštaj Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mesečni izveštaj (father `MonthlyReport`) dobija metrike: broj pitanja, broj odgovora, `clients_with_bookings`, `clients_with_cancellations`, `cancellation_rate` i `visited_not_booked` — agregirane po botu za mesec.

**Architecture:** Pored postojeće `DailyReport` agregacije, `_aggregate_and_save` poziva novi `compute_monthly_metrics(sm, bot_id, start, end)` (novi modul `src/services/monthly_metrics.py`) koji u JEDNOJ sesiji: (1) prebroji `BotQuestion` (total/answered) za bot u mesecu, (2) izvuče `BotEvent` redove za bot u mesecu i prosledi ih postojećim čistim funkcijama `aggregate_client_metrics`/`aggregate_visit_metrics` (izgrađe u Plan A — nema dupliranja logike), pa izvuče per-bot unos. Nove kolone na `MonthlyReport` se dodaju kroz već postojeći guarded-ALTER mehanizam u father `_init_db` (jer `create_all` ne dodaje kolone na postojeće tabele).

**Tech Stack:** SQLAlchemy async, aiohttp (father), pytest + pytest-asyncio (auto), ruff.

## Global Constraints

- Kući red: novi `.py` fajl ≤400 linija; `ruff check src/ tests/` čist; ceo suite zelen; coverage ≥90%.
- Pre-commit hook `kucni-red` zahteva `ruff` na PATH — izvršavati kroz venv: `PATH="$PWD/.venv/bin:$PATH" git commit ...`.
- Rad se odvija u git worktree-u; venv je u glavnom repou, NE u worktree-u. Uvek koristi:
  `PY=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python`
  i za commit/ruff: `PATH="/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH"`
- `bot_id` iz `BotRegistry.bot_id`; month string `f"{year}-{month:02d}"`.
- Period meseca po `created_at` (UTC), `[start 00:00, end 23:59]`.
- Srpski tekstovi u korisničkim porukama izveštaja; identifikatori/ključevi na engleskom.
- TDD: test prvo, potvrdi da pada, pa implementacija, pa zelen.
- `cancellation_rate` u koloni = `cancelled_clients / booked_clients` (Float, može biti `None`); u poruci se prikazuje kao procenat (`{rate:.1%}`), `None` → `—`.

---

### Task 1: `MonthlyReport` kolone + father guarded-ALTER

**Files:**
- Modify: `src/models/father.py` (klasa `MonthlyReport`, linije 120-129)
- Modify: `src/bot/father.py` (`_init_db` guarded-ALTER lista, linije ~82-95)
- Test: `tests/unit/test_monthly_report.py` (postojeći test ne puca — proveri)

**Interfaces:**
- Produces: `MonthlyReport` dobija atribute `questions_total`, `questions_answered`, `clients_with_bookings`, `clients_with_cancellations`, `cancellation_rate` (Float|None), `visited_not_booked` — svi default 0 osim `cancellation_rate` (default None).
- Produces: father `_init_db` dodaje te kolone na postojeću tabelu `monthly_reports` preko guarded ALTER-a (SVE kolone osim `cancellation_rate`/`visited_not_booked` su NOT NULL default — koristi `INTEGER`/`FLOAT` sa `DEFAULT` da postojeći redovi ne puknu).

- [ ] **Step 1: Write the failing test** (dodaje se kolona u model)

Add test to `tests/unit/test_monthly_report.py`:

```python
def test_monthly_report_has_metric_columns():
    cols = {c.name for c in MonthlyReport.__table__.columns}
    for name in (
        "questions_total",
        "questions_answered",
        "clients_with_bookings",
        "clients_with_cancellations",
        "cancellation_rate",
        "visited_not_booked",
    ):
        assert name in cols, name
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$PY -m pytest tests/unit/test_monthly_report.py::test_monthly_report_has_metric_columns --no-cov -q`
Expected: FAIL — `AssertionError` jer kolone ne postoje. (`MonthlyReport` je već import-ovan u test fajlu — `from src.models.father import BotRegistry, MonthlyReport` na vrhu.)

- [ ] **Step 3: Implement model columns**

Modify `src/models/father.py` klasu `MonthlyReport`:

```python
class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    returning_clients: Mapped[int] = mapped_column(Integer, default=0)

    questions_total: Mapped[int] = mapped_column(Integer, default=0)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_bookings: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_cancellations: Mapped[int] = mapped_column(Integer, default=0)
    cancellation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    visited_not_booked: Mapped[int] = mapped_column(Integer, default=0)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$PY -m pytest tests/unit/test_monthly_report.py::test_monthly_report_has_metric_columns --no-cov -q`
Expected: PASS

- [ ] **Step 5: Wire guarded-ALTER in father `_init_db`**

Modify `src/bot/father.py` u `_init_db`, u postojeću for-petlju nad `(table, col, coltype)` tuple-ovima, dodaj:

```python
            ("monthly_reports", "questions_total", "INTEGER"),
            ("monthly_reports", "questions_answered", "INTEGER"),
            ("monthly_reports", "clients_with_bookings", "INTEGER"),
            ("monthly_reports", "clients_with_cancellations", "INTEGER"),
            ("monthly_reports", "cancellation_rate", "FLOAT"),
            ("monthly_reports", "visited_not_booked", "INTEGER"),
```

Ostaje unutar postojeće petlje — izračunava `column_exists` iz `information_schema.columns` i radi `ALTER TABLE {schema}.{table} ADD COLUMN {col} {coltype}` samo ako ne postoji. (Koristi `INTEGER`/`FLOAT` bez NOT NULL da postojeći redovi ne puknu; model default-i samo primenjuju na insert.)

- [ ] **Step 6: Run existing monthly tests to confirm no regression**

Run: `$PY -m pytest tests/unit/test_monthly_report.py --no-cov -q`
Expected: svi postojeći testovi prolaze

- [ ] **Step 7: Commit**

```bash
git add src/models/father.py src/bot/father.py tests/unit/test_monthly_report.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): MonthlyReport kolone za metrike + guarded ALTER u _init_db"
```

---

### Task 2: `src/services/monthly_metrics.py` — `compute_monthly_metrics`

**Files:**
- Create: `src/services/monthly_metrics.py`
- Test: `tests/unit/test_monthly_metrics.py`

**Interfaces:**
- Consumes: `aggregate_client_metrics` i `_parse_payload` iz `src.father.client_metrics`; `aggregate_visit_metrics` iz `src.father.visit_metrics`; `BotQuestion`, `BotEvent` iz `src.models.father`.
- Produces:
  - `compute_monthly_metrics(sm, bot_id: str, start: date, end: date) -> dict` — async; vraća `{"questions_total": int, "questions_answered": int, "clients_with_bookings": int, "clients_with_cancellations": int, "cancellation_rate": float|None, "visited_not_booked": int}`.

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_monthly_metrics.py`:

```python
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from src.models.father import BotQuestion
from src.services.monthly_metrics import compute_monthly_metrics


def _scalar_result(value):
    r = MagicMock()
    r.return_value = value
    # session.scalar(...) -> value
    return value


class TestComputeMonthlyMetrics:
    async def test_aggregates_all_metrics_for_bot(self):
        # session.scalar -> question counts; session.execute -> BotEvent rows
        events = [
            ("frizer-1", "appointment_booked", {"client_telegram_id": 1}),
            ("frizer-1", "appointment_booked", {"client_telegram_id": 2}),
            ("frizer-1", "appointment_cancelled", {"client_telegram_id": 1}),
            ("frizer-1", "client_visit", {"client_telegram_id": 3}),
        ]
        ev_result = MagicMock()
        ev_result.all.return_value = [
            (b, t, json.dumps(p)) for b, t, p in events
        ]

        session = AsyncMock()
        session.scalar = AsyncMock(side_effect=[6, 4])  # total_q, answered_q
        session.execute = AsyncMock(return_value=ev_result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_monthly_metrics(
            sm, "frizer-1", date(2026, 8, 1), date(2026, 8, 31)
        )
        assert metrics == {
            "questions_total": 6,
            "questions_answered": 4,
            "clients_with_bookings": 2,
            "clients_with_cancellations": 1,
            "cancellation_rate": 0.5,
            "visited_not_booked": 1,
        }

    async def test_zero_metrics_when_no_events(self):
        ev_result = MagicMock()
        ev_result.all.return_value = []
        session = AsyncMock()
        session.scalar = AsyncMock(side_effect=[0, 0])
        session.execute = AsyncMock(return_value=ev_result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_monthly_metrics(
            sm, "frizer-1", date(2026, 8, 1), date(2026, 8, 31)
        )
        assert metrics["clients_with_bookings"] == 0
        assert metrics["cancellation_rate"] is None
        assert metrics["visited_not_booked"] == 0
        assert metrics["questions_total"] == 0
```

(Napomena: `cancellation_rate` = `cancelled_clients(1) / booked_clients(2)` = `0.5`; `visited_not_booked` = visited{3} − booked{1,2} = 1.)

- [ ] **Step 2: Run test to verify it fails**

Run: `$PY -m pytest tests/unit/test_monthly_metrics.py --no-cov -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.services.monthly_metrics'`

- [ ] **Step 3: Write minimal implementation**

Create `src/services/monthly_metrics.py`:

```python
from __future__ import annotations

from datetime import date, datetime, time, timezone

from sqlalchemy import func, select

from src.father.client_metrics import (
    _parse_payload,
    aggregate_client_metrics,
)
from src.father.visit_metrics import aggregate_visit_metrics
from src.models.father import BotEvent, BotQuestion

ALL_EVENTS = (
    "appointment_booked",
    "appointment_cancelled",
    "client_visit",
)


def _per_bot_entry(per_bot: list[dict], bot_id: str) -> dict | None:
    for entry in per_bot:
        if entry["bot_id"] == bot_id:
            return entry
    return None


async def compute_monthly_metrics(sm, bot_id: str, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        questions_total = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )
        questions_answered = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.answered.is_(True),
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )

        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.bot_id == bot_id,
                BotEvent.event_type.in_(ALL_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [
            (b, t, _parse_payload(p))
            for b, t, p in result.all()
        ]

    client_entry = _per_bot_entry(aggregate_client_metrics(rows)["per_bot"], bot_id)
    visit_entry = _per_bot_entry(aggregate_visit_metrics(rows)["per_bot"], bot_id)

    return {
        "questions_total": int(questions_total),
        "questions_answered": int(questions_answered),
        "clients_with_bookings": client_entry["clients_with_bookings"] if client_entry else 0,
        "clients_with_cancellations": client_entry["clients_with_cancellations"] if client_entry else 0,
        "cancellation_rate": client_entry["cancellation_rate"] if client_entry else None,
        "visited_not_booked": visit_entry["visited_not_booked"] if visit_entry else 0,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$PY -m pytest tests/unit/test_monthly_metrics.py --no-cov -q`
Expected: PASS (2 tests)

- [ ] **Step 5: Ruff**

Run: `"$PY" -m ruff check src/services/monthly_metrics.py tests/unit/test_monthly_metrics.py`
Expected: "All checks passed!"

- [ ] **Step 6: Commit**

```bash
git add src/services/monthly_metrics.py tests/unit/test_monthly_metrics.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): compute_monthly_metrics agregacija za mesecni izvestaj"
```

---

### Task 3: Ugradi u `_aggregate_and_save` + `_format_report`

**Files:**
- Modify: `src/services/monthly_report.py`
- Test: `tests/unit/test_monthly_report.py`

**Interfaces:**
- Consumes: `compute_monthly_metrics` iz Task 2; `MonthlyReport` kolone iz Task 1.
- Produces: `_aggregate_and_save` popunjava nove kolone; `_format_report` prikazuje metrike.

- [ ] **Step 1: Write the failing tests** (dodaje se u `tests/unit/test_monthly_report.py`)

```python
def test_format_report_shows_metrics():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 48
    report.total_revenue = 38400.0
    report.new_clients = 12
    report.returning_clients = 36
    report.questions_total = 9
    report.questions_answered = 7
    report.clients_with_bookings = 20
    report.clients_with_cancellations = 5
    report.cancellation_rate = 0.25
    report.visited_not_booked = 6

    text = _format_report(report, "Salon Ana")
    assert "Pitanja: 9 (odgovoreno 7)" in text
    assert "Klijenata sa zakazivanjem: 20" in text
    assert "Klijenata sa otkazom: 5" in text
    assert "Stopa otkaza: 25.0%" in text
    assert "Ušli, nisu zakazali: 6" in text


def test_format_report_cancellation_rate_none_uses_dash():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 0
    report.total_revenue = 0.0
    report.new_clients = 0
    report.returning_clients = 0
    report.questions_total = 0
    report.questions_answered = 0
    report.clients_with_bookings = 0
    report.clients_with_cancellations = 0
    report.cancellation_rate = None
    report.visited_not_booked = 0

    text = _format_report(report, "Salon Ana")
    assert "Stopa otkaza: —" in text
```

Azuriraj postojeći `test_format_report` da postavi nove atribute (MagicMock `spec=MonthlyReport` će auto-kreirati nove kolone, ali `_format_report` čita `cancellation_rate` itd. — postavi ih eksplicitno da izbegne MagicMock repr u stringu):

```python
def test_format_report():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 48
    report.total_revenue = 38400.0
    report.new_clients = 12
    report.returning_clients = 36
    report.questions_total = 0
    report.questions_answered = 0
    report.clients_with_bookings = 0
    report.clients_with_cancellations = 0
    report.cancellation_rate = None
    report.visited_not_booked = 0

    text = _format_report(report, "Salon Ana")
    assert "MESEČNI IZVEŠTAJ" in text
    assert "Salon Ana" in text
    assert "48" in text
    assert "38400" in text
    assert "12" in text
    assert "36" in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$PY -m pytest tests/unit/test_monthly_report.py --no-cov -q`
Expected: FAIL — `_format_report` ne ispisuje nove metrike (AssertionError).

- [ ] **Step 3: Implement**

Modify `src/services/monthly_report.py`:

Import `compute_monthly_metrics` na vrhu:

```python
from src.services.monthly_metrics import compute_monthly_metrics
```

Zameni `_format_report`:

```python
def _format_report(report: MonthlyReport, business_name: str) -> str:
    rate = f"{report.cancellation_rate:.1%}" if report.cancellation_rate is not None else "—"
    return (
        f"📊 *MESEČNI IZVEŠTAJ* — {business_name}\n"
        f"Period: {report.month}\n\n"
        f"📈 Statistika:\n"
        f"  Ukupno termina: {report.total_appointments}\n"
        f"  Novih klijenata: {report.new_clients}\n"
        f"  Povratnih klijenata: {report.returning_clients}\n\n"
        f"💬 Pitanja: {report.questions_total} (odgovoreno {report.questions_answered})\n"
        f"  Klijenata sa zakazivanjem: {report.clients_with_bookings}\n"
        f"  Klijenata sa otkazom: {report.clients_with_cancellations}\n"
        f"  Stopa otkaza: {rate}\n"
        f"  Ušli, nisu zakazali: {report.visited_not_booked}\n\n"
        f"💰 Prihod: {report.total_revenue:.0f} RSD"
    )
```

Modify `_aggregate_and_save` — izracunaj date granice i pozovi `compute_monthly_metrics` posle existence check-a, pre kreiranja `report`:

```python
    month_str = f"{year}-{month:02d}"
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(MonthlyReport).where(
                MonthlyReport.bot_id == bot.bot_id,
                MonthlyReport.month == month_str,
            )
        )
        if existing.scalar_one_or_none():
            logger.info("Monthly report for %s/%s already exists", bot.bot_id, month_str)
            return None

        result = await session.execute(
            select(
                func.sum(DailyReport.total_appointments),
                func.sum(DailyReport.revenue),
                func.sum(DailyReport.new_clients),
            ).where(
                DailyReport.bot_id == bot.bot_id,
                func.extract("year", DailyReport.created_at) == year,
                func.extract("month", DailyReport.created_at) == month,
            )
        )
        row = result.one()
        total = int(row[0] or 0)
        revenue = round(float(row[1] or 0), 2)
        new_clients = int(row[2] or 0)

        returning = max(0, total - new_clients)

    from datetime import date as _date

    start = _date(year, month, 1)
    end = _date(year, month, monthrange(year, month)[1])
    metrics = await compute_monthly_metrics(sm, bot.bot_id, start, end)

    report = MonthlyReport(
        bot_id=bot.bot_id,
        month=month_str,
        total_appointments=total,
        total_revenue=revenue,
        new_clients=new_clients,
        returning_clients=returning,
        questions_total=metrics["questions_total"],
        questions_answered=metrics["questions_answered"],
        clients_with_bookings=metrics["clients_with_bookings"],
        clients_with_cancellations=metrics["clients_with_cancellations"],
        cancellation_rate=metrics["cancellation_rate"],
        visited_not_booked=metrics["visited_not_booked"],
    )
    async with sm() as session:
        session.add(report)
        await session.commit()

    return report
```

PODEŠAVANJE: dodaj `from calendar import monthrange` na vrhu `src/services/monthly_report.py` (uz ostale importe). Mesec krajnji dan se računa `monthrange(year, month)[1]` — standardna biblioteka, bez dronjavanja fajla. `monthly_report.py` ostaje ≤400 linija (trenutno 129; dodaje se ~25).

NAPOMENA o sesiji: postojeći testovi mock-uju `session.execute` sa `side_effect=[first, second]`. Ubacivanje `compute_monthly_metrics` znači da `_aggregate_and_save` poziva i njega — alat koji testovi mock-uju. **Azuriraj postojeće testove koji pozivaju `generate_and_send_monthly` da patch-uju `compute_monthly_metrics`:**

U `test_generate_and_send_aggregates_and_sends` i `test_generate_and_send_failed_delivery`, dodaj:

```python
with (
    patch("src.services.monthly_report.get_sessionmaker", return_value=sm),
    patch("src.services.monthly_report.send_telegram", return_value=True) as mock_send,
    patch(
        "src.services.monthly_report.compute_monthly_metrics",
        new=AsyncMock(return_value={
            "questions_total": 2,
            "questions_answered": 1,
            "clients_with_bookings": 3,
            "clients_with_cancellations": 1,
            "cancellation_rate": 1 / 3,
            "visited_not_booked": 4,
        }),
    ),
    patch.dict("os.environ", {"BOT_MASTER_KEY": "aa" * 32}),
):
```

(isto za `test_generate_and_send_failed_delivery`; `monthrange` se poziva nezavisno od mock-ova.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `$PY -m pytest tests/unit/test_monthly_report.py tests/unit/test_monthly_metrics.py --no-cov -q`
Expected: PASS (novi + postojeći)

- [ ] **Step 5: Ruff**

Run: `"$PY" -m ruff check src/services/monthly_report.py src/services/monthly_metrics.py tests/unit/test_monthly_report.py tests/unit/test_monthly_metrics.py`
Expected: "All checks passed!"

- [ ] **Step 6: Commit**

```bash
git add src/services/monthly_report.py tests/unit/test_monthly_report.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): mesecni izvestaj agregira i prikazuje metrike"
```

---

### Task 4: Finalna verifikacija, coverage i docs

**Files:**
- Modify: `docs/health-score.md`
- Modify: `docs/superpowers/backlog.md`

**Interfaces:**
- Consumes: svi rezultati iz Task 1-3.

- [ ] **Step 1: Run full unit suite**

Run: `$PY -m pytest tests/unit --no-cov -q 2>&1 | tail -5`
Expected: svi testovi prolaze (bez NOVIH neuspeha; postojeći e2e bazni problem nije vezan za ovu granu).

- [ ] **Step 2: Ruff na svim izmenjenim fajlovima**

Run: `"$PY" -m ruff check src/models/father.py src/bot/father.py src/services/monthly_metrics.py src/services/monthly_report.py tests/unit/test_monthly_metrics.py tests/unit/test_monthly_report.py`
Expected: "All checks passed!"

- [ ] **Step 3: Coverage novih modula**

Run: `$PY -m pytest tests/unit/test_monthly_metrics.py tests/unit/test_monthly_report.py --cov=src.services.monthly_metrics --cov=src.services.monthly_report --cov-report=term-missing -q 2>&1 | tail -15`
Expected: per-module coverage ≥90% (report ih broji; globalni `--cov-fail-under=90` meri ceo src pa će zbog subset-a pokazati nizak global % — to je poznati artefakt, gledaj per-module brojeve).

- [ ] **Step 4: Update docs**

- `docs/health-score.md`: dodaj red na vrhu tabele (isti format):
  `| 2026-08-18 | 85/100 | 0 | Faza D Plan B — mesečni izveštaj dobija metrike: pitanja/odgovori, klijenti sa zakazivanjem/otkazom, stopa otkaza, visited_not_booked (monthly_metrics.py + MonthlyReport kolone + guarded ALTER) |`
  (Napomena: score prenesen 85/100 — benchmark nije ponovljen.)
- `docs/superpowers/backlog.md`: Faza D stavka 7 (Client metrics u mesečni izveštaj) — označi `[x] Delimično (Plan B)`, tekst: agregirane metrike u MonthlyReport + format. (Ostaju: D-8) napravi status liniju uz postojeći opis.

- [ ] **Step 5: Commit**

```bash
git add docs/health-score.md docs/superpowers/backlog.md
PATH="$PWD/.venv/bin:$PATH" git commit -m "docs: faza D-7 client metrics u mesecni izvestaj status"
```

---

## Self-Review (popunjeno pri pisanju)

- **Spec coverage:** Spec Deo 2 (D-7) traži: (a) MonthlyReport kolone — Task 1; (b) agregaciju nad BotQuestion + BotEvent — Task 2; (c) format u _format_report — Task 3; (d) period meseca po created_at — Task 2. → Pokriveno.
- **Dodatak (neophodan, bio propušten u spec tekstu):** guarded-ALTER u father `_init_db` za nove kolone — inače `create_all` (checkfirst) NE dodaje kolone na postojeću `monthly_reports` tabelu i kod puca na runtime. Task 1 Step 5. Ovo je legitimna, nužna dopuna dizajna radi konzistentnosti sa postojećim mehanizmom migracija.
- **Placeholder scan:** nema TBD/TODO; svaki korak ima konkretan kod i komandu. Test višestruko spomenut u celini.
- **Type consistency:** `compute_monthly_metrics(sm, bot_id, start, end)` identičan u Task 2, 3. Ključevi dict-a (`questions_total`, ...) konzistentni u Task 2, 3, 4. `cancellation_rate` float|None kroz model, korijen Task 2/3. Pomoćne funkcije `aggregate_client_metrics`/`aggregate_visit_metrics` postoje (Plan A) — potpisi se poklapaju.
- **Doc-format:** `cancellation_rate` prikaz `{:.1%}`; `None` → `—`.
