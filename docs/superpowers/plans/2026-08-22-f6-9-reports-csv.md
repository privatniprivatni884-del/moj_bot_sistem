# F6-9 Izvoz izveštaja kao CSV fajl — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/reports [dana] [csv]` šalje SystemReport podatke kao CSV fajl preko Telegrama; tekstualni prikaz sa >20 redova nudi inline dugme "📄 Preuzmi CSV".

**Architecture:** Novi modul `src/godfather/telegram/reports_csv.py` sadrži čistu funkciju `build_reports_csv` i async `send_reports_csv` (upit limit 1000 + `reply_document`). `cmd_reports` u `handlers.py` dobija parsiranje `csv` flaga i inline dugme; novi callback handler se registruje u `src/godfather/telegram/__init__.py`.

**Tech Stack:** Python 3.12, python-telegram-bot v20+, pytest (`asyncio_mode=auto`), stdlib `csv` modul.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-08-22-f6-9-reports-csv-export-design.md` (`e585424`)
- Grana: `feat/f6-9-reports-csv` (kreirati sa main-a pre Task 1)
- Testovi sa `--no-cov` (repo-wide coverage gate inače exita non-zero)
- Kućno pravilo ≤400 linija/fajl: `handlers.py` je 234 linija, sme narasti na ~300
- CSV string počinje `\ufeff` (BOM); enkodiranje `.encode("utf-8")` SAMO na mestu slanja
- Pre-commit hook `kucni-red` mora prolaziti

---

### Task 1: Modul `reports_csv.py` (TDD)

**Files:**
- Create: `src/godfather/telegram/reports_csv.py`
- Test: `tests/unit/test_godfather_telegram_reports_csv.py`

**Interfaces:**
- Consumes: ništa iz ranijih taskova; obrazac sesija kopira `handlers.py` (`get_sessionmaker(db_cfg)`, async context)
- Produces (Task 2 zavisi od ovoga TAČNO):
  - `build_reports_csv(reports: list[dict]) -> str` — string počinje `\ufeff`; kolona-redosled: `report_date, father_id, total_bots, active_bots, total_appointments, total_revenue, total_clients`
  - `async def send_reports_csv(update, db_cfg, days: int) -> None` — sam upituva (limit 1000), zove `reply_document` na `update.callback_query.message` ako postoji callback_query, inače `update.message`; ime fajla `reports_<dana>d_<YYYYMMDD>.csv`

- [ ] **Step 1: Write the failing tests**

Kreirati `tests/unit/test_godfather_telegram_reports_csv.py`:

```python
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.telegram.reports_csv import build_reports_csv, send_reports_csv


def _row(**overrides):
    base = {
        "report_date": "2026-08-22 10:00:00+00:00",
        "father_id": "father-glavni",
        "total_bots": 3,
        "active_bots": 2,
        "total_appointments": 12,
        "total_revenue": 15000.0,
        "total_clients": 8,
    }
    base.update(overrides)
    return base


class TestBuildReportsCsv:
    def test_starts_with_bom_and_has_header(self):
        out = build_reports_csv([_row()])
        assert out.startswith("\ufeff")
        first_line = out.splitlines()[0]
        assert first_line == (
            "report_date,father_id,total_bots,active_bots,"
            "total_appointments,total_revenue,total_clients"
        )

    def test_empty_set_produces_header_only(self):
        out = build_reports_csv([])
        lines = out.splitlines()
        assert len(lines) == 1
        assert "report_date" in lines[0]

    def test_escapes_comma_and_quotes_in_values(self):
        out = build_reports_csv([_row(father_id='Father "Beograd", d.o.o.')])
        parsed = list(csv.reader(io.StringIO(out.lstrip("\ufeff"))))
        assert parsed[1][1] == 'Father "Beograd", d.o.o.'

    def test_row_count_matches_input(self):
        rows = [_row(father_id=f"f{i}") for i in range(5)]
        out = build_reports_csv(rows)
        assert len(out.splitlines()) == 6


