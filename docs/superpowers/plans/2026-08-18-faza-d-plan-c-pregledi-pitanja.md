# Faza D — Plan C: D-8 Dnevni pregled pitanja + mesečni presek Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** (1) Dnevni pregled pitanja — odvojena poruka uz postojeći dnevni izveštaj (child strana); (2) Mesečni presek poruka — odvojena poruka odmah posle mesečnog izveštaja (father strana). Obe agregiraju pitanja (`BotQuestion`) po botu, grupisano po normalizovanom pitanju, sa brojem i statusom (odgovoreno/neodgovoreno).

**Architecture:**
- **Dnevni pregled (child):** `src/services/reporter.py` — nova funkcija `generate_daily_questions_review(sm, owner_id, today)` agregira child `BotQuestion` (tabela `child_bot_questions`) za dan po `created_at`, grupiše po `normalized_text`, broji i računa odgovorene. `daily_report_loop` (22h) šalje kao **odvojenu poruku** (`_send_owner_message`) odmah uz postojeći dnevni izveštaj. Nema dodatne quiet-hours kapije (dogovoreno — izveštaj je već u 22h; quiet-hours kapija već postoji za eskalacije u `questions_loop`).
- **Mesečni presek (father):** `src/services/monthly_report.py` — `generate_and_send_monthly` posle uspešnog slanja mesečnog izveštaja dodatno pošalje **odvojenu poruku** „mesečni pregled pitanja" kroz `send_telegram`, agregirajući father `BotQuestion` (tabela `bot_questions`) za bot/mesec, grupisano po `question`.
- Bez šema migracija: `BotQuestion` već postoji u obe šeme.

**Tech Stack:** SQLAlchemy async, python-telegram-bot (child), aiohttp (father), pytest + pytest-asyncio (auto), ruff.

## Global Constraints

- Kući red: fajl ≤400 linija; `ruff check src/ tests/` čist; ceo suite zelen; coverage ≥90%.
- Pre-commit hook `kucni-red` traži `ruff` na PATH — izvršavati kroz venv: `PATH="$PWD/.venv/bin:$PATH" git commit ...`.
- Rad u git worktree-u; venv je u glavnom repou, NE u worktree-u. Uvek koristi:
  `PY=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python`
  i `PATH="/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH"` za commit/ruff.
- Period dana po `created_at` (child `func.date(...) == today`); mesečni presek po `created_at` `[start 00:00, end 23:59]` UTC (kao Plan B).
- Srpski tekstovi u korisničkim porukama; identifikatori/ključevi na engleskom.
- TDD: test prvo, potvrdi da pada, pa implementacija, pa zelen.
- Ako nema pitanja za dan/mesec → ne šalje se dodatna poruka (vraća `None`).

---

### Task 1: Child — dnevni pregled pitanja

**Files:**
- Modify: `src/services/reporter.py`
- Test: `tests/unit/test_reporter.py`

**Interfaces:**
- Consumes: child `BotQuestion` model (`src/models/child.py:276`, tabela `child_bot_questions`, kolone `owner_id`, `normalized_text`, `status`, `created_at`); `_send_owner_message`.
- Produces:
  - `generate_daily_questions_review(sm, owner_id: int | None, today: date | None = None) -> str | None` — async; vraća formatiran pregled ili `None` ako nema pitanja.

- [ ] **Step 1: Write the failing test**

Add to `tests/unit/test_reporter.py`:

```python
from src.services.reporter import generate_daily_questions_review


async def test_daily_questions_review_groups_and_counts():
    rows = [
        ("kada imate slobodan termin", 3, 2),
        ("koliko kosta sisanje", 1, 0),
    ]
    result = MagicMock()
    result.all.return_value = rows
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await generate_daily_questions_review(sm, owner_id=1, today=date(2026, 8, 18))

    assert text is not None
    assert "Pregled pitanja" in text
    assert "3x" in text and "kada imate slobodan termin" in text
    assert "2 odgovoreno" in text
    assert "1x" in text and "koliko kosta sisanje" in text


async def test_daily_questions_review_none_when_no_rows():
    result = MagicMock()
    result.all.return_value = []
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await generate_daily_questions_review(sm, owner_id=1, today=date(2026, 8, 18))
    assert text is None


async def test_daily_questions_review_none_without_sm():
    text = await generate_daily_questions_review(None, owner_id=1)
    assert text is None
```

