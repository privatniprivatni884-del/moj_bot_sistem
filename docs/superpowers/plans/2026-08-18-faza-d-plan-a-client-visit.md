# Faza D — Plan A: `client_visit` metrika Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Child bot šalje `client_visit` event pri `/start` klijenta (dedup po danu), a father agregira metriku „ušao na bota ali nije zakazao" (`visited_not_booked`) i izlaže je kroz `GET /api/visit-metrics`.

**Architecture:** Postojeći event plumbing (child `send_event_to_father` → father `POST /api/event` → `BotEvent` tabela) se koristi bez izmena. Novo je: (1) child `start()` handler šalje `client_visit` jednom po klijentu po danu, (2) novi `src/father/visit_metrics.py` agregira `client_visit` vs `appointment_booked` event-e po botu, (3) nova ruta `GET /api/visit-metrics` (isti pattern kao `client-metrics`).

**Tech Stack:** python-telegram-bot, aiohttp, SQLAlchemy async, pytest + pytest-asyncio (auto), ruff.

## Global Constraints

- Kućni red: novi `.py` fajl ≤400 linija; `ruff check src/ tests/` čist; ceo suite zelen; coverage ≥90% (testovi pokrivaju nove grane).
- Pre-commit hook `kucni-red` zahteva `ruff` na PATH — izvršavati kroz venv: `PATH="$PWD/.venv/bin:$PATH" git commit ...`.
- Postojeći pattern event-a: child koristi `send_event_to_father(bot_id, event_type, payload, event_key=None)` (`src/services/registry_client.py:245`).
- `bot_id` dobija se iz `context.bot_data.get("_bot_id", "config")`.
- Srpski tekstovi u korisničkim porukama; ključevi/imeni funkcija na engleskom.
- TDD: test prvo, provera da pada, pa implementacija, pa zelen.

---

### Task 1: Father — agregacija `visited_not_booked`

**Files:**
- Create: `src/father/visit_metrics.py`
- Test: `tests/unit/test_visit_metrics.py`

**Interfaces:**
- Consumes: `BotEvent` model (`src/models/father.py`), `_parse_payload` helper u `src/father/client_metrics.py` (biće import-ovan).
- Produces:
  - `aggregate_visit_metrics(rows: list[tuple[str, str, dict]]) -> dict` — čista funkcija; vraća `{"per_bot": [...], "totals": {...}}`.
  - `compute_visit_metrics(sm, start: date, end: date) -> dict` — async; čita `client_visit` i `appointment_booked` event-e iz perioda, vraća agregat.

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_visit_metrics.py`:

```python
from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from src.father.visit_metrics import (
    aggregate_visit_metrics,
    compute_visit_metrics,
)


def _rows_sample():
    return [
        ("frizer-1", "client_visit", {"client_telegram_id": 1}),
        ("frizer-1", "client_visit", {"client_telegram_id": 1}),
        ("frizer-1", "client_visit", {"client_telegram_id": 2}),
        ("frizer-1", "appointment_booked", {"client_telegram_id": 2}),
        ("frizer-2", "client_visit", {"client_telegram_id": 9}),
    ]


class TestAggregateVisitMetrics:
    def test_empty_rows(self):
        metrics = aggregate_visit_metrics([])
        assert metrics["per_bot"] == []
        assert metrics["totals"] == {
            "bots": 0,
            "visited_clients": 0,
            "visited_not_booked": 0,
        }

    def test_visited_minus_booked_per_bot(self):
        metrics = aggregate_visit_metrics(_rows_sample())
        assert metrics["per_bot"] == [
            {
                "bot_id": "frizer-1",
                "visited_clients": 2,
                "booked_clients": 1,
                "visited_not_booked": 1,
            },
            {
                "bot_id": "frizer-2",
                "visited_clients": 1,
                "booked_clients": 0,
                "visited_not_booked": 1,
            },
        ]
        totals = metrics["totals"]
        assert totals["visited_clients"] == 3
        assert totals["visited_not_booked"] == 2

    def test_ignores_other_event_types(self):
        rows = [("frizer-1", "new_booking", {"client_telegram_id": 1})]
        metrics = aggregate_visit_metrics(rows)
        assert metrics["per_bot"] == []


