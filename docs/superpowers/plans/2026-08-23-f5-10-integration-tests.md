# F5-10 Integration testovi Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integration testovi za dva ključna lanca — booking wizard (child bot, prava SQLite baza, mokovan Telegram) i father→godfather report lanac (pravi aiohttp rute in-process).

**Architecture:** Zajednički SQLite fajl sa `ATTACH` aliasima `father`/`godfather` (modeli su schema-qualified), pune `Base.metadata.create_all`, injekcija engine-a u `src.database` keš preko `_engine_key(cfg)`. Child `Application` se gradi produkcijskim `build_app()` bez `post_init`-a; `bot_data` se seeduje ručno po startup ugovoru (`startup.py:55`). Telegram sloj = `AsyncMock(spec=Bot)`; ulaz kroz pravi `Update.de_json(...)` + `app.process_update()`. Godfather API = `web.Application` sa produkcijskim `bots_routes` na `aiohttp.test_utils.TestServer`.

**Tech Stack:** pytest + pytest-asyncio (`asyncio_mode=auto`), SQLAlchemy async + aiosqlite, python-telegram-bot v20+, aiohttp test utils.

## Global Constraints

- Bez izmena produkcijskog koda (`src/` samo čitanje) — sve u `tests/` + `pyproject.toml` marker
- Default suite bez eksternih zavisnosti (nema dockera, nema mreže)
- Postgres varijanta je DESCOPED u backlog (odluka vlasnika 2026-08-23); plan je SQLite-only
- Testovi idu u `tests/integration/`; pokretanje: `.venv/bin/pytest tests/integration --no-cov -q`
- Posle svakog taska unit suite zelen: `.venv/bin/pytest tests/unit -q --no-cov | tail -1` → `2268 passed`
- Raditi na grani `feat/f5-10-integration-tests` (kreirati pre Task 1)
- BOT_MASTER_KEY u testovima: `"ab" * 32` (64 hex znaka)

---

### Task 1: Integraciona infrastruktura (`conftest.py`)

**Files:**
- Create: `tests/integration/conftest.py`
- Create: `tests/integration/test_infra.py`

**Interfaces:**
- Consumes: `db_mod._engine_key/_engines/_sessionmakers`, `Base.metadata`, `Config/BotConfig/DatabaseConfig/GodfatherConfig/ScheduleItem/ServiceItem`, `encrypt_token`, `build_app`
- Produces (za Task 2 i 3):
  - konstanta `MASTER_KEY_HEX`
  - klasa `SqliteDbCfg(DatabaseConfig)` sa poljem `url_override: str`
  - funkcija `make_child_cfg(db_path, owner_id=555000111) -> Config`
  - fixture `master_key` (autouse), `app_db`, `patch_config`, `child_app`, `seed_child`

- [ ] **Step 1: Napiši failing infra smoke test**

`tests/integration/test_infra.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, text

from src.models.child import Appointment
from src.models.father import BotRegistry
from src.models.godfather import SystemReport


async def test_all_schemas_created_on_shared_sqlite(app_db):
    async with app_db.engine.connect() as conn:
        child = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='appointments'")
        )
        father = await conn.execute(
            text("SELECT name FROM father.sqlite_master WHERE type='table' AND name='bot_registry'")
        )
        gf = await conn.execute(
            text(
                "SELECT name FROM godfather.sqlite_master "
                "WHERE type='table' AND name='system_reports'"
            )
        )
    assert child.scalar() == "appointments"
    assert father.scalar() == "bot_registry"
    assert gf.scalar() == "system_reports"


async def test_models_query_through_attached_schemas(app_db):
    async with app_db.sm() as session:
        session.add(SystemReport(father_id="f1", report_date=datetime.now(timezone.utc)))
        await session.commit()
        reports = (await session.execute(select(SystemReport))).scalars().all()
        bots = (await session.execute(select(BotRegistry))).scalars().all()
        appts = (await session.execute(select(Appointment))).scalars().all()
    assert len(reports) == 1
    assert bots == []
    assert appts == []
```