Napomena: dodaj importe `date` (vec je u test fajlu? proveri) i `AsyncMock, MagicMock` — test fajl vec koristi te (videti postojece `test_generates_report`). Ako `date` nije import-ovan na vrhu `test_reporter.py`, dodaj `from datetime import date`.

- [ ] **Step 2: Run test to verify it fails**

Run: `$PY -m pytest tests/unit/test_reporter.py --no-cov -q`
Expected: FAIL — `ImportError` (funkcija ne postoji) ili `AttributeError`.

- [ ] **Step 3: Write minimal implementation**

Modify `src/services/reporter.py`:

Uvoz na vrhu (dodaj `BotQuestion` postojecem importu iz `src.models.child`; dodaj `case` u `from sqlalchemy import`):

```python
from sqlalchemy import case, func, select
...
from src.models.child import Appointment, BotQuestion, ClientHistory, FeatureRequest, UnmetDemand
```

Dodaj funkciju (na kraj modula):

```python
async def generate_daily_questions_review(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int | None,
    today: date | None = None,
) -> str | None:
    if not sm or not owner_id:
        return None
    today = today or date.today()

    async with sm() as session:
        result = await session.execute(
            select(
                BotQuestion.normalized_text,
                func.count(BotQuestion.id),
                func.sum(case((BotQuestion.status == "answered", 1), else_=0)),
            )
            .where(
                BotQuestion.owner_id == owner_id,
                func.date(BotQuestion.created_at) == today,
                BotQuestion.normalized_text != "",
            )
            .group_by(BotQuestion.normalized_text)
            .order_by(func.count(BotQuestion.id).desc())
        )
        rows = result.all()

    if not rows:
        return None

    lines = [f"📥 Pregled pitanja — {today.strftime('%d.%m.%Y')}", ""]
    for text, count, answered in rows:
        answered = int(answered or 0)
        status = f" ({answered} odgovoreno)" if answered else ""
        lines.append(f"  • {count}x „{text}“{status}")
    return "\n".join(lines)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `$PY -m pytest tests/unit/test_reporter.py::test_daily_questions_review --no-cov -q`
Expected: PASS

- [ ] **Step 5: Wire into `daily_report_loop`**

Modify `src/services/reporter.py` `daily_report_loop` — posle `_send_owner_message(app.bot, owner_id, result.text)` i unutar postojećeg try (da posle `result` nije `str` grana):

```python
        await _send_owner_message(app.bot, owner_id, result.text)
        try:
            review = await generate_daily_questions_review(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
            )
            if review:
                await _send_owner_message(app.bot, owner_id, review)
        except Exception:
            logger.exception("Daily questions review failed")
```

- [ ] **Step 6: Run full reporter tests to confirm no regression**

Run: `$PY -m pytest tests/unit/test_reporter.py --no-cov -q`
Expected: svi prolaze (postojeći + novi). Postojeći `test_daily_report_loop_sends_message` mock-uje `generate_daily_report` — dodaj `patch("src.services.reporter.generate_daily_questions_review", return_value=None)` u taj test (i `test_daily_report_loop_sends_to_father_when_owner_message_fails`) da se loop ne oslanja na pravi upit, ili proveri da li mock okruzenje to vec neutrališe. Ako puca, patch-uj ga (`return_value=None`).

- [ ] **Step 7: Ruff**

Run: `"$PY" -m ruff check src/services/reporter.py tests/unit/test_reporter.py`
Expected: "All checks passed!"

- [ ] **Step 8: Commit**

```bash
git add src/services/reporter.py tests/unit/test_reporter.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(child): dnevni pregled pitanja uz dnevni izvestaj"
```

---

### Task 2: Father — mesečni presek poruka

**Files:**
- Modify: `src/services/monthly_report.py`
- Test: `tests/unit/test_monthly_report.py`

**Interfaces:**
- Consumes: father `BotQuestion` (`src/models/father.py:46`, tabela `bot_questions`, kolone `bot_id`, `question`, `answered`, `created_at`); `send_telegram`.
- Produces:
  - `_format_monthly_presek(sm, bot_id: str, year: int, month: int) -> str | None` — async; formatira mesečni pregled pitanja, `None` ako nema pitanja.

- [ ] **Step 1: Write the failing test**

Ažuriraj `tests/unit/test_monthly_report.py`:

```python
from src.services.monthly_report import _format_monthly_presek


