# B3: Otpornost child bota na DNS flapping — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sprečiti da prolazni DNS pad na WSL-u zamrzne child bot i obori daily report lanac (što father vidi kao "Silent bot").

**Architecture:** Dva nezavisna code fixa:
1. `currency.py` — `_fetch_live_rate` koristi sinhroni `urlopen` u asyncio event loop-u; DNS lookup u CPython-u ne poštuje `timeout=3` (getaddrinfo se ne prekida) i blokira ceo bot. Prebacuje se na `asyncio.to_thread`.
2. `reporter.py` — slanje vlasniku i `send_report_to_father` su u istom try bloku; kad `send_message` pukne (ConnectTimeout), father report se ne pošalje. Razdvaja se u izolovane korake.

**Tech Stack:** Python 3.14, SQLAlchemy 2.0 asyncio, python-telegram-bot, pytest.

## Global Constraints

- `src/*.py` ne sme preći 400 linija (provera u `scripts/check_house_rules.sh`).
- `ruff check src/ tests/` čisto pre commit-a; line-length 100.
- Bez komentara u kodu osim ako se traže; bez emoji-ja.
- Korisnički vidljive poruke: srpski.
- TDD: test se piše pre implementacije.
- Ceo suite zelen pre commit-a: `.venv/bin/python -m pytest -q` (coverage ≥ 90).
- Nema promene šeme baze; nema dep upgrade-a; nema menjanja javnih API-ja modula.
- Commit stil: postojeća konvencija (kratke imperative poruke, pre-commit hook radi).

---

## Task 1: `currency.py` — ne blokiraj event loop sinhronim DNS/HTTP pozivom

**Files:**
- Modify: `src/services/currency.py:1-71`
- Test: `tests/unit/test_currency.py`

**Interfaces:**
- Consumes: ništa (self-contained)
- Produces: `_fetch_live_rate(base: str, display: str) -> float | None` — isti potpis, sada async-uvija `asyncio.to_thread(_fetch_live_rate_sync, ...)`. Postojeći pozivaoci (`get_conversion_rate`) i postojeći testovi koji patch-uju `_fetch_live_rate` ostaju netaknuti.

- [ ] **Step 1: Napiši failing test**

Dodaj na kraj `tests/unit/test_currency.py` (uz postojeće `from unittest.mock import patch`):

```python
from unittest.mock import MagicMock

from src.services.currency import _fetch_live_rate


class TestFetchLiveRate:
    @patch("src.services.currency.asyncio.to_thread")
    async def test_delegates_sync_http_to_thread(self, mock_to_thread):
        mock_to_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
        with patch("src.services.currency.urlopen") as mock_urlopen:
            resp = MagicMock()
            resp.read.return_value = b'{"rates": {"RSD": 117.5}}'
            resp.__enter__.return_value = resp
            mock_urlopen.return_value = resp
            result = await _fetch_live_rate("EUR", "RSD")
        assert result == 117.5
        mock_to_thread.assert_awaited_once()
        mock_urlopen.assert_called_once()

    @patch("src.services.currency.asyncio.to_thread")
    async def test_returns_none_on_dns_error(self, mock_to_thread):
        mock_to_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
        with patch(
            "src.services.currency.urlopen",
            side_effect=OSError("Temporary failure in name resolution"),
        ):
            result = await _fetch_live_rate("EUR", "RSD")
        assert result is None
```

- [ ] **Step 2: Run test da se vidi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_currency.py -v --no-cov`
Expected: `test_delegates_sync_http_to_thread` FAIL — `_fetch_live_rate` trenutno nema poziv na `asyncio.to_thread` (assert_awaited_once ne prođe). `test_returns_none_on_dns_error` prolazi (već hvata exception).

- [ ] **Step 3: Implementacija**

U `src/services/currency.py`:
- Dodaj `import asyncio` u imports blok (posle `import json`).
- Dodaj modul nivo `import urllib.parse`? Ne — ne treba. Samo podeli `_fetch_live_rate`:

```python
def _fetch_live_rate_sync(base: str, display: str) -> float | None:
    try:
        req = Request(_LIVE_URL.format(base=base), headers={"User-Agent": "moj-bot-sistem"})
        with urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rates = data.get("rates") or {}
        rate = rates.get(display)
        return float(rate) if rate else None
    except Exception as e:
        logger.warning("Live currency rate failed (%s -> %s): %s", base, display, e)
        return None


async def _fetch_live_rate(base: str, display: str) -> float | None:
    return await asyncio.to_thread(_fetch_live_rate_sync, base, display)