- [ ] **Step 2: Pokreni da potvrdiš da pada**

Run: `.venv/bin/pytest tests/integration/test_infra.py --no-cov -q`
Expected: ERROR — fixture `app_db` nije definisan

- [ ] **Step 3: Implementiraj `tests/integration/conftest.py`**

```python
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from telegram import Bot

import src.bot.child as child_pkg
import src.config as config_mod
import src.handlers.booking as booking_pkg
from src import database as db_mod
from src.config import (
    BotConfig,
    Config,
    DatabaseConfig,
    GodfatherConfig,
    ScheduleItem,
    ServiceItem,
)
from src.models.base import Base
from src.security import encrypt_token

MASTER_KEY_HEX = "ab" * 32


@pytest.fixture(autouse=True)
def master_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", MASTER_KEY_HEX)


class SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


def make_child_cfg(db_path: Path, owner_id: int = 555000111) -> Config:
    db_cfg = SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema="testbot",
        url_override=f"sqlite+aiosqlite:///{db_path}",
    )
    return Config(
        bot=BotConfig(
            token_encrypted=encrypt_token("123456:TEST-TOKEN"),
            owner_id=owner_id,
            template="frizer",
            location="Centar",
            booking_horizon_days=30,
            services=[ServiceItem(name="\u0160i\u0161anje", duration_minutes=30, price=1500)],
            schedule=[
                ScheduleItem(day_of_week=d, start_time="09:00", end_time="17:00")
                for d in range(7)
            ],
        ),
        database=db_cfg,
        godfather=GodfatherConfig(api_key=MASTER_KEY_HEX),
    )


@pytest_asyncio.fixture
async def app_db(tmp_path: Path):
    db_path = tmp_path / "integration.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{db_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{db_path}' AS godfather")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(engine, expire_on_commit=False)

    def register(cfg: DatabaseConfig) -> None:
        key = db_mod._engine_key(cfg)
        db_mod._engines[key] = engine
        db_mod._sessionmakers[key] = sm

    yield SimpleNamespace(engine=engine, sm=sm, path=db_path, register=register)

    await engine.dispose()
    db_mod._engines.clear()
    db_mod._sessionmakers.clear()


@pytest.fixture
def patch_config(monkeypatch, app_db):
    def _patch(cfg: Config) -> Config:
        app_db.register(cfg.database)

        async def fake_load(bot_id: str) -> Config:
            return cfg

        monkeypatch.setattr(config_mod, "load_config", fake_load)
        monkeypatch.setattr(child_pkg, "load_config", fake_load)
        monkeypatch.setattr(booking_pkg, "load_config", fake_load)
        return cfg

    return _patch


@pytest_asyncio.fixture
async def child_app(patch_config, app_db):
    from unittest.mock import AsyncMock

    from src.bot.child.main import build_app

    cfg = patch_config(make_child_cfg(app_db.path))
    app = build_app("testbot")
    await app.initialize()
    app.bot = AsyncMock(spec=Bot)
    app.bot.id = 999000222
    app.bot.username = "test_child_bot"
    # Startup kontrakt (src/bot/child/startup.py:55) bez post_init-a:
    app.bot_data["_sessionmaker"] = app_db.sm
    app.bot_data["_owner_id"] = cfg.bot.owner_id
    yield SimpleNamespace(app=app, cfg=cfg, bot=app.bot)
    await app.shutdown()


@pytest_asyncio.fixture
async def seed_child(child_app, app_db):
    from src.models.child import Employee, EmployeeService, Owner, Service

    ns = child_app
    async with app_db.sm() as session:
        owner = Owner(telegram_id=ns.cfg.bot.owner_id, name="Vlasnik")
        session.add(owner)
        await session.flush()
        svc = Service(
            owner_id=owner.id,
            name="\u0160i\u0161anje",
            duration_minutes=30,
            price=1500,
            is_active=True,
        )
        session.add(svc)
        await session.flush()
        emp = Employee(owner_id=owner.id, name="Mika", telegram_id=888777, is_active=True)
        session.add(emp)
        await session.flush()
        session.add(EmployeeService(employee_id=emp.id, service_id=svc.id))
        await session.commit()
        ids = {"owner": owner.id, "service": svc.id, "employee": emp.id}
    # queries (_get_overrides) i notifikacije čitaju _owner_db_id iz bot_data:
    ns.app.bot_data["_owner_db_id"] = ids["owner"]
    ns.ids = ids
    return ns
```