class TestComputeVisitMetrics:
    async def test_queries_events_and_aggregates(self):
        rows = _rows_sample()
        result = MagicMock()
        result.all.return_value = [
            (bot_id, event_type, json.dumps(payload))
            for bot_id, event_type, payload in rows
        ]
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [cm]

        metrics = await compute_visit_metrics(sm, date(2026, 8, 1), date(2026, 8, 18))
        assert metrics["totals"]["visited_not_booked"] == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_visit_metrics.py --no-cov -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.father.visit_metrics'`

- [ ] **Step 3: Write minimal implementation**

Create `src/father/visit_metrics.py`:

```python
from __future__ import annotations

from datetime import date, datetime, time, timezone

from sqlalchemy import select

from src.models.father import BotEvent

VISIT_EVENT = "client_visit"
BOOKED_EVENT = "appointment_booked"
RELEVANT_EVENTS = (VISIT_EVENT, BOOKED_EVENT)


def _parse_payload(raw: str) -> dict:
    import json

    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def aggregate_visit_metrics(rows: list[tuple[str, str, dict]]) -> dict:
    per_bot: dict[str, dict] = {}

    for bot_id, event_type, payload in rows:
        if event_type not in RELEVANT_EVENTS:
            continue
        entry = per_bot.setdefault(
            bot_id,
            {"visited": set(), "booked": set()},
        )
        client_id = payload.get("client_telegram_id")
        if client_id is None:
            continue
        if event_type == VISIT_EVENT:
            entry["visited"].add(client_id)
        elif event_type == BOOKED_EVENT:
            entry["booked"].add(client_id)

    result = []
    for bot_id in sorted(per_bot):
        entry = per_bot[bot_id]
        visited = entry["visited"]
        booked = entry["booked"]
        result.append(
            {
                "bot_id": bot_id,
                "visited_clients": len(visited),
                "booked_clients": len(booked),
                "visited_not_booked": len(visited - booked),
            }
        )

    totals = {
        "bots": len(result),
        "visited_clients": sum(e["visited_clients"] for e in result),
        "visited_not_booked": sum(e["visited_not_booked"] for e in result),
    }
    return {"per_bot": result, "totals": totals}


async def compute_visit_metrics(sm, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.event_type.in_(RELEVANT_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [
            (bot_id, event_type, _parse_payload(payload))
            for bot_id, event_type, payload in result.all()
        ]
    return aggregate_visit_metrics(rows)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_visit_metrics.py --no-cov -q`
Expected: PASS (3 tests in TestAggregate + 1 in TestCompute)

- [ ] **Step 5: Commit**

```bash
git add src/father/visit_metrics.py tests/unit/test_visit_metrics.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): agregacija visited_not_booked iz client_visit event-a"
```

---

### Task 2: Father — ruta `GET /api/visit-metrics`

**Files:**
- Create: `src/father/routes/visit_metrics.py`
- Test: `tests/unit/test_visit_metrics_route.py`

**Interfaces:**
- Consumes: `compute_visit_metrics` iz Task 1; `_date_param` iz `src.father.routes.client_metrics`; `routes` registar i `require_auth`.
- Produces: ruta `GET /api/visit-metrics?start=YYYY-MM-DD&end=YYYY-MM-DD` → `{"per_bot": [...], "totals": {...}, "start": "...", "end": "..."}`.

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_visit_metrics_route.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request

from src.father.routes.visit_metrics import visit_metrics


def _route_app() -> MagicMock:
    app = MagicMock()
    app.get.return_value = {"db_cfg": MagicMock()}
    return app


async def test_visit_metrics_returns_aggregated():
    app = _route_app()
    request = make_mocked_request(
        "GET", "/api/visit-metrics", app=app, query={"start": "2026-08-01"}
    )
    payload = {"per_bot": [], "totals": {"bots": 0, "visited_clients": 0, "visited_not_booked": 0}}
    with (
        patch("src.father.routes.visit_metrics.compute_visit_metrics", new=AsyncMock(return_value=payload)),
        patch("src.father.routes.visit_metrics.require_auth", side_effect=lambda f: f),
    ):
        resp = await visit_metrics(request)
    assert resp.status == 200
    body = await resp.json()
    assert body["totals"]["visited_not_booked"] == 0
    assert body["start"] == "2026-08-01"


async def test_visit_metrics_invalid_date_400():
    app = _route_app()
    request = make_mocked_request("GET", "/api/visit-metrics", app=app, query={"start": "nije-datum"})
    with patch("src.father.routes.visit_metrics.require_auth", side_effect=lambda f: f):
        resp = await visit_metrics(request)
    assert resp.status == 400
    body = await resp.json()
    assert "invalid date" in body["error"]