```

- [ ] **Step 4: Run test da prođe**

Run: `.venv/bin/python -m pytest tests/unit/test_currency.py -v --no-cov`
Expected: PASS (oba testa). Run ceo suite: `.venv/bin/python -m pytest -q` — zelen, coverage ≥ 90.
Ruff: `.venv/bin/ruff check src/services/currency.py tests/unit/test_currency.py` — čisto.

- [ ] **Step 5: Commit**

```bash
git add src/services/currency.py tests/unit/test_currency.py
git commit -m "fix: currency fetch ne blokira event loop (asyncio.to_thread)"
```

---

## Task 2: `reporter.py` — izoluj slanje vlasniku od slanja father-u

**Files:**
- Modify: `src/services/reporter.py:36-70`
- Test: `tests/unit/test_reporter.py`

**Interfaces:**
- Consumes: `daily_report_loop(app: Application) -> None` (isti potpis), `generate_daily_report` (isti), `send_report_to_father` (isti)
- Produces: novi helper `_send_owner_message(bot, chat_id: int, text: str) -> None` (hvata i loguje greške slanja). Nema promene javnog API-ja.

- [ ] **Step 1: Napiši failing test**

Dodaj na kraj `tests/unit/test_reporter.py`:

```python
async def test_daily_report_loop_sends_to_father_when_owner_message_fails():
    report_data = ReportData(text="test report", total_appointments=5)
    bot_mock = AsyncMock()
    bot_mock.send_message.side_effect = Exception("ConnectTimeout")
    app_mock = MagicMock()
    app_mock.bot = bot_mock
    app_mock.bot_data = {
        "_owner_id": 12345,
        "_sessionmaker": MagicMock(),
        "_owner_db_id": 1,
        "_bot_id": "test-bot",
    }

    with (
        patch("src.services.reporter.generate_daily_report", return_value=report_data),
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch(
            "src.services.registry_client.send_report_to_father",
            new_callable=AsyncMock,
        ) as report_mock,
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    report_mock.assert_awaited_once()
    bot_mock.send_message.assert_awaited()
```

- [ ] **Step 2: Run test da se vidi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_reporter.py -v --no-cov`
Expected: FAIL — u trenutnom kodu, `send_message` baca pre `send_report_to_father` poziva (isti try blok), pa `report_mock` nikad nije pozvan. Greška iz `daily_report_loop` progutana `except Exception` → test pada na `assert_awaited_once`.

- [ ] **Step 3: Implementacija**

U `src/services/reporter.py` zameni `daily_report_loop` (linije 36-70) i dodaj helper:

```python
async def _send_owner_message(bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Failed to send daily report to owner")


async def daily_report_loop(app: Application) -> None:
    while True:
        now = now_aware()
        target = now.replace(hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
        if now > target:
            target += timedelta(days=1)
        wait = (target - now).total_seconds()
        logger.info("Next daily report at %s (in %d seconds)", target.isoformat(), wait)
        await asyncio.sleep(wait)

        owner_id = app.bot_data.get("_owner_id")
        if not owner_id:
            logger.warning("No owner_id set, skipping daily report")
            continue

        try:
            result = await generate_daily_report(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
                cfg=load_config(app.bot_data.get("_bot_id", "config")),
            )
        except Exception:
            logger.exception("Daily report failed")
            continue

        if isinstance(result, str):
            await _send_owner_message(app.bot, owner_id, result)
            continue

        await _send_owner_message(app.bot, owner_id, result.text)
        try:
            from src.services.registry_client import send_report_to_father

            await send_report_to_father(
                app.bot_data.get("_bot_id", "config"),
                result.total_appointments,
                result.new_clients,
                result.revenue,
                result.no_shows,
            )
        except Exception:
            logger.exception("Failed to send report to father")
```

- [ ] **Step 4: Run testove da prođu**

Run: `.venv/bin/python -m pytest tests/unit/test_reporter.py -v --no-cov`
Expected: PASS (novi test + postojeći `test_daily_report_loop_sends_message`, `test_daily_report_loop_skips_without_owner_id`).
Run ceo suite: `.venv/bin/python -m pytest -q` — zelen, coverage ≥ 90.
Ruff: `.venv/bin/ruff check src/services/reporter.py tests/unit/test_reporter.py` — čisto.
Kućni red: `.venv/bin/bash scripts/check_house_rules.sh` — prolazi (reporter.py i dalje < 400 linija).

- [ ] **Step 5: Commit**

```bash
git add src/services/reporter.py tests/unit/test_reporter.py
git commit -m "fix: daily report salje father-u i kad slanje vlasniku padne"
```

---

## Posle izvršenja (ops, van plana, odobrava vlasnik)

- Restart child bota (proces 439342, star od 05.08 — pre faze A, bez `event_flush_loop`/`PendingEvent`). Po pokretanju se kreiraju nove tabele (`pending_events`) i učitava svež kod sa oba fixa.
- Opciono: WSL DNS hardening (fallback resolver) kao dodatni pojas — ne zamenjuje kod fix.