class TestSendReportsCsv:
    @pytest.fixture
    def session_factory(self):
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        sm = MagicMock()
        sm.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        sm.return_value.__aexit__ = AsyncMock(return_value=False)
        sm.return_value.execute = AsyncMock(return_value=result)
        return MagicMock(return_value=sm)

    async def test_sends_document_via_reply_document(self, session_factory):
        mock_update = MagicMock()
        mock_update.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=7)

        mock_update.message.reply_document.assert_awaited_once()
        kwargs = mock_update.message.reply_document.call_args[1]
        name = kwargs["filename"]
        assert name.startswith("reports_7d_")
        assert name.endswith(".csv")

    async def test_uses_callback_message_when_present(self, session_factory):
        mock_update = MagicMock()
        mock_update.callback_query.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=30)

        mock_update.callback_query.message.reply_document.assert_awaited_once()

    async def test_document_bytes_start_with_bom(self, session_factory):
        mock_update = MagicMock()
        mock_update.message.reply_document = AsyncMock()

        with patch(
            "src.godfather.telegram.reports_csv.get_sessionmaker",
            return_value=session_factory,
        ):
            await send_reports_csv(mock_update, db_cfg=MagicMock(), days=30)

        kwargs = mock_update.message.reply_document.call_args[1]
        content = kwargs["document"]
        if isinstance(content, str):
            content = content.encode("utf-8")
        assert content.startswith(b"\xef\xbb\xbf")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/unit/test_godfather_telegram_reports_csv.py --no-cov -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.godfather.telegram.reports_csv'`

- [ ] **Step 3: Write minimal implementation**

Kreirati `src/godfather/telegram/reports_csv.py`:

```python
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.godfather import SystemReport

CSV_LIMIT = 1000
COLUMNS = [
    "report_date",
    "father_id",
    "total_bots",
    "active_bots",
    "total_appointments",
    "total_revenue",
    "total_clients",
]


def build_reports_csv(reports: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(COLUMNS)
    for r in reports:
        writer.writerow([r.get(col, "") for col in COLUMNS])
    return "\ufeff" + buf.getvalue()


async def send_reports_csv(update, db_cfg, days: int) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport)
            .where(SystemReport.report_date >= cutoff)
            .order_by(SystemReport.report_date.desc())
            .limit(CSV_LIMIT)
        )
        reports = result.scalars().all()

    items = [
        {
            "report_date": str(r.report_date),
            "father_id": r.father_id,
            "total_bots": r.total_bots,
            "active_bots": r.active_bots,
            "total_appointments": r.total_appointments,
            "total_revenue": r.total_revenue,
            "total_clients": r.total_clients,
        }
        for r in reports
    ]
    content = build_reports_csv(items).encode("utf-8")
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    filename = f"reports_{days}d_{today}.csv"

    message = update.callback_query.message if update.callback_query else update.message
    await message.reply_document(document=content, filename=filename)
```

Napomena: `get_sessionmaker` se mora importovati u OVOM modulu (ne kroz handlers) da bi
test patchovao `src.godfather.telegram.reports_csv.get_sessionmaker`. Putanja je ista kao
u `handlers.py:7`: `from src.database import get_sessionmaker`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/unit/test_godfather_telegram_reports_csv.py --no-cov -q`
Expected: SVE PASS (8 testova)

- [ ] **Step 5: Ruff + commit**

Run: `.venv/bin/ruff check src/godfather/telegram/reports_csv.py tests/unit/test_godfather_telegram_reports_csv.py`

```bash
git add src/godfather/telegram/reports_csv.py tests/unit/test_godfather_telegram_reports_csv.py
git commit -m "feat(f6-9): reports_csv modul — build + send CSV dokumenta"
```

---

### Task 2: `cmd_reports` grananje, auto-dugme, callback, registracija, help

**Files:**
- Modify: `src/godfather/telegram/handlers.py` (`cmd_reports` linije ~129-156; `_help_text` linija ~52)
- Modify: `src/godfather/telegram/__init__.py` (`register_handlers`, posle pagination handlera linija ~61)
- Test: `tests/unit/test_godfather_telegram_handlers.py` (`TestCmdReports` klasa)

**Interfaces:**
- Consumes: `build_reports_csv`, `send_reports_csv` iz Task 1 (potpisi gore); `_session_fixture` helper iz postojećeg test fajla
- Produces: callback handler `cb_reports_csv(update, context)` — pattern `^rep_csv:(\d+)$`

- [ ] **Step 1: Write the failing tests**

U `tests/unit/test_godfather_telegram_handlers.py`, unutar `TestCmdReports`, dodati:

```python
    def _rows(self, count: int) -> list:
        return [MagicMock() for _ in range(count)]

    def _session_with_rows(self, rows):
        result = MagicMock()
        result.scalars.return_value.all.return_value = rows
        return _session_fixture(execute_return=result)

    async def test_csv_flag_sends_document(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_update.message.reply_document = AsyncMock()
        sm = self._session_with_rows([])

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv",
            AsyncMock(),
        ) as mock_send:
            await cmd_reports(mock_update, mock_context)

        mock_send.assert_awaited_once()