async def test_visit_metrics_db_not_configured_500():
    app = MagicMock()
    app.get.return_value = None
    request = make_mocked_request("GET", "/api/visit-metrics", app=app)
    with patch("src.father.routes.visit_metrics.require_auth", side_effect=lambda f: f):
        resp = await visit_metrics(request)
    assert resp.status == 500
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_visit_metrics_route.py --no-cov -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.father.routes.visit_metrics'`

- [ ] **Step 3: Write minimal implementation**

Create `src/father/routes/visit_metrics.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone

from aiohttp import web

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.father.routes.client_metrics import _date_param
from src.father.visit_metrics import compute_visit_metrics


@routes.get("/api/visit-metrics")
@require_auth
async def visit_metrics(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    today = datetime.now(timezone.utc).date()
    start, err = _date_param(request.query.get("start"), today.replace(day=1))
    if err:
        return web.json_response({"error": err}, status=400)
    end, err = _date_param(request.query.get("end"), today)
    if err:
        return web.json_response({"error": err}, status=400)
    if end < start:
        return web.json_response({"error": "end must be >= start"}, status=400)

    sm = get_sessionmaker(db_cfg)
    metrics = await compute_visit_metrics(sm, start, end)
    metrics["start"] = start.isoformat()
    metrics["end"] = end.isoformat()
    return web.json_response(metrics)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_visit_metrics_route.py --no-cov -q`
Expected: PASS (3 tests)

- [ ] **Step 5: Verify route is wired into app**

`src/father/routes/__init__.py` importuje module ruta (pattern: `from src.father.routes import client_metrics, events, ...`). Dodaj `visit_metrics` u taj import list ako nije automatski registrovano.

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_visit_metrics_route.py tests/unit/test_client_metrics.py --no-cov -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/father/routes/visit_metrics.py tests/unit/test_visit_metrics_route.py src/father/routes/__init__.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(father): GET /api/visit-metrics ruta"
```

---

### Task 3: Child — slanje `client_visit` event-a pri `/start` klijenta

**Files:**
- Modify: `src/bot/child/handlers.py` (`start`, klijentska grana ~linija 155-165)
- Test: `tests/unit/test_child.py`

**Interfaces:**
- Consumes: `send_event_to_father` (`src/services/registry_client.py:245`), `context.bot_data["_bot_id"]`.
- Produces: `client_visit` event sa payload-om `{"client_telegram_id", "client_name", "date"}` (date = YYYY-MM-DD, za dedup kroz `event_key`).

- [ ] **Step 1: Write the failing test**

Add to `tests/unit/test_child.py` (unutar klase koja već testira `start`; koristi `start_context` fixture):

```python
    from src.bot.child.handlers import send_event_to_father as _sef

    @patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True))
    @patch("src.bot.child.load_config")
    async def test_start_client_sends_visit_event(self, mock_load, start_context):
        update, context = start_context
        update.effective_user.id = 456
        update.effective_user.first_name = "Milena"
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
            from src.bot.child.handlers import start as start_fn

            await start_fn(update, context)
        call = _sef.await_args
        assert call is not None
        event_type = call.args[1]
        payload = call.args[2]
        assert event_type == "client_visit"
        assert payload["client_telegram_id"] == 456
        assert payload["client_name"] == "Milena"
        assert payload["date"] == datetime.now(timezone.utc).date().isoformat()

    @patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True))
    @patch("src.bot.child.load_config")
    async def test_start_client_does_not_resend_same_day(self, mock_load, start_context):
        update, context = start_context
        update.effective_user.id = 456
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        context.user_data["_client_visit_date"] = datetime.now(timezone.utc).date().isoformat()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
            from src.bot.child.handlers import start as start_fn

            await start_fn(update, context)
        assert not _sef.await_args

    @patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True))
    @patch("src.bot.child.load_config")
    async def test_start_owner_does_not_send_visit_event(self, mock_load, start_context):
        update, context = start_context
        update.effective_user.id = 123
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            from src.bot.child.handlers import start as start_fn

            await start_fn(update, context)
        assert not _sef.await_args