- [ ] **Step 4: Pokreni infra test**

Run: `.venv/bin/pytest tests/integration/test_infra.py --no-cov -q`
Expected: `2 passed`. Ako pukne sa "unknown database father": ATTACH listener se ne izvršava — proveri da je listener registrovan na `engine.sync_engine` PRE bilo kog upita.

- [ ] **Step 5: Commit**

```bash
git add tests/integration/conftest.py tests/integration/test_infra.py
git commit -m "test(f5-10): integration conftest — shared sqlite sa ATTACH schemaama + child_app"
```

---

### Task 2: Lanac 1 — Booking flow

**Files:**
- Create: `tests/integration/test_booking_flow.py`

**Interfaces:**
- Consumes: fixtures `child_app`, `seed_child` (Task 1); `_get_available_slots` iz `src/handlers/booking/queries.py:136`; `booking_callback_handler` pattern (`booking_core.py:383`) prihvata `svc:<idx>`, `date:<iso>`, `slot:<HH:MM:SS>`, `book_confirm`; kraj toka zove `send_event_to_father` (`booking_notifications.py:117`)
- Produces: ništa (listni task)

**Napomena o dizajnu dupli-testa:** drugi wizard run mora eksplicitno ponoviti ISTI `slot:<HH:MM:SS>` (slot selekcija ne validira zauzeće; dupla rezervacija hvata se tek u `_confirm_booking` proverom postojećeg confirmed termina istog klijenta). Ako bi test ponovo birao `slots[0]`, zauzet slot više nije u listi pa bi bio zakazio DRUGI termin — odbijenica se nikad ne bi okinula.

- [ ] **Step 1: Napiši testove**

`tests/integration/test_booking_flow.py`:

```python
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from telegram import Update

import src.handlers.booking.booking_notifications as booking_notifications
from src.handlers.booking.queries import _get_available_slots
from src.models.child import Appointment, ClientHistory

_counter = iter(range(1, 10_000))


def _next_id() -> int:
    return next(_counter)


def _cb_update(ns, data: str, user_id: int = 777111, chat_id: int = 100555) -> Update:
    payload = {
        "update_id": _next_id(),
        "callback_query": {
            "id": f"cb{_next_id()}",
            "from": {"id": user_id, "is_bot": False, "first_name": "Klijent"},
            "chat_instance": "ci1",
            "data": data,
            "message": {
                "message_id": _next_id(),
                "date": 1700000000,
                "chat": {"id": chat_id, "type": "private", "first_name": "Klijent"},
                "from": {
                    "id": ns.bot.id,
                    "is_bot": True,
                    "first_name": "TestBot",
                    "username": ns.bot.username,
                },
            },
        },
    }
    return Update.de_json(payload, ns.bot)


def _mk_ctx(ns) -> SimpleNamespace:
    return SimpleNamespace(bot=ns.bot, bot_data=dict(ns.app.bot_data), user_data={})


async def _first_slot(ns, day: date) -> str:
    ctx = _mk_ctx(ns)
    ctx.user_data["selected_service"] = ns.cfg.bot.services[0]
    slots = await _get_available_slots(ns.cfg, day, ctx)
    assert slots, f"Nema slotova za {day}"
    t = slots[0].start
    return f"{t.hour:02d}:{t.minute:02d}:{t.second:02d}"


async def _run_wizard(ns, day: date, slot_data: str) -> None:
    for data in ("svc:0", f"date:{day.isoformat()}", f"slot:{slot_data}", "book_confirm"):
        await ns.app.process_update(_cb_update(ns, data))


@pytest.mark.asyncio
async def test_booking_wizard_creates_appointment_and_sends_ics(seed_child, monkeypatch):
    ns = seed_child
    event_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(booking_notifications, "send_event_to_father", event_mock)

    day = date.today() + timedelta(days=1)
    slot_data = await _first_slot(ns, day)

    await _run_wizard(ns, day, slot_data)

    async with ns.app.bot_data["_sessionmaker"]() as session:
        appts = (
            (
                await session.execute(
                    select(Appointment).where(Appointment.status == "confirmed")
                )
            )
            .scalars()
            .all()
        )
        history = (await session.execute(select(ClientHistory))).scalars().all()
    assert len(appts) == 1
    a = appts[0]
    assert a.client_telegram_id == 777111
    assert a.appointment_date == day
    assert a.start_time.strftime("%H:%M:%S") == slot_data
    assert a.cancellation_code
    assert len(history) == 1

    texts = [c.kwargs.get("text", "") for c in ns.bot.edit_message_text.call_args_list]
    assert any("Termin uspešno zakazan" in t for t in texts)

    docs = [c.kwargs for c in ns.bot.send_document.call_args_list]
    assert docs, "ICS dokument nije poslat"
    first = docs[0]
    assert first["document"].filename == "termin.ics"
    content = first["document"].input_file_content
    assert b"BEGIN:VCALENDAR" in content
    assert "\u0160i\u0161anje".encode() in content

    sent_chat_ids = [c.kwargs.get("chat_id") for c in ns.bot.send_message.call_args_list]
    assert ns.cfg.bot.owner_id in sent_chat_ids
    assert 888777 in sent_chat_ids  # zaposleni takođe dobija notifikaciju

    emp_docs = [
        c.kwargs
        for c in ns.bot.send_document.call_args_list
        if c.kwargs.get("chat_id") == 888777
    ]
    assert emp_docs and b"BEGIN:VCALENDAR" in emp_docs[0]["document"].input_file_content

    event_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_duplicate_slot_booking_rejected(seed_child):
    ns = seed_child
    day = date.today() + timedelta(days=2)
    slot_data = await _first_slot(ns, day)

    await _run_wizard(ns, day, slot_data)
    ns.bot.reset_mock()

    # ISTI slot eksplicitno — selekcija ne validira zauzeće, tek confirm odbija:
    await _run_wizard(ns, day, slot_data)

    texts = [c.kwargs.get("text", "") for c in ns.bot.edit_message_text.call_args_list]
    assert any("Već imate zakazan termin" in t for t in texts)

    async with ns.app.bot_data["_sessionmaker"]() as session:
        appts = (
            (
                await session.execute(
                    select(Appointment).where(Appointment.status == "confirmed")
                )
            )
            .scalars()
            .all()
        )
    assert len(appts) == 1
```

- [ ] **Step 2: Dovedi do zelenog — poznate korekcije (samo u test fajlu)**

- Ako `InputFile` nema atribut `input_file_content`: proveri stvarno ime preko `dir(first["document"])` i koristi ga.
- Ako `generate_slots` vrati prazno za sutra (logika radnog vremena): pomeri datum na `timedelta(days=3)` u oba testa.
- Ako PTB verzija prosleđuje `edit_message_text` drugačije: svi pozivi ionako završavaju na AsyncMock botu — proveri `ns.bot.method_calls` za tačno ime.

Run: `.venv/bin/pytest tests/integration/test_booking_flow.py --no-cov -q`
Expected: `2 passed`

- [ ] **Step 3: Unit suite zelen**

Run: `.venv/bin/pytest tests/unit -q --no-cov | tail -1`
Expected: `2268 passed`, 0 failed

- [ ] **Step 4: Commit**

```bash
git add tests/integration/test_booking_flow.py
git commit -m "test(f5-10): booking lanac end-to-end — wizard, appointment red, ICS, notifikacije"
```