```

(NAPOMENA implementeru: `cmd_reports` sa csv flagom poziva `send_reports_csv(update, db_cfg, days)`
iz `src.godfather.telegram.handlers` imenskog prostora — patchujemo baš tu referencu.
Test tvrdi da je pozvana jednom sa tačnim argumentima `days`.)

```python
    async def test_csv_flag_passes_days_and_update(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_context.args = ["14", "csv"]
        sm = self._session_with_rows([])

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
        ) as mock_send, patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        assert mock_send.await_args.args[2] == 14

    async def test_extra_args_show_error(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_context.args = ["7", "30"]
        await cmd_reports(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Neispravan broj dana. Koristi: /reports <broj>"
        )

    async def test_over_20_rows_adds_csv_button(self, mock_update, mock_context):
        from telegram import InlineKeyboardButton

        from src.godfather.telegram.handlers import cmd_reports

        sm = self._session_with_rows(self._rows(25))

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        kwargs = mock_update.message.reply_text.call_args[1]
        markup = kwargs.get("reply_markup")
        assert markup is not None
        btn = markup.inline_keyboard[0][0]
        assert isinstance(btn, InlineKeyboardButton)
        assert btn.callback_data == "rep_csv:30"
        assert btn.text == "\U0001f4c4 Preuzmi CSV"

    async def test_under_20_rows_no_button(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        sm = self._session_with_rows(self._rows(5))

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        kwargs = mock_update.message.reply_text.call_args[1]
        assert kwargs.get("reply_markup") is None

    async def test_cb_reports_csv_sends_document(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cb_reports_csv

        mock_update.callback_query.data = "rep_csv:7"
        mock_update.callback_query.answer = AsyncMock()

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
        ) as mock_send:
            await cb_reports_csv(mock_update, mock_context)

        mock_update.callback_query.answer.assert_awaited_once()
        mock_send.assert_awaited_once()
        assert mock_send.await_args.args[2] == 7

    async def test_cb_reports_csv_bad_data_ignored(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cb_reports_csv

        mock_update.callback_query.data = "rep_csv:abc"
        mock_update.callback_query.answer = AsyncMock()

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
        ) as mock_send:
            await cb_reports_csv(mock_update, mock_context)

        mock_send.assert_not_awaited()
```

Ako fajl već nema `AsyncMock` u importima, dodati ga (proveriti head fajla).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/unit/test_godfather_telegram_handlers.py -k "csv" --no-cov -q`
Expected: FAIL — `ImportError: cannot import name 'cb_reports_csv'` (ili slično)

- [ ] **Step 3: Implementacija u `handlers.py`**

Na vrh `handlers.py` dodati import:

```python
from src.godfather.telegram.reports_csv import send_reports_csv
```

Zameniti telo `cmd_reports` (linije 129-156) sa:

```python
async def cmd_reports(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]

    raw_args = list(context.args or [])
    want_csv = "csv" in raw_args
    rest = [a for a in raw_args if a != "csv"]
    try:
        days = int(rest[0]) if rest else 30
        if len(rest) > 1 or days < 0:
            raise ValueError
    except (ValueError, IndexError):
        await update.message.reply_text("Neispravan broj dana. Koristi: /reports <broj>")
        return

    if want_csv:
        await send_reports_csv(update, db_cfg, days)
        return

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport)
            .where(SystemReport.report_date >= cutoff)
            .order_by(SystemReport.report_date.desc())
            .limit(100)
        )
        reports = result.scalars().all()
    items = [
        dict(
            report_date=str(r.report_date or "N/A"),
            father_id=r.father_id,
            child_bot_count=r.total_bots,
            total_revenue=r.total_revenue,
        )
        for r in reports
    ]

    markup = None
    if len(items) > 20:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("\U0001f4c4 Preuzmi CSV", callback_data=f"rep_csv:{days}")]]
        )
    await _send_long(update, format_reports(items), parse_mode="Markdown", reply_markup=markup)


async def cb_reports_csv(update, context):
    require_owner(update, context)
    data = getattr(getattr(update, "callback_query", None), "data", "") or ""
    digits = data.removeprefix("rep_csv:")
    if not digits.isdigit():
        return
    await update.callback_query.answer()
    db_cfg = context.application.bot_data["db_cfg"]
    await send_reports_csv(update, db_cfg, int(digits))
```

Proveriti da `_send_long` propušta `reply_markup`: trenutni potpis je
`_send_long(update, text, **kwargs)` koji kwargs šalje dalje ka `reply_text` —
ako `reply_markup` nije podržan za poruke duže od chunk limita (samo prvi deo
nosi dugme), to je prihvatljivo ponašanje; NE menjati `_send_long`.

U `_help_text` (ili tekst `cmd_start`, linija 52) promeniti red:

```python
        "/reports [dana] [csv] \u2014 poslednji report-ovi (csv = fajl)\n"
```

- [ ] **Step 4: Registracija callback handlera**

U `src/godfather/telegram/__init__.py`, u `register_handlers`, POSLE pagination
`add_handler` bloka dodati:

```python
    from src.godfather.telegram.handlers import cb_reports_csv

    application.add_handler(
        CallbackQueryHandler(cb_reports_csv, pattern=r"^rep_csv:(\d+)$")
    )
```

Import na vrh funkcije (lokalno, po postojećem obrascu fajla).

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/unit/test_godfather_telegram_handlers.py tests/unit/test_godfather_telegram_reports_csv.py --no-cov -q`
Expected: SVE PASS

- [ ] **Step 6: Ruff + commit**

Run: `.venv/bin/ruff check src/godfather/telegram/`

```bash
git add src/godfather/telegram/handlers.py src/godfather/telegram/__init__.py tests/unit/test_godfather_telegram_handlers.py
git commit -m "feat(f6-9): /reports [dana] [csv] — csv flag, auto-dugme iznad 20 redova, callback"
```

---

### Task 3: Pun suite, statusi dokumenata, zatvaranje F6-9

**Files:**
- Modify: `docs/superpowers/backlog.md` (tabela F6-9 red + sekcija "### 9." Status)
- Modify: `docs/superpowers/specs/2026-08-22-f6-9-reports-csv-export-design.md` (Status zaglavlje)

**Interfaces:** ne proizvodi kod; samo verifikacija + dokumentacija.

- [ ] **Step 1: Pun unit suite**

Run: `.venv/bin/pytest tests/unit -q --no-cov 2>&1 | tail -2`
Expected: sve PASS (2252 + novi ≈ 15), bez regresija

- [ ] **Step 2: Ažuriraj dokumente**

- backlog tabela: `| F6-9 | ... | Nizak | ✅ Zatvoren 2026-08-22 |`
- backlog sekcija 9: `**Status:** Zatvoreno (2026-08-22, grana \`feat/f6-9-reports-csv\` — ...)`
- spec Status: `Realizovano (2026-08-22, grana feat/f6-9-reports-csv)`

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/backlog.md docs/superpowers/specs/2026-08-22-f6-9-reports-csv-export-design.md
git commit -m "docs(f6-9): spec Realizovano, backlog zatvoren"
```

---

## Final Verification Checklist

- [ ] `.venv/bin/pytest tests/unit -q --no-cov` zeleno
- [ ] `.venv/bin/ruff check src/godfather/telegram/` čisto
- [ ] `git status --short` prazan (posle poslednjeg commita)
- [ ] Restart `godfather-bot` + journalctl bez traceback-a (live provera komande ostavlja se vlasniku: `/reports csv` i `/reports` sa >20 redova)