```

Notes:
- `test_child.py` već importuje `datetime, timezone` na vrhu (linije 1-6). Testovi se dodaju unutar klase koja testira `start` (posle postojećih `test_start_*`), gde je `start_context` fixture dostupan.
- `send_event_to_father` se patch-uje kao `src.bot.child.handlers.send_event_to_father` (isti pattern kao postojeći test na liniji ~173).
- `_sef = await_args` hvata poslednji poziv — jer je `AsyncMock` return patched preko `new=AsyncMock()`, referenca `_sef` pokazuje na taj mock.

- [ ] **Step 2: Run test to verify it fails**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_child.py --no-cov -q`
Expected: FAIL — `send_event_to_father.await_args is None` / assert failure (dogadjaj se ne šalje)

- [ ] **Step 3: Write minimal implementation**

Modify `src/bot/child/handlers.py` `start()` klijentsku granu. U `else` grani (gde `role == "client"`), pre `reply_text`, dodaj:

```python
        else:
            await _send_client_visit_event(update, context)
            text = "Dobrodošli! Izaberite opciju:"
```

Dodaj pomoćnu funkciju na vrhu fajla (blizu ostalih helper-a, npr. posle `_activate_employee_invite`):

```python
async def _send_client_visit_event(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id is None:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    if context.user_data.get("_client_visit_date") == today:
        return
    context.user_data["_client_visit_date"] = today
    from src.services.registry_client import send_event_to_father

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "client_visit",
        {
            "client_telegram_id": user.id,
            "client_name": user.first_name or "",
            "date": today,
        },
    )
```

Note: proveri da li `handlers.py` već importuje `datetime` — dodaj `from datetime import datetime, timezone` ako ne postoji. `send_event_to_father` je već import-ovan u `handlers.py:24`, pa ne mora lokalni import (ukloni liniju `from src.services.registry_client import send_event_to_father` iz helper-a ako je top-level import dostupan).

- [ ] **Step 4: Run test to verify it passes**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/unit/test_child.py --no-cov -q`
Expected: PASS (novi testovi + postojeći)

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/handlers.py tests/unit/test_child.py
PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(child): client_visit event pri /start klijenta (dedup po danu)"
```

---

### Task 4: Finalna verifikacija i ledger

**Files:**
- Modify: `docs/health-score.md` (ako sadrži per-module zapise; proveri format)
- Modify: `docs/superpowers/backlog.md` (označi deo D-9 stavke ukoliko je celokupan D-9 gotov)

**Interfaces:**
- Consumes: svi rezultati iz Task 1-3.

- [ ] **Step 1: Run the full suite**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m pytest tests/ --no-cov -q 2>&1 | tail -5`
Expected: svi testovi prolaze (bez novih neuspeha)

- [ ] **Step 2: Run ruff on changed files**

Run: `PATH="$PWD/.venv/bin:$PATH" python -m ruff check src/father/visit_metrics.py src/father/routes/visit_metrics.py src/bot/child/handlers.py tests/unit/test_visit_metrics.py tests/unit/test_visit_metrics_route.py tests/unit/test_child.py`
Expected: "All checks passed!"

- [ ] **Step 3: Update health-score / backlog**

Pogledaj `docs/health-score.md` za zapise po komponenti. Ako postoji stavka za father metrike/izveštaje, dopuni je jednom linijom (npr. `visit-metrics` endpoint + `client_visit` event). U `docs/superpowers/backlog.md` pod Faza D stavka 9 zabeleži status (delimično/završeno — zavisi od toga da li su Plan B i C urađeni).

- [ ] **Step 4: Commit**

```bash
git add docs/health-score.md docs/superpowers/backlog.md
PATH="$PWD/.venv/bin:$PATH" git commit -m "docs: faza D-9 client_visit status"
```

---

## Self-Review (popunjeno pri pisanju)

- **Spec coverage:** Spec Plan A = `client_visit` event (child) + father agregacija + ruta. → Task 1 (agregacija), Task 2 (ruta), Task 3 (child event), Task 4 (verifikacija). Pokriveno.
- **Placeholder scan:** nema TBD/TODO; svaki korak ima konkretan kod i komandu. Testovi su kompletni (ne „napiši testove").
- **Type consistency:** `compute_visit_metrics(sm, start, end)` i `aggregate_visit_metrics(rows)` koriste iste potpise u Task 1 i Task 2. Payload ključevi `client_telegram_id`/`client_name`/`date` dosledni u Task 1 i Task 3. `_date_param` import-ovan iz `client_metrics` (postoji u `src/father/routes/client_metrics.py`).