async def test_format_monthly_presek_groups_and_counts():
    rows = [
        ("kada imate slobodan termin", 3, 2),
        ("koliko kosta sisanje", 1, 0),
    ]
    result = MagicMock()
    result.all.return_value = rows
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await _format_monthly_presek(sm, "test-bot", 2026, 7)

    assert text is not None
    assert "Mesečni pregled pitanja" in text
    assert "2026-07" in text
    assert "3x" in text and "kada imate slobodan termin" in text
    assert "2 odgovoreno" in text
    assert "1x" in text and "koliko kosta sisanje" in text


async def test_format_monthly_presek_none_when_no_rows():
    result = MagicMock()
    result.all.return_value = []
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await _format_monthly_presek(sm, "test-bot", 2026, 7)
    assert text is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$PY -m pytest tests/unit/test_monthly_report.py --no-cov -q`
Expected: FAIL — `ImportError` (`_format_monthly_presek` ne postoji).

- [ ] **Step 3: Write minimal implementation**

Modify `src/services/monthly_report.py`:

Uvedi importe na vrhu:

```python
from calendar import monthrange
from datetime import date, datetime, time, timezone

from sqlalchemy import case, func, select

from src.models.father import BotQuestion, BotRegistry, DailyReport, MonthlyReport
```

Dodaj funkciju (posle `_format_report` ili na kraj, pre `monthly_report_loop`):

```python
async def _format_monthly_presek(
    sm, bot_id: str, year: int, month: int
) -> str | None:
    start_dt = datetime(year, month, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(
        year, month, monthrange(year, month)[1], 23, 59, 59, tzinfo=timezone.utc
    )

    async with sm() as session:
        result = await session.execute(
            select(
                BotQuestion.question,
                func.count(BotQuestion.id),
                func.sum(case((BotQuestion.answered.is_(True), 1), else_=0)),
            )
            .where(
                BotQuestion.bot_id == bot_id,
                BotQuestion.created_at >= start_dt,
                BotQuestion.created_at <= end_dt,
                BotQuestion.question != "",
            )
            .group_by(BotQuestion.question)
            .order_by(func.count(BotQuestion.id).desc())
        )
        rows = result.all()

    if not rows:
        return None

    lines = [f"📥 Mesečni pregled pitanja — {year}-{month:02d}", ""]
    for question, count, answered in rows:
        answered = int(answered or 0)
        status = f" ({answered} odgovoreno)" if answered else ""
        lines.append(f"  • {count}x „{question}“{status}")
    return "\n".join(lines)
```

NAVED: `case((BotQuestion.answered.is_(True), 1), else_=0)` — server-side bool→1. Za SQLite/PG radi (`TRUE`→1). Ako test-okruzenje (SQLite in-memory) vrati tuple sa `sum` kao `Decimal`/`int`, `int(answered or 0)` normalizuje.

- [ ] **Step 4: Run test to verify it passes**

Run: `$PY -m pytest tests/unit/test_monthly_report.py::test_format_monthly_presek --no-cov -q`
Expected: PASS

- [ ] **Step 5: Wire presek u `generate_and_send_monthly`**

Modify `src/services/monthly_report.py` `generate_and_send_monthly` — posle uspešnog slanja izveštaja, pošalji presek kao odvojenu poruku:

```python
    text = _format_report(report, bot.bot_id)
    ok = await send_telegram(
        decrypt_token(bot.token_encrypted), bot.owner_telegram_id, text
    )
    if ok:
        logger.info("Monthly report sent to %s for %s", bot.bot_id, report.month)
        try:
            presek = await _format_monthly_presek(sm, bot.bot_id, year, month)
            if presek:
                await send_telegram(
                    decrypt_token(bot.token_encrypted),
                    bot.owner_telegram_id,
                    presek,
                )
        except Exception:
            logger.exception("Monthly questions presek failed")
        return report.month
    logger.warning("Failed to send monthly report to %s", bot.bot_id)
    return None
```

NAPOMENA: `sm` mora biti dostupan u `generate_and_send_monthly`. Trenutno ga `_aggregate_and_save` kreira interno. **Refaktor:** dobavi `sm = get_sessionmaker(db_cfg)` na vrhu `generate_and_send_monthly` i prosledi ga u `_aggregate_and_save(db_cfg, bot, year, month, sm)` (ili izračunaj sm u presek koraku). Najjednostavnije: u `generate_and_send_monthly`, posle `report = await _aggregate_and_save(...)`, stvori lokalni `sm = get_sessionmaker(db_cfg)` i koristi ga za presek. (Ažuriraj postojeće testove `test_generate_and_send_*` da patch-uju `_format_monthly_presek` sa `return_value=None` ako pucaju.)

- [ ] **Step 6: Run tests to confirm no regression**

Run: `$PY -m pytest tests/unit/test_monthly_report.py --no-cov -q`
Expected: svi prolaze. Ako postojeći `test_generate_and_send_aggregates_and_sends` puca (jer `_format_monthly_presek` pokuša pravi upit na mock session), dodaj `patch("src.services.monthly_report._format_monthly_presek", new=AsyncMock(return_value=None))` u ta dva testa.

- [ ] **Step 7: Ruff**

Run: `"$PY" -m ruff check src/services/monthly_report.py tests/unit/test_monthly_report.py`
Expected: "All checks passed!"

- [ ] **Step 8: Commit**

```bash
git add src/services/monthly_report.py tests/unit/test_monthly_report.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): mesecni presek pitanja uz mesecni izvestaj"
```

---

### Task 3: Finalna verifikacija i docs

**Files:**
- Modify: `docs/health-score.md`
- Modify: `docs/superpowers/backlog.md`

**Interfaces:**
- Consumes: svi rezultati iz Task 1-2.

- [ ] **Step 1: Run full unit suite**

Run: `$PY -m pytest tests/unit --no-cov -q 2>&1 | tail -5`
Expected: svi prolaze (bez NOVIH neuspeha; postojeći e2e problem nije vezan za granu).

- [ ] **Step 2: Ruff na svim izmenjenim fajlovima**

Run: `"$PY" -m ruff check src/services/reporter.py src/services/monthly_report.py tests/unit/test_reporter.py tests/unit/test_monthly_report.py`
Expected: "All checks passed!"

- [ ] **Step 3: Coverage novih funkcija**

Run: `$PY -m pytest tests/unit/test_reporter.py tests/unit/test_monthly_report.py --cov=src.services.reporter --cov=src.services.monthly_report --cov-report=term-missing -q 2>&1 | tail -12`
Expected: per-module ≥90% (globalni --cov-fail-under=90 meri ceo src → nizak global % je poznati artefakt; gledaj per-module).

- [ ] **Step 4: Update docs**

- `docs/health-score.md`: dodaj red na vrhu tabele:
  `| 2026-08-18 | 85/100 | 0 | Faza D Plan C — dnevni pregled pitanja (child, uz dnevni izveštaj) + mesečni presek poruka (father, uz mesečni izveštaj) (benchmark nije ponovljen — 85/100 prenesen) |`
- `docs/superpowers/backlog.md`: Faza D stavka 8 (Dnevni pregled pitanja) → `**Status:** [x] Završeno (2026-08-18, Faza D Plan C): dnevni pregled pitanja uz dnevni izveštaj + mesečni presek poruka uz mesečni izveštaj. Quiet hours provera — kapija nije dodata na pregled (izveštaj već u 22h); eskalacije i dalje kapijane u questions_loop.` Ostale stavke (7 već Delimično, 9 već Delimično) ne menjaj osim ako imaš razlog.

- [ ] **Step 5: Commit**

```bash
git add docs/health-score.md docs/superpowers/backlog.md
PATH="$PWD/.venv/bin:$PATH" git commit -m "docs: faza D-8 dnevni pregled i mesecni presek status"
```

---

## Self-Review (popunjeno pri pisanju)

- **Spec coverage:** Spec Deo 3 (D-8): dnevni pregled (child, `reporter.py`) — Task 1; mesečni presek (father, `monthly_report.py`) — Task 2; quiet hours provera — Task 1 (odluka: bez dodatne kapije, jer je izveštaj već u 22h; eskalacije kapijane u questions_loop). → Pokriveno.
- **Design decisions potvrđene na sesiji:** (D1) dnevni pregled uz 22h izveštaj bez nove kapije; (D2) mesečni presek kao odvojena poruka kroz send_telegram.
- **Bez migracija:** `BotQuestion` postoji u obe šeme — nema guarded-ALTER koraka (za razliku od Plan B).
- **Placeholder scan:** nema TBD/TODO; svaki korak ima code/komandu.
- **Type consistency:** `generate_daily_questions_review(sm, owner_id, today)` (Task 1) i `_format_monthly_presek(sm, bot_id, year, month)` (Task 2) dosledno korišćeni. Grupisanje + count + answered identičan šablon u obe. `func.date(...) == today` (child) vs `created_at [start,end]` (father) — različit period mehanizam, ali konzistentan sa postojećim `reporter.py` / Plan B.
- **New file size:** `reporter.py` 238→~285; `monthly_report.py` 150→~200 — oba ≤400.