---

### Task 3: Lanac 2 — Father→Godfather report lanac

**Files:**
- Create: `tests/integration/test_report_chain.py`

**Interfaces:**
- Consumes: fixture `app_db` (Task 1); `bots_routes` iz `src/godfather/routes/bots.py`; ruta `/api/system-report` (`bots.py:99` — auth `X-API-Key` vs `BOT_MASTER_KEY`, 404 za neregistrovanog `father_id`); `forward_system_report` (`godfather_forwarder.py:126`) čije agregacija (`:36`) računa: `total_bots`=broj `BotRegistry` redova, `active_bots`=filter `is_active`, `total_revenue`=suma `DailyReport.revenue`, `total_appointments`=suma `DailyReport.total_appointments`, `father_id` hardkodiran `"father1"`; `cmd_reports` (`godfather/telegram/handlers.py:130`) čita `context.application.bot_data["db_cfg"]`, `require_owner` traži `bot_data["owner_id"]`
- Produces: ništa (listni task)

- [ ] **Step 1: Napiši testove**

`tests/integration/test_report_chain.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select

import src.config as config_mod
from src.godfather.routes.bots import routes as bots_routes
from src.godfather.telegram.handlers import cmd_reports
from src.models.father import BotRegistry, DailyReport
from src.models.godfather import FatherRegistry, SystemReport
from src.services.godfather_forwarder import forward_system_report

from tests.integration.conftest import MASTER_KEY_HEX, SqliteDbCfg, make_child_cfg


def _cfg_for(db_path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="", port=0, user="", password="", database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{db_path}",
    )


@pytest_asyncio.fixture
async def gf_server(app_db):
    async with app_db.sm() as session:
        session.add(BotRegistry(
            bot_id="frizer-01", token_encrypted="", owner_telegram_id=111,
            status="active", is_active=True,
        ))
        for rev, appt in ((2500.0, 3), (2500.0, 5)):
            session.add(DailyReport(
                bot_id="frizer-01", report_date=datetime.now(timezone.utc),
                total_appointments=appt, revenue=rev,
            ))
        session.add(FatherRegistry(father_id="father1", api_key_hash="", status="active"))
        await session.commit()

    gf_cfg = _cfg_for(app_db.path, "godfather")
    app_db.register(gf_cfg)

    app = web.Application()
    app.add_routes(bots_routes)
    app["db_cfg"] = gf_cfg
    client = TestClient(TestServer(app))
    await client.start_server()
    yield SimpleNamespace(client=client, sm=app_db.sm, gf_cfg=gf_cfg, path=app_db.path)
    await client.close()


@pytest.mark.asyncio
async def test_report_chain_api_and_404(gf_server, monkeypatch):
    headers = {"X-API-Key": MASTER_KEY_HEX}

    resp = await gf_server.client.post(
        "/api/system-report", json={"father_id": "ghost"}, headers=headers
    )
    assert resp.status == 404

    father_side_cfg = make_child_cfg(gf_server.path)
    father_side_cfg.godfather.api_url = str(gf_server.client.make_url("/")).rstrip("/")
    father_side_cfg.godfather.api_key = MASTER_KEY_HEX
    monkeypatch.setattr(config_mod, "load_config", lambda bot_id: father_side_cfg)

    fake_app = {"_bot_id": "frizer-01", "db_cfg": _cfg_for(gf_server.path, "father")}
    result = await forward_system_report(fake_app)

    assert result == {"method": "api", "success": True}

    async with gf_server.sm() as session:
        reports = (await session.execute(select(SystemReport))).scalars().all()
    assert len(reports) == 1
    r = reports[0]
    assert r.father_id == "father1"
    assert r.total_bots == 1
    assert r.active_bots == 1
    assert r.total_revenue == 5000.0
    assert r.total_appointments == 8


@pytest.mark.asyncio
async def test_cmd_reports_reads_report_from_gf_db(gf_server):
    async with gf_server.sm() as session:
        session.add(SystemReport(
            father_id="father1", report_date=datetime.now(timezone.utc),
            total_bots=2, active_bots=2, total_appointments=7,
            total_revenue=9000.0, total_clients=15, trends="rast",
        ))
        await session.commit()

    update = AsyncMock()
    update.effective_user.id = 42
    context = AsyncMock()
    context.application.bot_data = {"db_cfg": gf_server.gf_cfg, "owner_id": 42}
    context.args = []

    await cmd_reports(update, context)

    text = update.message.reply_text.call_args.args[0]
    digits = "".join(ch for ch in text if ch.isdigit())
    assert "9000" in digits
    assert "REPORT" in text.upper()
```

