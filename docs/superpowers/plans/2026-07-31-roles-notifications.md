# Roles, Employee Invite & Booking Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepoznati role (vlasnik/radnik/klijent) pri Start-u, uvesti pozivni link sa jednokratnim kodom za radnika, slati tekstualna obaveštenja radniku+vlasniku pri zakazivanju, omogućiti povezivanje usluga preko menija, i beležiti događaje na Father bot.

**Architecture:** `start()` (src/bot/child/handlers.py) prelazi sa `resolve_scope` na već postojeći async `resolve_role` (src/services/guidance.py) koji radi DB lookup `Employee.telegram_id`. Novi `EMPLOYEE_KEYBOARD` + grane u `on_menu_text` rutiraju tekst radnika na postojeće employee handler-e. `/dodaj_zaposlenog` bez Telegram ID-a generiše `invite_code` i vlasnik dobija deep-link `?start=zaposleni_<kod>`; Start sa kodom upisuje `telegram_id`, čisti kod (jednokratno). `_confirm_booking` nakon commit-a šalje tekstualne poruke radniku i vlasniku (set → dedup ako su isti). Father dobija novu tabelu `bot_events` + `POST /api/event`, child šalje događaje best-effort preko `send_event_to_father`.

**Tech Stack:** Python 3.14, python-telegram-bot 22.8, SQLAlchemy 2 async, alembic (render_as_batch za sqlite), aiohttp, pytest + pytest-asyncio (`asyncio_mode="auto"`), ruff (line-length 100).

## Global Constraints

- **Svaka promena ima test** (AGENTS.md pravilo). Nema izuzetaka.
- Telegram pravilo: bot NE MOŽE da piše korisniku pre prvog Start — zato se `telegram_id` radniku upisuje kroz `?start=zaposleni_<kod>`.
- Radnik i vlasnik dobijaju SAMO tekstualno obaveštenje — **bez .ics**; .ics dobija isključivo klijent.
- Pozivni kod NEMA rok trajanja; jednokratan je (troši se prvom aktivacijom).
- Vlasnik=radnik (single-user) → tačno jedna poruka (dedup preko `set`).
- Ako radnik nema `telegram_id` → loguj warning, vlasnik ipak dobije poruku.
- Father nedostupan → loguj warning, flow se ne ruši (sve `send_*_to_father` vraćaju `bool` i hvataju `Exception`).
- `/dodaj_uslugu_zaposlenom <id> <id>` ostaje kao low-level komanda.
- Izbegavaj logiku copy-paste: employee schedule/appointments tekst handler-i dele formatiranje sa guidance.py.
- Verzije: pytest>=8.0, pytest-asyncio>=0.24, pytest-aiohttp>=1.1.1.

---

### Task 1: Model + alembic migracija (invite_code + bot_events)

**Files:**
- Modify: `src/models/child.py:112-128` (Employee klasa)
- Modify: `src/models/father.py` (dodati `BotEvent` na kraj)
- Create: `alembic/versions/b2c3d4e5f6a7_add_invite_code_and_bot_events.py`
- Test: `tests/unit/test_alembic.py`, `tests/unit/test_models.py`

**Interfaces:**
- Consumes: postojeći `Base`, `IdentifiedMixin`, `TimestampMixin`, `FATHER_SCHEMA` iz `src/models/base.py` / `src/models/father.py`
- Produces: `Employee.invite_code` (String(64), unique, nullable) — koristi Task 3/5; `BotEvent(bot_id, event_type, payload_json)` — koristi Task 2; alembic revision `b2c3d4e5f6a7` (down_revision `a1b2c3d4e5f6`)

- [ ] **Step 1: Write the failing model tests**

Dodaj u `tests/unit/test_models.py`:

```python
from src.models.child import Employee
from src.models.father import BotEvent


class TestEmployeeInviteCode:
    def test_has_invite_code_column(self):
        cols = {c.name for c in Employee.__table__.columns}
        assert "invite_code" in cols

    def test_invite_code_unique_and_nullable(self):
        col = Employee.__table__.columns["invite_code"]
        assert col.unique is True
        assert col.nullable is True


class TestBotEvent:
    def test_table_and_columns(self):
        assert BotEvent.__tablename__ == "bot_events"
        cols = {c.name for c in BotEvent.__table__.columns}
        assert {"bot_id", "event_type", "payload_json", "id"} <= cols
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_models.py -q`
Expected: FAIL — `Employee`/`BotEvent` nemaju `invite_code`/`bot_events` (AttributeError / AssertionError).

- [ ] **Step 3: Add model columns**

U `src/models/child.py`, u klasu `Employee` (posle `is_active` linije):

```python
    invite_code: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
```

Na kraj `src/models/father.py`:

```python
class BotEvent(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_events"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
```

- [ ] **Step 4: Write the failing alembic test**

U `tests/unit/test_alembic.py` dodaj (posle `TestAlembicMigration`):

```python
    def test_invite_code_and_bot_events_after_upgrade(self, tmp_db):
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "56d4ebcf69af")
        _create_child_tables(tmp_db)
        upgrade(cfg, "b2c3d4e5f6a7")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        emp_cols = {row[1] for row in conn.execute("PRAGMA table_info(employees)")}
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        conn.close()

        assert "invite_code" in emp_cols
        assert "bot_events" in tables
```

- [ ] **Step 5: Run alembic test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_alembic.py::TestAlembicMigration::test_invite_code_and_bot_events_after_upgrade -q`
Expected: FAIL — nema migracije `b2c3d4e5f6a7` (alembic `Can't locate revision`).

- [ ] **Step 6: Create the migration**

Kreiraj `alembic/versions/b2c3d4e5f6a7_add_invite_code_and_bot_events.py`:

```python
"""add employee invite_code and bot events

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-07-31 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("employees") as batch_op:
        batch_op.add_column(sa.Column("invite_code", sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint("uq_employees_invite_code", ["invite_code"])

    op.create_table(
        "bot_events",
        sa.Column("bot_id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bot_events_bot_id", "bot_events", ["bot_id"])


def downgrade() -> None:
    op.drop_index("ix_bot_events_bot_id", table_name="bot_events")
    op.drop_table("bot_events")
    with op.batch_alter_table("employees") as batch_op:
        batch_op.drop_constraint("uq_employees_invite_code", type_="unique")
        batch_op.drop_column("invite_code")
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_models.py tests/unit/test_alembic.py -q`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add src/models/child.py src/models/father.py alembic/versions/b2c3d4e5f6a7_add_invite_code_and_bot_events.py tests/unit/test_models.py tests/unit/test_alembic.py
git commit -m "feat: add Employee.invite_code and father BotEvent model + migration"
```

---

### Task 2: Father `POST /api/event` ruta + `send_event_to_father`

**Files:**
- Create: `src/father/routes/events.py`
- Modify: `src/father/routes/__init__.py:7-14` (registracija)
- Modify: `src/services/registry_client.py` (dodati `send_event_to_father` na kraj)
- Test: `tests/unit/test_father_engine.py`, `tests/unit/test_registry_client.py`

**Interfaces:**
- Consumes: `BotEvent` (Task 1), `require_auth` (`src/father/auth.py`), `get_sessionmaker`, `_father_headers`/`FATHER_API_URL` (registry_client)
- Produces: `send_event_to_father(bot_id: str, event_type: str, payload: dict | None = None) -> bool` — koristi Task 3/5/6/8; ruta `POST /api/event` (payload JSON: `bot_id`, `event_type`, `payload`)

- [ ] **Step 1: Write the failing father route tests**

U `tests/unit/test_father_engine.py` dodaj klasu (posle `TestAnalyticsAggregateEndpoint`):

```python
class TestEventEndpoint:
    @pytest.fixture
    def event_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_event_requires_auth(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        resp = await client.post("/api/event", json={"bot_id": "test"})
        assert resp.status == 401

    async def test_event_missing_fields(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                json={"bot_id": "test"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_event_invalid_json(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                data=b"not json",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_event_no_db(self, aiohttp_client):
        app = web.Application()
        app.add_routes(routes)
        client = await aiohttp_client(app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                json={"bot_id": "test", "event_type": "x"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 503

    async def test_event_success(self, aiohttp_client, event_app):
        session = AsyncMock()
        session.__aenter__.return_value = session
        sm = MagicMock(return_value=session)

        with (
            patch("src.father.routes.events.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(event_app)
            resp = await client.post(
                "/api/event",
                json={
                    "bot_id": "test-bot",
                    "event_type": "appointment_booked",
                    "payload": {"service": "Sisanje", "date": "2026-08-01"},
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.bot_id == "test-bot"
        assert added.event_type == "appointment_booked"
        assert '"service"' in added.payload_json
        session.commit.assert_awaited_once()
```

- [ ] **Step 2: Run route tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_father_engine.py::TestEventEndpoint -q`
Expected: FAIL — `src.father.routes.events` ne postoji (ImportError/404).

- [ ] **Step 3: Write failing registry_client tests**

U `tests/unit/test_registry_client.py` dodaj klasu:

```python
from src.services.registry_client import send_event_to_father


class TestSendEventToFather:
    async def test_skips_if_no_master_key(self):
        with patch.dict("os.environ", clear=True):
            result = await send_event_to_father("test-bot", "appointment_booked", {"a": 1})
        assert result is False

    async def test_sends_event_successfully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200
        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father(
                "test-bot", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        session.post.assert_called_once()
        kwargs = session.post.call_args
        assert kwargs[0][0].endswith("/api/event")
        payload = kwargs[1]["json"]
        assert payload["bot_id"] == "test-bot"
        assert payload["event_type"] == "appointment_booked"
        assert payload["payload"]["service"] == "Sisanje"

    async def test_handles_failure_gracefully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 500
        session = AsyncMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father("test-bot", "x", {})
        assert result is False

    async def test_handles_connection_error(self):
        session = AsyncMock()
        session.post.side_effect = Exception("connection refused")

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father("test-bot", "x", {})
        assert result is False
```

- [ ] **Step 4: Run registry_client tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_registry_client.py::TestSendEventToFather -q`
Expected: FAIL — `ImportError: cannot import name 'send_event_to_father'`.

- [ ] **Step 5: Implement the route**

Kreiraj `src/father/routes/events.py`:

```python
from __future__ import annotations

import json
import logging

from aiohttp import web

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.models.father import BotEvent

logger = logging.getLogger(__name__)


@routes.post("/api/event")
@require_auth
async def handle_event_push(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    bot_id = body.get("bot_id")
    event_type = body.get("event_type")
    payload = body.get("payload")

    if not bot_id or not event_type:
        return web.json_response({"error": "missing fields"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "db not ready"}, status=503)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(
            BotEvent(
                bot_id=bot_id,
                event_type=event_type,
                payload_json=json.dumps(payload or {}, ensure_ascii=False),
            )
        )
        await session.commit()

    return web.json_response({"status": "ok"})
```

- [ ] **Step 6: Register the route**

U `src/father/routes/__init__.py` dodaj u import blok:

```python
    events,  # noqa: F401
```

- [ ] **Step 7: Implement `send_event_to_father`**

U `src/services/registry_client.py` dodaj na kraj:

```python
async def send_event_to_father(
    bot_id: str,
    event_type: str,
    payload: dict | None = None,
) -> bool:
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        return False

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{FATHER_API_URL}/api/event",
                json={
                    "bot_id": bot_id,
                    "event_type": event_type,
                    "payload": payload or {},
                },
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping event push")
        return False
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_father_engine.py::TestEventEndpoint tests/unit/test_registry_client.py::TestSendEventToFather -q`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add src/father/routes/events.py src/father/routes/__init__.py src/services/registry_client.py tests/unit/test_father_engine.py tests/unit/test_registry_client.py
git commit -m "feat: add father /api/event route and send_event_to_father client"
```

---

### Task 3: `start()` role recognition + `EMPLOYEE_KEYBOARD` + aktivacija pozivnog koda

**Files:**
- Modify: `src/bot/child/handlers.py` (`EMPLOYEE_KEYBOARD`, `start`, `_activate_employee_invite`)
- Modify: `src/bot/child/__init__.py:6-22` (export `EMPLOYEE_KEYBOARD`)
- Test: `tests/unit/test_child.py`, `tests/unit/test_menu.py`

**Interfaces:**
- Consumes: `resolve_role` (src/services/guidance.py:57), `Employee.invite_code` (Task 1), `send_event_to_father` (Task 2)
- Produces: `EMPLOYEE_KEYBOARD`; `_activate_employee_invite(update, context, code) -> None`; `start()` koristi `resolve_role` — koristi Task 4 (grane u `on_menu_text`)

- [ ] **Step 1: Write the failing tests**

Dodaj u `tests/unit/test_child.py` (u `TestGetScope` posle postojećih testova):

```python
    @pytest.fixture
    def start_context(self):
        update = MagicMock()
        update.message.reply_text = AsyncMock()
        update.effective_user.id = 456
        update.effective_user.first_name = "Milena"
        context = MagicMock()
        context.args = []
        context.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_owner_id": 123}
        context.user_data = {}
        return update, context

    @patch("src.bot.child.load_config")
    async def test_start_greets_owner(self, mock_load, start_context):
        from src.bot.child import OWNER_KEYBOARD, start

        update, context = start_context
        update.effective_user.id = 123
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await start(update, context)
        args, kwargs = update.message.reply_text.call_args
        assert "vlasnik" in args[0]
        assert kwargs["reply_markup"] is OWNER_KEYBOARD

    @patch("src.bot.child.load_config")
    async def test_start_greets_employee(self, mock_load, start_context):
        from src.bot.child import EMPLOYEE_KEYBOARD, start

        update, context = start_context
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")):
            await start(update, context)
        args, kwargs = update.message.reply_text.call_args
        assert "zaposleni" in args[0]
        assert kwargs["reply_markup"] is EMPLOYEE_KEYBOARD

    @patch("src.bot.child.load_config")
    async def test_start_greets_client(self, mock_load, start_context):
        from src.bot.child import CLIENT_KEYBOARD, start

        update, context = start_context
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
            await start(update, context)
        args, kwargs = update.message.reply_text.call_args
        assert "Izaberite opciju" in args[0]
        assert kwargs["reply_markup"] is CLIENT_KEYBOARD

    @patch("src.bot.child.load_config")
    async def test_start_activates_employee_invite(self, mock_load, start_context):
        from src.bot.child import EMPLOYEE_KEYBOARD, start

        update, context = start_context
        context.args = ["zaposleni_abc123"]
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg

        emp = MagicMock()
        emp.telegram_id = None
        emp.name = "Milena"
        emp.invite_code = "abc123"
        result = MagicMock()
        result.scalar_one_or_none.return_value = emp
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        session.commit = AsyncMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("sqlalchemy.select"),
            patch(
                "src.bot.child.handlers.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await start(update, context)

        assert emp.telegram_id == 456
        assert emp.invite_code is None
        session.commit.assert_awaited_once()
        args, kwargs = update.message.reply_text.call_args
        assert "zaposleni" in args[0]
        assert kwargs["reply_markup"] is EMPLOYEE_KEYBOARD
        mock_event.assert_awaited_once_with("test_bot", "employee_invite_activated", {
            "employee_name": "Milena",
            "telegram_id": 456,
        })

    @patch("src.bot.child.load_config")
    async def test_start_unknown_invite_code_logs_warning(self, mock_load, start_context, caplog):
        import logging

        from src.bot.child import CLIENT_KEYBOARD, start

        update, context = start_context
        context.args = ["zaposleni_nepoznat"]
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load.return_value = mock_cfg

        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("sqlalchemy.select"),
            caplog.at_level(logging.WARNING, logger="src.bot.child.handlers"),
        ):
            await start(update, context)

        args, kwargs = update.message.reply_text.call_args
        assert "Izaberite opciju" in args[0]
        assert kwargs["reply_markup"] is CLIENT_KEYBOARD
        assert any("invite" in r.getMessage().lower() for r in caplog.records)
```

Dodaj u `tests/unit/test_menu.py` (u `TestKeyboards`, posle `test_client_keyboard_has_expected_buttons`):

```python
    def test_employee_keyboard_has_expected_buttons(self):
        from src.bot.child import EMPLOYEE_KEYBOARD

        texts = _collect_keyboard_texts(EMPLOYEE_KEYBOARD)
        assert texts == {"🗓 Moj raspored", "📅 Moji termini"}

    def test_employee_buttons_in_menu_handlers(self):
        from src.bot.child import EMPLOYEE_KEYBOARD

        for t in _collect_keyboard_texts(EMPLOYEE_KEYBOARD):
            assert t in MENU_HANDLERS, f"{t} missing from MENU_HANDLERS"
```

Ažuriraj u `tests/unit/test_menu.py` postojeći `test_all_menu_handlers_have_corresponding_keyboard_button` da uključi i employee tastaturu:

```python
    def test_all_menu_handlers_have_corresponding_keyboard_button(self):
        from src.bot.child import EMPLOYEE_KEYBOARD

        all_texts = (
            _collect_keyboard_texts(OWNER_KEYBOARD)
            | _collect_keyboard_texts(CLIENT_KEYBOARD)
            | _collect_keyboard_texts(EMPLOYEE_KEYBOARD)
        )
        for t in MENU_HANDLERS:
            assert t in all_texts, f"{t} in MENU_HANDLERS but not in any keyboard"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_child.py tests/unit/test_menu.py -q`
Expected: FAIL — `EMPLOYEE_KEYBOARD` ne postoji (ImportError) i `start` ne koristi `resolve_role`.

- [ ] **Step 3: Implement the changes**

U `src/bot/child/handlers.py`:

Dodaj import na vrhu (posle `from src.services.auth import ...`):

```python
import logging

from sqlalchemy import select

from src.models.child import Employee
from src.services.guidance import resolve_role
from src.services.registry_client import send_event_to_father
```

`logging` staviti među standardne importe (`import logging`), a `logger = logging.getLogger(__name__)` odmah posle importa modula. Dodaj `EMPLOYEE_KEYBOARD` posle `CLIENT_KEYBOARD`:

```python
EMPLOYEE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🗓 Moj raspored", "📅 Moji termini"],
    ],
    resize_keyboard=True,
)
```

Zameni `start`:

```python
async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
    sm = context.bot_data.get("_sessionmaker")
    user = update.effective_user
    if not sm or not user:
        return

    async with sm() as session:
        result = await session.execute(
            select(Employee).where(Employee.invite_code == code)
        )
        emp = result.scalar_one_or_none()
        if not emp:
            logger.warning("Unknown or used employee invite code: %s", code)
            return
        if emp.telegram_id is None:
            emp.telegram_id = user.id
        emp.invite_code = None
        await session.commit()
        employee_name = emp.name

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    owner_id = context.bot_data.get("_owner_id") or cfg.bot.owner_id
    scope = _get_scope(update, owner_id)
    _store_scope(context, scope)

    if context.args and context.args[0].startswith("zaposleni_"):
        code = context.args[0][len("zaposleni_"):]
        await _activate_employee_invite(update, context, code)

    role = await resolve_role(update, context)
    user = update.effective_user
    name = user.first_name if user else ""

    if role == "owner":
        await update.message.reply_text(
            f"Dobrodošli {name}! (vlasnik)",
            reply_markup=OWNER_KEYBOARD,
        )
        await _maybe_start_onboarding(update, context)
    elif role == "employee":
        await update.message.reply_text(
            f"Dobrodošli {name}! (zaposleni)",
            reply_markup=EMPLOYEE_KEYBOARD,
        )
    else:
        await update.message.reply_text(
            "Dobrodošli! Izaberite opciju:",
            reply_markup=CLIENT_KEYBOARD,
        )
```

U `src/bot/child/__init__.py`, u import blok iz `handlers` dodaj `EMPLOYEE_KEYBOARD` (pre `CLIENT_KEYBOARD`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_child.py tests/unit/test_menu.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/handlers.py src/bot/child/__init__.py tests/unit/test_child.py tests/unit/test_menu.py
git commit -m "feat: role-based start greeting, employee keyboard and invite code activation"
```

---

### Task 4: Employee tekst handler-i (raspored + termini) i rutiranje u `on_menu_text`

**Files:**
- Modify: `src/handlers/guidance.py` (dodati `show_employee_schedule`, `show_employee_appointments`)
- Modify: `src/bot/child/handlers.py` (`on_menu_text` grane, `MENU_HANDLERS`)
- Modify: `src/bot/child/__init__.py` (export dve funkcije)
- Test: `tests/unit/test_menu.py`, `tests/unit/test_guidance.py`

**Interfaces:**
- Consumes: `EMPLOYEE_KEYBOARD` (Task 3), `DAY_NAMES_REVERSE`, `select`, `Employee`, `EmployeeSchedule`, `Appointment` (guidance.py)
- Produces: `show_employee_schedule(update, context)`, `show_employee_appointments(update, context)` — tekst verzije employee handler-a; `on_menu_text` rutira "🗓 Moj raspored" i "📅 Moji termini"

- [ ] **Step 1: Write the failing tests**

U `tests/unit/test_menu.py`, u `TestOnMenuText`, dodaj:

```python
    async def test_routes_moj_raspored(self, update_context):
        update, context = update_context
        update.message.text = "🗓 Moj raspored"
        with patch("src.bot.child.show_employee_schedule") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with patch("src.bot.child.show_employee_appointments") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)
```

U `tests/unit/test_guidance.py`, posle `TestEmployeeHelpActionAppointments`, dodaj:

```python
class TestShowEmployeeSchedule:
    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.effective_user.id = 456
        return u

    async def test_no_sessionmaker(self, update):
        from src.handlers.guidance import show_employee_schedule

        context = MagicMock()
        context.bot_data = {"_sessionmaker": None}
        await show_employee_schedule(update, context)
        update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.")

    async def test_employee_not_found(self, update):
        from src.handlers.guidance import show_employee_schedule

        result = MagicMock()
        result.scalars.return_value.first.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        update.message.reply_text.assert_awaited_once_with("Niste prepoznati kao zaposleni.")

    async def test_no_entries(self, update):
        from src.handlers.guidance import show_employee_schedule

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Raspored za Milena" in text
        assert "globalni" in text

    async def test_with_entries(self, update):
        from src.handlers.guidance import show_employee_schedule

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        entry = MagicMock()
        entry.day_of_week = 1
        entry.start_time.strftime.return_value = "09:00"
        entry.end_time.strftime.return_value = "17:00"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [entry]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "uto" in text
        assert "09:00" in text


class TestShowEmployeeAppointments:
    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.effective_user.id = 456
        return u

    async def test_no_sessionmaker(self, update):
        from src.handlers.guidance import show_employee_appointments

        context = MagicMock()
        context.bot_data = {"_sessionmaker": None}
        await show_employee_appointments(update, context)
        update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.")

    async def test_no_appointments(self, update):
        from src.handlers.guidance import show_employee_appointments

        emp = MagicMock()
        emp.id = 1
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_appointments(update, context)
        update.message.reply_text.assert_awaited_once_with("Nemate predstojećih termina.")

    async def test_with_appointments(self, update):
        from src.handlers.guidance import show_employee_appointments

        emp = MagicMock()
        emp.id = 1
        apt = MagicMock()
        apt.appointment_date.strftime.return_value = "22.07.2026"
        apt.start_time.strftime.return_value = "10:00"
        apt.client_name = "Marko"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [apt]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_appointments(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "22.07.2026" in text
        assert "Marko" in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_menu.py::TestOnMenuText tests/unit/test_guidance.py::TestShowEmployeeSchedule tests/unit/test_guidance.py::TestShowEmployeeAppointments -q`
Expected: FAIL — `show_employee_schedule`/`show_employee_appointments` ne postoje.

- [ ] **Step 3: Implement the text handlers**

U `src/handlers/guidance.py`, na kraj (posle `_handle_client_help_action`), dodaj:

```python
async def show_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        rows = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp_obj.id)
        )
        entries = rows.scalars().all()
    if not entries:
        await update.message.reply_text(
            f"Raspored za {emp_obj.name}:\nNema definisanog rasporeda — koristi se globalni."
        )
        return
    lines = [f"Raspored za {emp_obj.name}:"]
    for e in entries:
        day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
        s = e.start_time.strftime("%H:%M") if hasattr(e.start_time, "strftime") else str(e.start_time)
        es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
        lines.append(f"  {day_name}: {s} — {es}")
    await update.message.reply_text("\n".join(lines))


async def show_employee_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        result = await session.execute(
            select(Appointment)
            .where(
                Appointment.employee_id == emp_obj.id,
                Appointment.status == "confirmed",
                Appointment.appointment_date >= date.today(),
            )
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nemate predstojećih termina.")
        return
    lines = ["📅 Vaši termini:", ""]
    for a in apts:
        lines.append(
            f"• {a.appointment_date.strftime('%d.%m.%Y')} "
            f"{a.start_time.strftime('%H:%M')} — {a.client_name}"
        )
    await update.message.reply_text("\n".join(lines))
```

- [ ] **Step 4: Route in `on_menu_text` + `MENU_HANDLERS`**

U `src/bot/child/handlers.py`, dodaj u `MENU_HANDLERS`:

```python
    "🗓 Moj raspored": None,
    "📅 Moji termini": None,
```

U `on_menu_text`, posle grane `elif text == "📋 Usluge":` dodaj:

```python
    elif text == "🗓 Moj raspored":
        await _child.show_employee_schedule(update, context)
    elif text == "📅 Moji termini":
        await _child.show_employee_appointments(update, context)
```

U `src/bot/child/__init__.py`, dodaj:

```python
from src.handlers.guidance import (  # noqa: F401
    show_employee_appointments,
    show_employee_schedule,
)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_menu.py tests/unit/test_guidance.py -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance.py src/bot/child/handlers.py src/bot/child/__init__.py tests/unit/test_menu.py tests/unit/test_guidance.py
git commit -m "feat: text-based employee schedule/appointments handlers routed from menu"
```

---

### Task 5: `/dodaj_zaposlenog` generiše pozivni kod i link + `employee_added` događaj

**Files:**
- Modify: `src/handlers/employees.py` (`cmd_add_employee`)
- Test: `tests/unit/test_employee_handlers.py`

**Interfaces:**
- Consumes: `secrets`, `send_event_to_father` (Task 2), `Employee.invite_code` (Task 1)
- Produces: `/dodaj_zaposlenog <ime>` bez telegram_id kreira radnika sa `invite_code` i vraća link `t.me/<bot>?start=zaposleni_<kod>`; `employee_added` event

- [ ] **Step 1: Write the failing tests**

U `tests/unit/test_employee_handlers.py`, u `TestCmdAddEmployee`, zameni postojeći `test_adds_employee_without_telegram` i dodaj nove testove. Zameni:

```python
    @patch("src.handlers.employees.load_config")
    async def test_adds_employee_without_telegram(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert reply.startswith("Zaposleni Milena je dodat.")
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.name == "Milena"
        assert added.telegram_id is None
        assert added.invite_code

    @patch("src.handlers.employees.load_config")
    async def test_adds_employee_without_telegram_shows_invite_link(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        mock_update._mock_ctx = mock_context
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert "?start=zaposleni_" in reply
        assert "t.me/" in reply

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_without_telegram_emits_event(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.employees.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await cmd_add_employee(mock_update, mock_context)

        mock_event.assert_awaited_once_with("test_bot", "employee_added", {
            "employee_name": "Milena",
            "via_invite": True,
        })
```

Dodaj u `TestCmdAddEmployee`:

```python
    @patch("src.handlers.employees.load_config")
    async def test_add_employee_with_telegram_emits_event(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Petar", "98765"]
        mock_load.return_value = mock_cfg
        mock_context.bot.send_message = AsyncMock()
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.employees.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await cmd_add_employee(mock_update, mock_context)

        mock_event.assert_awaited_once_with("test_bot", "employee_added", {
            "employee_name": "Petar",
            "via_invite": False,
        })
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_handlers.py -q`
Expected: FAIL — `Employee()` ne prihvata `invite_code` (TypeError) / nema `send_event_to_father` importa u `employees.py`.

- [ ] **Step 3: Implement the changes**

U `src/handlers/employees.py`:

Dodaj na vrhu:

```python
import secrets
```

Dodaj u importe sa `src.services`:

```python
from src.services.registry_client import send_event_to_father
```

U `cmd_add_employee`, posle `telegram_id = ...` linije, dodaj:

```python
    invite_code = None
    if telegram_id is None:
        invite_code = secrets.token_urlsafe(24)
```

Zameni `Employee(...)` poziv da uključi `invite_code`:

```python
        emp = Employee(
            owner_id=owner_obj.id,
            name=name,
            telegram_id=telegram_id,
            invite_code=invite_code,
        )
```

Posle `await session.commit()`, dodaj emitovanje događaja (posle `reply = f"Zaposleni {name} je dodat."`):

```python
    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_added",
        {"employee_name": name, "via_invite": telegram_id is None},
    )
```

U `else` grani (kada `telegram_id` nije dat), zameni postojeći savetni tekst delom koji prikazuje pozivni link — zameni blok posle `reply += ...` (od `reply += ("\n\n💡 Da bi zaposleni...` do kraja te grane) sledećim:

```python
    else:
        bot_username = context.bot.username or "SalonLepote_bot"
        reply += (
            "\n\n📨 Podelite ovaj link radniku:\n"
            f"https://t.me/{bot_username}?start=zaposleni_{invite_code}"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_handlers.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/handlers/employees.py tests/unit/test_employee_handlers.py
git commit -m "feat: generate one-time invite link and emit employee_added event"
```

---

### Task 6: Obaveštenja radniku i vlasniku pri zakazivanju + `appointment_booked` događaj

**Files:**
- Modify: `src/handlers/booking/booking_core.py` (`_confirm_booking`, `logger`)
- Test: `tests/unit/test_booking.py`

**Interfaces:**
- Consumes: `Appointment`, `select`, `Employee` (models.child), `send_event_to_father` (Task 2)
- Produces: nakon commit-a u `_confirm_booking` → tekstualna poruka radniku (ako ima telegram_id) i vlasniku (dedup preko seta); `.ics` ostaje samo klijentu; `appointment_booked` event

- [ ] **Step 1: Write the failing tests**

U `tests/unit/test_booking.py`, posle `TestConfirmBookingErrorPaths`, dodaj:

```python
def _make_confirm_session(emp_telegram_id, owner_telegram_id):
    owner = MagicMock()
    owner.id = 1
    svc = MagicMock()
    svc.id = 10
    emp = MagicMock()
    emp.id = 5
    emp.name = "Milena"
    emp.telegram_id = emp_telegram_id

    result_emp = MagicMock()
    result_emp.scalar_one_or_none.return_value = emp

    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.execute = AsyncMock(return_value=result_emp)
    return owner, svc, emp, session


class TestConfirmBookingNotifications:
    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_sends_text_notification_to_employee_and_owner(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769

        owner, svc, emp, session = _make_confirm_session(emp_telegram_id=111, owner_telegram_id=8855637769)
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.handlers.booking.send_event_to_father", new=AsyncMock(return_value=True)) as mock_event,
            patch("src.handlers.booking.booking_core.select"),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        sent_chats = [c[1]["chat_id"] for c in mock_context.bot.send_message.await_args_list]
        assert set(sent_chats) == {111, 8855637769}
        text = mock_context.bot.send_message.await_args_list[0][0][0]
        assert "Novi termin" in text
        mock_context.bot.send_document.assert_awaited_once()
        mock_event.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_deduplicates_when_owner_is_employee(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 111

        owner, svc, emp, session = _make_confirm_session(emp_telegram_id=111, owner_telegram_id=111)
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.handlers.booking.send_event_to_father", new=AsyncMock(return_value=True)),
            patch("src.handlers.booking.booking_core.select"),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        assert mock_context.bot.send_message.await_count == 1

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_employee_without_telegram_still_notifies_owner(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg, caplog
    ):
        import logging

        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769

        owner, svc, emp, session = _make_confirm_session(emp_telegram_id=None, owner_telegram_id=8855637769)
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.handlers.booking.send_event_to_father", new=AsyncMock(return_value=True)),
            patch("src.handlers.booking.booking_core.select"),
            caplog.at_level(logging.WARNING, logger="src.handlers.booking.booking_core"),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        sent_chats = [c[1]["chat_id"] for c in mock_context.bot.send_message.await_args_list]
        assert sent_chats == [8855637769]
        assert any("no telegram_id" in r.getMessage() for r in caplog.records)

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_client_still_gets_ics_only(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769

        owner, svc, emp, session = _make_confirm_session(emp_telegram_id=111, owner_telegram_id=8855637769)
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch("src.handlers.booking.send_event_to_father", new=AsyncMock(return_value=True)),
            patch("src.handlers.booking.booking_core.select"),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        mock_context.bot.send_document.assert_awaited_once()
        doc_kwargs = mock_context.bot.send_document.await_args[1]
        assert doc_kwargs["chat_id"] == mock_update_cb.effective_chat.id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_booking.py::TestConfirmBookingNotifications -q`
Expected: FAIL — nema notifikacija u `_confirm_booking` (send_message nije pozvan).

- [ ] **Step 3: Implement the notifications**

U `src/handlers/booking/booking_core.py`:

Na vrhu, dodaj u importe (pored `from src.models.child import Appointment`):

```python
from src.models.child import Appointment, Employee
```

Dodaj u importe sa servisa (na kraj import bloka):

```python
from src.services.registry_client import send_event_to_father
```

U `_confirm_booking`, unutar `async with sm() as session:` bloka, posle bloka koji obrađuje `recurring_weeks` (posle for petlje koja dodaje buduće termine) i PRE `await _booking.update_client_history(...)`, dodaj hvatanje podataka o radniku:

```python
        emp_telegram_id = None
        if isinstance(emp_id, int):
            emp_result = await session.execute(
                select(Employee).where(Employee.id == emp_id)
            )
            emp_obj = emp_result.scalar_one_or_none()
            if emp_obj:
                emp_telegram_id = emp_obj.telegram_id
```

Posle `await session.commit()` i posle bloka koji šalje `.ics` dokument klijentu (`await context.bot.send_document(...)`), a PRE `context.user_data.clear()`, dodaj:

```python
    client_name = user.full_name if user else ""
    notif = (
        f"📅 Novi termin:\n"
        f"{service_item.name} — {slot.day.strftime('%d.%m.%Y')} "
        f"{slot.start.strftime('%H:%M')}\n"
        f"Klijent: {client_name}"
    )
    recipients = set()
    if emp_telegram_id:
        recipients.add(emp_telegram_id)
    recipients.add(cfg.bot.owner_id)
    if isinstance(emp_id, int) and not emp_telegram_id:
        logger.warning(
            "Appointment %s: assigned employee %s has no telegram_id; owner still notified",
            appointment.id,
            emp_id,
        )
    for tg in recipients:
        try:
            await context.bot.send_message(chat_id=tg, text=notif)
        except Exception as exc:
            logger.warning("Failed to notify %s: %s", tg, exc)

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "appointment_booked",
        {
            "service": service_item.name,
            "date": slot.day.isoformat(),
            "time": slot.start.strftime("%H:%M"),
            "employee_name": emp_obj.name if isinstance(emp_id, int) and emp_obj else None,
            "client_name": client_name,
        },
    )
```

Napomena: `emp_obj` mora biti vidljiv i posle `async with` bloka. Zato se deklaracija `emp_obj` mora obaviti unutar bloka, ali na način da je dostupna posle. Prilagodi korak gore tako da unutar bloka staviš `emp_obj = None` odmah na početku zajedno sa `emp_telegram_id` i dodeljuješ vrednost u if-grani. Event se koristi samo kada `isinstance(emp_id, int) and emp_obj`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_booking.py -q`
Expected: PASS (uključujući postojeće `TestConfirmBookingErrorPaths`)

- [ ] **Step 5: Commit**

```bash
git add src/handlers/booking/booking_core.py tests/unit/test_booking.py
git commit -m "feat: notify employee and owner about new appointment (text only) + event"
```

---

### Task 7: Meni za povezivanje usluga sa radnikom (inline keyboard)

**Files:**
- Modify: `src/handlers/employee_services.py`
- Modify: `src/bot/child/main.py` (registracija komande + callback handler-a)
- Test: `tests/unit/test_employee_handlers.py`

**Interfaces:**
- Consumes: `_get_owner_id`, `Owner`, `Employee`, `Service`, `EmployeeService`, `InlineKeyboardButton/Markup`
- Produces: komanda `/povezi_usluge` → bira zaposlenog → lista usluga sa toggle dugmadima; callback pattern `^esvc:`; postojeći `/dodaj_uslugu_zaposlenom` ostaje

- [ ] **Step 1: Write the failing tests**

U `tests/unit/test_employee_handlers.py`, na kraj dodaj:

```python
class TestLinkEmployeeServices:
    @pytest.fixture
    def mock_update(self) -> MagicMock:
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 8855637769
        update.callback_query = AsyncMock()
        update.callback_query.from_user = MagicMock()
        update.callback_query.from_user.id = 8855637769
        return update

    @pytest.fixture
    def mock_context(self) -> MagicMock:
        ctx = MagicMock()
        ctx.args = []
        ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        ctx.user_data = {}
        return ctx

    @patch("src.handlers.employee_services.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_update.effective_user.id = 999
        await cmd_link_services(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employee_services.load_config")
    async def test_shows_employee_picker(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [
            _make_employee(eid=1, name="Milena"),
            _make_employee(eid=2, name="Marko"),
        ]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_mock, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_link_services(mock_update, mock_context)
        _, kwargs = mock_update.message.reply_text.call_args
        kb = kwargs["reply_markup"]
        labels = [btn.text for row in kb.inline_keyboard for btn in row]
        assert "Milena" in labels
        assert "Marko" in labels

    @patch("src.handlers.employee_services.load_config")
    async def test_no_employees(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_mock, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_link_services(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Nemate registrovanih zaposlenih."
        )

    @patch("src.handlers.employee_services.load_config")
    async def test_pick_employee_shows_services(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import handle_employee_service_callback

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg
        mock_update.callback_query.data = "esvc:emp:1"

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = _make_employee(eid=1, name="Milena")
        svc1 = MagicMock(id=10, name="Sisanje")
        svc2 = MagicMock(id=11, name="Brijanje")
        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = [svc1, svc2]
        linked_result = MagicMock()
        linked_result.scalars.return_value.all.return_value = [MagicMock(service_id=10)]
        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[owner_mock, emp_mock, svc_result, linked_result]
        )
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await handle_employee_service_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()
        _, kwargs = mock_update.callback_query.edit_message_text.call_args
        labels = [btn.text for row in kwargs["reply_markup"].inline_keyboard for btn in row]
        assert any("Sisanje" in t for t in labels)
        assert any("Brijanje" in t for t in labels)

    @patch("src.handlers.employee_services.load_config")
    async def test_toggle_links_service(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import handle_employee_service_callback

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg
        mock_update.callback_query.data = "esvc:toggle:1:10"

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = _make_employee(eid=1, name="Milena")
        svc_mock = MagicMock()
        svc_mock.scalar_one_or_none.return_value = MagicMock(id=10, name="Sisanje")
        existing_mock = MagicMock()
        existing_mock.scalar_one_or_none.return_value = None
        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = [MagicMock(id=10, name="Sisanje")]
        linked_result = MagicMock()
        linked_result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[owner_mock, emp_mock, svc_mock, existing_mock, svc_result, linked_result]
        )
        session.add = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await handle_employee_service_callback(mock_update, mock_context)

        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.employee_id == 1
        assert added.service_id == 10
        session.commit.assert_awaited_once()
        mock_update.callback_query.edit_message_text.assert_awaited()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_handlers.py::TestLinkEmployeeServices -q`
Expected: FAIL — `cmd_link_services`/`handle_employee_service_callback` ne postoje (ImportError).

- [ ] **Step 3: Implement the menu flow**

U `src/handlers/employee_services.py`, dodaj importe:

```python
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes
```

(zameni postojeći `from telegram.ext import CommandHandler, ContextTypes`).

Dodaj na kraj fajla:

```python
async def cmd_link_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_tg_id = _get_owner_id(context)
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
        result = await session.execute(
            select(Employee).where(
                Employee.owner_id == owner_obj.id, Employee.is_active
            )
        )
        employees = result.scalars().all()

    if not employees:
        await update.message.reply_text("Nemate registrovanih zaposlenih.")
        return

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(e.name, callback_data=f"esvc:emp:{e.id}")]
            for e in employees
        ]
    )
    await update.message.reply_text("Izaberite zaposlenog:", reply_markup=kb)


async def handle_employee_service_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    owner_tg_id = _get_owner_id(context)
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        if data.startswith("esvc:emp:"):
            emp_id = int(data.split(":")[2])
            emp = await session.execute(
                select(Employee).where(
                    Employee.id == emp_id, Employee.owner_id == owner_obj.id
                )
            )
            emp_obj = emp.scalar_one_or_none()
            if not emp_obj:
                await query.edit_message_text("Zaposleni nije pronađen.")
                return
            services = await session.execute(
                select(Service).where(
                    Service.owner_id == owner_obj.id, Service.is_active
                )
            )
            services_list = services.scalars().all()
            linked = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == emp_id)
            )
            linked_ids = {ls.service_id for ls in linked.scalars().all()}
            buttons = []
            for s in services_list:
                mark = "✅ " if s.id in linked_ids else ""
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{mark}{s.name}",
                            callback_data=f"esvc:toggle:{emp_id}:{s.id}",
                        )
                    ]
                )
            buttons.append(
                [InlineKeyboardButton("🔙 Nazad", callback_data="esvc:list")]
            )
            await query.edit_message_text(
                f"Usluge za {emp_obj.name}:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return

        if data.startswith("esvc:toggle:"):
            _, _, emp_id_str, svc_id_str = data.split(":")
            emp_id = int(emp_id_str)
            svc_id = int(svc_id_str)
            emp = await session.execute(
                select(Employee).where(
                    Employee.id == emp_id, Employee.owner_id == owner_obj.id
                )
            )
            svc = await session.execute(
                select(Service).where(
                    Service.id == svc_id, Service.owner_id == owner_obj.id
                )
            )
            emp_obj = emp.scalar_one_or_none()
            svc_obj = svc.scalar_one_or_none()
            if not emp_obj or not svc_obj:
                await query.edit_message_text("Zaposleni ili usluga nije pronađena.")
                return
            existing = await session.execute(
                select(EmployeeService).where(
                    EmployeeService.employee_id == emp_id,
                    EmployeeService.service_id == svc_id,
                )
            )
            existing_row = existing.scalar_one_or_none()
            if existing_row:
                await session.delete(existing_row)
            else:
                session.add(EmployeeService(employee_id=emp_id, service_id=svc_id))
            await session.commit()

            services = await session.execute(
                select(Service).where(
                    Service.owner_id == owner_obj.id, Service.is_active
                )
            )
            services_list = services.scalars().all()
            linked = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == emp_id)
            )
            linked_ids = {ls.service_id for ls in linked.scalars().all()}
            buttons = []
            for s in services_list:
                mark = "✅ " if s.id in linked_ids else ""
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{mark}{s.name}",
                            callback_data=f"esvc:toggle:{emp_id}:{s.id}",
                        )
                    ]
                )
            buttons.append(
                [InlineKeyboardButton("🔙 Nazad", callback_data="esvc:list")]
            )
            await query.edit_message_text(
                f"Usluge za {emp_obj.name}:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return

        if data == "esvc:list":
            result = await session.execute(
                select(Employee).where(
                    Employee.owner_id == owner_obj.id, Employee.is_active
                )
            )
            employees = result.scalars().all()
            if not employees:
                await query.edit_message_text("Nemate registrovanih zaposlenih.")
                return
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(e.name, callback_data=f"esvc:emp:{e.id}")]
                    for e in employees
                ]
            )
            await query.edit_message_text("Izaberite zaposlenog:", reply_markup=kb)
            return


cmd_link_services_handler = CommandHandler("povezi_usluge", cmd_link_services)
employee_service_callback_handler = CallbackQueryHandler(
    handle_employee_service_callback, pattern=r"^esvc:"
)
```

- [ ] **Step 4: Register in main.py**

U `src/bot/child/main.py`, u import iz `src.handlers.employee_services` zameni:

```python
from src.handlers.employee_services import (
    cmd_add_employee_service_handler,
    cmd_link_services_handler,
    employee_service_callback_handler,
)
```

Posle `app.add_handler(cmd_add_employee_service_handler)` dodaj:

```python
    app.add_handler(cmd_link_services_handler)
    app.add_handler(employee_service_callback_handler)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_employee_handlers.py::TestLinkEmployeeServices tests/unit/test_child.py::TestBuildApp -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/handlers/employee_services.py src/bot/child/main.py tests/unit/test_employee_handlers.py
git commit -m "feat: inline menu to link employee services (povezi_usluge)"
```

---

### Task 8: `appointment_cancelled` događaj pri otkazivanju

**Files:**
- Modify: `src/handlers/cancel.py`
- Test: `tests/unit/test_cancel.py`

**Interfaces:**
- Consumes: `send_event_to_father` (Task 2)
- Produces: `appointment_cancelled` event (payload: appointment id, date, time) u sva tri otkazna toka

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_cancel.py` dodaj:

```python
class TestCancelEvent:
    @patch("src.handlers.cancel.send_event_to_father")
    async def test_cmd_cancel_emits_event(self, mock_event):
        from src.handlers.cancel import cmd_cancel

        apt = MagicMock()
        apt.status = "confirmed"
        apt.appointment_date = date(2026, 8, 1)
        apt.start_time = time(10, 0)
        apt.recurring_rule_id = None

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = apt
        session.__aenter__.return_value = session
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        update = MagicMock()
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.args = ["abc"]
        context.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}

        mock_event.return_value = True
        mock_event.side_effect = AsyncMock(return_value=True)

        with patch("src.handlers.cancel.load_config") as mock_load:
            cfg = MagicMock()
            cfg.bot.owner_id = 123
            cfg.bot.cancel_deadline_min = 0
            mock_load.return_value = cfg
            await cmd_cancel(update, context)

        mock_event.assert_awaited_once()
        args = mock_event.await_args[0]
        assert args[0] == "test_bot"
        assert args[1] == "appointment_cancelled"
        payload = args[2]
        assert payload["appointment_id"] == apt.id
        assert payload["date"] == "2026-08-01"
        assert payload["time"] == "10:00"
```

(Napomena: prilagodi mock postavke prema postojećim fixtures u `tests/unit/test_cancel.py` — proveri postojeće fixture i koristi iste obrasce.)

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_cancel.py::TestCancelEvent -q`
Expected: FAIL — nema `send_event_to_father` poziva u `cmd_cancel`.

- [ ] **Step 3: Implement the event emission**

U `src/handlers/cancel.py`, dodaj import:

```python
from src.services.registry_client import send_event_to_father
```

U `cmd_cancel`, posle `apt.status = "cancelled"` i `await session.commit()` (posle `async with sm() as session:` bloka), dodaj:

```python
    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "appointment_cancelled",
        {
            "appointment_id": apt.id,
            "date": apt.appointment_date.isoformat(),
            "time": apt.start_time.strftime("%H:%M"),
        },
    )
```

U `handle_my_apt_callback`, u `myapt:confirm:` grani, posle `apt.status = "cancelled"` / `await session.commit()` (linija 189-190) dodaj isti `send_event_to_father` poziv (koristi `apt` iz session-a).

U `myapt:recurring_scope:` grani: za `scope == "single"` posle commit-a dodaj isti poziv; za `scope == "all"` posle commit-a dodaj poziv sa payload-om koji sadrži i `recurring_rule_id`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_cancel.py -q`
Expected: PASS (uključujući postojeće testove)

- [ ] **Step 5: Commit**

```bash
git add src/handlers/cancel.py tests/unit/test_cancel.py
git commit -m "feat: emit appointment_cancelled event to father"
```

---

### Task 9: Finalna verifikacija

**Files:**
- Test: ceo suite

- [ ] **Step 1: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS (svih ~1200 testova, uključujući nove)

- [ ] **Step 2: Run ruff**

Run: `.venv/bin/ruff check src tests`
Expected: No errors

- [ ] **Step 3: Verify alembic head**

Run: `.venv/bin/alembic heads`
Expected: `b2c3d4e5f6a7 (head)`

- [ ] **Step 4: Commit any lint fixes if needed**

Ako je ruff prijavio bilo šta, ispravi i komituj:
```bash
git add -A
git commit -m "style: ruff fixes"
```