- [ ] **Step 2: Dovedi do zelenog — poznate korekcije (samo u test fajlu)**

- Ako `forward_system_report` vrati `{"method": "none", ...}`: proveri da `api_url` NEMA trailing slash i da je `X-API-Key` jednak `BOT_MASTER_KEY` env-u (autouse fixture).
- Ako formatter formatira 9000 kao "9.000" ili "9000,00": `digits` assert već pokriva sve varijante ("9000" mora postojati u ciframa).
- Ako ruta javi 500: proveri da `app["db_cfg"]` ima registrovan engine (`app_db.register(gf_cfg)` u fixture-u).

Run: `.venv/bin/pytest tests/integration/test_report_chain.py --no-cov -q`
Expected: `2 passed`

- [ ] **Step 3: Unit suite zelen**

Run: `.venv/bin/pytest tests/unit -q --no-cov | tail -1`
Expected: `2268 passed`, 0 failed

- [ ] **Step 4: Commit**

```bash
git add tests/integration/test_report_chain.py
git commit -m "test(f5-10): father→godfather report lanac — API ruta, agregacija, /reports roundtrip"
```

---

### Task 4: Postgres marker + backlog descoping + zatvaranje F5-10

**Files:**
- Modify: `pyproject.toml` (~l.60, markers)
- Modify: `docs/superpowers/backlog.md` (F5-10 zatvaranje + nova stavka PG varijanta)
- Modify: `docs/superpowers/specs/2026-08-23-f5-10-integration-tests-design.md` (Status)

**Interfaces:** — (dokumentacija/konfig)

- [ ] **Step 1: Registruj postgres marker**

U `[tool.pytest.ini_options]` markers listu dodati red (zadržati postojeće unose):

```toml
    "postgres: Integration varijanta na pravom Postgresu (TEST_DATABASE_URL)",
```

- [ ] **Step 2: Backlog — nova stavka za PG varijantu**

U aktivni deo backlog-a dodati:

```markdown
| F5-10a | Integration Postgres varijanta (TEST_DATABASE_URL + CREATE SCHEMA, marker `postgres`) | Nizak |
```

- [ ] **Step 3: Verifikacija**

Run: `.venv/bin/pytest tests/integration --no-cov -q | tail -1 && .venv/bin/pytest tests/unit -q --no-cov | tail -1 && .venv/bin/ruff check .`
Expected: integration `6 passed`; unit `2268+ passed`; ruff "All checks passed!"

- [ ] **Step 4: Statusi dokumenata**

Backlog F5-10 red:

```markdown
| F5-10 | e2e/integration testovi (nastavak) | Srednji | ✅ Zatvoren 2026-08-23 |
```

Spec status:

```markdown
**Status:** Realizovano (2026-08-23, grana `feat/f5-10-integration-tests`; PG varijanta descopovana u F5-10a)
```

- [ ] **Step 5: Commit + merge**

```bash
git add pyproject.toml docs/superpowers/backlog.md docs/superpowers/specs/2026-08-23-f5-10-integration-tests-design.md
git commit -m "chore(f5-10): postgres marker + PG varijanta descopovana u F5-10a, backlog/spec zatvoreni"
git checkout main && git merge --ff-only feat/f5-10-integration-tests && git branch -d feat/f5-10-integration-tests
```
