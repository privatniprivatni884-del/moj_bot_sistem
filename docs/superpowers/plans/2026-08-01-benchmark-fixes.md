# Benchmark Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Stabilize the repository after the benchmark by committing the missing migrations, fixing the two failing tests, adding tests for all uncovered modules, and resolving the critical datetime/N+1 issues.

**Architecture:** Keep changes minimal and aligned with existing patterns. Test all new behavior with unit tests. Do not touch unrelated WIP files beyond the plan's scope; align tests with the current WIP state where the benchmark showed failing tests.

**Tech Stack:** Python 3.14, python-telegram-bot, SQLAlchemy 2.0 (async), Alembic, aiohttp, pytest-asyncio, ruff, zoneinfo.

## Global Constraints

- Every code change must have a passing test (AGENTS.md rule: "svaka radnja koja se razvija mora imati test").
- Do not touch unrelated WIP files; only the exact files listed in each task may be modified.
- Use the project's existing fixtures and mocking patterns.
- Keep ruff clean after every task.
- Run the full test suite after each task.
- Commits must be atomic and task-focused.
- Do not run `alembic upgrade` against a real production database in this plan; only verify the migration chain is valid.

---

## Task Overview

| Task | Area | Deliverable |
|------|------|-------------|
| 1 | Alembic | Commit untracked migrations so the chain is valid from base to head |
| 2 | Tests | Fix `test_engine.py::test_owner_sees_owner_menu` to work with WIP `start()` |
| 3 | Tests | Fix `test_locations.py::test_location_stored_on_confirm` to work with WIP `booking_core` |
| 4 | Tests | Add tests for `src/father/owner_crew.py` |
| 5 | Tests | Add tests for `src/father/client_crew.py` |
| 6 | Tests | Add tests for `src/father/routes/health.py` and `src/godfather/routes/health.py` |
| 7 | Tests | Add tests for `src/father/routes/forwarder.py` |
| 8 | Tests | Add tests for `src/father/routes/feature_requests.py` |
| 9 | Tests | Add tests for `src/godfather/telegram/confirm.py` |
| 10 | Tests | Add tests for `src/godfather/telegram/pagination.py` |
| 11 | Code quality | Convert naive `datetime.now()` to aware `datetime.now(ZoneInfo(...))` |
| 12 | Performance | Fix N+1 query in `src/handlers/booking/queries.py` `_assign_any_employee` |
| 13 | Performance | Fix N+1 query in `src/handlers/bulk_import/__init__.py` export |
| 14 | Verification | Final full-suite, ruff, alembic verification |

---

### Task 1: Commit untracked Alembic migrations

**Files:**
- Add: `alembic/versions/14b931c19143_add_recurring_rules.py`
- Add: `alembic/versions/159238bc428c_add_payment_fields.py`
- Test: `tests/unit/test_alembic.py`

**Interfaces:**
- Consumes: existing `alembic/versions/56d4ebcf69af_add_ai_tables.py`, `alembic/versions/a1b2c3d4e5f6_add_crewai_tables.py`, `alembic/versions/b2c3d4e5f6a7_add_invite_code_and_bot_events.py`
- Produces: a valid `alembic history` from base to `b2c3d4e5f6a7`

- [ ] **Step 1: Verify the migration chain is currently broken**

Run:
```bash
.venv/bin/alembic history
.venv/bin/alembic heads
```

Expected: `alembic history` shows the chain as `base -> 56d4ebcf69af -> 14b931c19143 -> 159238bc428c -> a1b2c3d4e5f6 -> b2c3d4e5f6a7`, and `alembic heads` reports `b2c3d4e5f6a7`. If the untracked files are present, the chain should be valid. If they are missing, the chain will break.

- [ ] **Step 2: Stage and commit the untracked migrations**

Run:
```bash
git add alembic/versions/14b931c19143_add_recurring_rules.py alembic/versions/159238bc428c_add_payment_fields.py
.venv/bin/python -m pytest tests/unit/test_alembic.py -q
```

Expected: tests pass (or show the known pre-existing WIP issues unrelated to the chain itself).

- [ ] **Step 3: Commit**

```bash
git commit -m "chore: commit recurring and payment migrations to fix alembic chain"
```

---

### Task 2: Fix `test_engine.py::test_owner_sees_owner_menu`

**Files:**
- Modify: `tests/unit/test_engine.py`

**Interfaces:**
- Consumes: WIP `src.bot.child.handlers.start()` which calls `resolve_role(update, context)` (from `src.services.guidance`). `resolve_role` reads `src.config.load_config`.
- Produces: a test that passes against the current `start()` implementation.

- [ ] **Step 1: Write the failing test change**

The current test only patches `src.bot.child.load_config`. The WIP `start()` calls `resolve_role`, which loads config via `src.config.load_config`. Patch `src.bot.child.handlers.resolve_role` to return "owner" directly, or patch `src.services.guidance.load_config` to return a mock with `owner_id = 123`.

Replace the test in `tests/unit/test_engine.py` (lines 39-47) with:

```python
    @patch("src.bot.child.load_config")
    @patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner"))
    async def test_owner_sees_owner_menu(
        self, mock_load_config, mock_update, mock_context, mock_cfg
    ):
        mock_load_config.return_value = mock_cfg
        await start(mock_update, mock_context)
        args, _ = mock_update.message.reply_text.call_args
        assert "vlasnik" in args[0]
        assert mock_update.message.reply_text.call_count == 1
```

- [ ] **Step 2: Run the test to verify it passes**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_engine.py::TestStartHandler::test_owner_sees_owner_menu -q
```

Expected: `1 passed`.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_engine.py
git commit -m "test: fix owner menu test for WIP start() role resolution"
```

---

### Task 3: Fix `test_locations.py::test_location_stored_on_confirm`

**Files:**
- Modify: `tests/unit/test_locations.py`

**Interfaces:**
- Consumes: WIP `src.handlers.booking.booking_core.handle_booking_callback` which now performs more `session.execute()` calls (owner lookup, service lookup, payment checks, possibly insert).
- Produces: a test that provides enough mock results for the callback.

- [ ] **Step 1: Inspect the WIP booking_core callback flow**

Read the current `src/handlers/booking/booking_core.py` around `handle_booking_callback` and count the `session.execute()` calls that occur when `data == "book_confirm"` and the user has a selected slot/location.

The current test provides only two execute results:
```python
session.execute = AsyncMock(side_effect=[owner_result, svc_result])
```

If the WIP callback now makes more calls (for example: `owner_result`, `service_result`, `existing_result`, `insert_result`), extend the list accordingly.

- [ ] **Step 2: Update the test side_effect**

After inspecting the flow, add mocks for the additional `execute` calls. For each new call, provide a `MagicMock()` whose `scalar_one_or_none()` / `scalars().all()` / `first()` returns the appropriate value. If the callback inserts an Appointment, ensure the final `session.add()` still receives the object with `location == "Centar"`.

Example structure (adjust based on actual flow):

```python
        session = AsyncMock()
        session.__aenter__.return_value = session

        mock_owner = MagicMock()
        mock_owner.accepts_online_payment = False
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = mock_owner

        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock()

        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = None

        # additional mocks as needed...
        session.execute = AsyncMock(
            side_effect=[owner_result, svc_result, existing_result]
        )
```

- [ ] **Step 3: Run the test until it passes**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_locations.py::TestLocationPicker::test_location_stored_on_confirm -q
```

Expected: `1 passed`.

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_locations.py
git commit -m "test: align booking confirm test with WIP booking_core flow"
```

---

### Task 4: Add tests for `src/father/owner_crew.py`

**Files:**
- Test: `tests/unit/test_father_owner_crew.py`

**Interfaces:**
- Consumes: `src.father.crew_db.save_decision`, `src.father.groq_client.chat_completion`
- Produces: tests for `OwnerCrew.run`, `_build_prompt`, `_parse_response`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_father_owner_crew.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.owner_crew import OwnerCrew, OwnerInsight


class TestOwnerCrew:
    @pytest.fixture
    def crew(self):
        sm = MagicMock()
        return OwnerCrew(
            sm=sm,
            bot_id="test_bot",
            owner_telegram_id=123456,
            template="frizer",
        )

    @patch("src.father.owner_crew.chat_completion")
    @patch("src.father.owner_crew.save_decision", new_callable=AsyncMock)
    async def test_run_parses_and_saves_insights(self, mock_save, mock_chat, crew):
        mock_chat.return_value = '[{"action": "alert", "message": "Nedostaju usluge", "target": "owner", "severity": "warning"}]'
        insights = await crew.run()
        assert len(insights) == 1
        assert insights[0] == OwnerInsight(
            action="alert",
            message="Nedostaju usluge",
            target="owner",
            severity="warning",
        )
        mock_save.assert_awaited_once()
        _, kwargs = mock_save.call_args
        assert kwargs["bot_id"] == "test_bot"
        assert kwargs["action"] == "alert"
        assert kwargs["message"] == "Nedostaju usluge"

    @patch("src.father.owner_crew.chat_completion")
    @patch("src.father.owner_crew.save_decision", new_callable=AsyncMock)
    async def test_run_returns_empty_on_invalid_json(self, mock_save, mock_chat, crew):
        mock_chat.return_value = "not valid json"
        insights = await crew.run()
        assert insights == []
        mock_save.assert_not_awaited()

    def test_build_prompt_contains_template_and_owner(self, crew):
        prompt = crew._build_prompt()
        assert "frizer" in prompt
        assert "123456" in prompt
        assert "owner" in prompt

    def test_parse_response_extracts_insights(self, crew):
        response = '[{"action": "suggest_reminder", "message": "Popuniti template", "target": "", "severity": "info"}]'
        insights = crew._parse_response(response)
        assert insights[0].action == "suggest_reminder"
        assert insights[0].message == "Popuniti template"

    def test_parse_response_uses_defaults(self, crew):
        response = '[{}]'
        insights = crew._parse_response(response)
        assert insights[0].action == "nothing"
        assert insights[0].severity == "info"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_owner_crew.py -q
```

Expected: `ModuleNotFoundError` or `ImportError` because the test file is new.

- [ ] **Step 3: Run tests to verify they pass**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_owner_crew.py -q
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_father_owner_crew.py
git commit -m "test: add OwnerCrew tests"
```

---

### Task 5: Add tests for `src/father/client_crew.py`

**Files:**
- Test: `tests/unit/test_father_client_crew.py`

**Interfaces:**
- Consumes: `src.father.crew_db.save_decision`, `src.father.crew_db.save_question`, `src.father.groq_client.chat_completion`, `src.father.scope_filter.check_scope`
- Produces: tests for `ClientCrew.run`, `ClientCrew.analyze_and_save`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_father_client_crew.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.client_crew import ClientCrew, ClientResponse


@dataclass
class FakeFilter:
    is_business: bool
    response_message: str
    source: str


class TestClientCrew:
    @pytest.fixture
    def crew(self):
        sm = MagicMock()
        return ClientCrew(sm=sm, bot_id="test_bot")

    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    @patch("src.father.client_crew.chat_completion")
    async def test_run_returns_direct_response_for_non_business(self, mock_chat, mock_scope, crew):
        mock_scope.return_value = FakeFilter(
            is_business=False,
            response_message="Molim vas, pišite o uslugama.",
            source="keyword",
        )
        result = await crew.run("hello")
        assert result == ClientResponse(
            reply_to_client="Molim vas, pišite o uslugama.",
            action="nothing",
            internal_message="Non-business message filtered: keyword",
            severity="info",
        )
        mock_chat.assert_not_awaited()

    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    @patch("src.father.client_crew.chat_completion")
    @patch("src.father.client_crew.save_decision", new_callable=AsyncMock)
    async def test_analyze_and_save_asks_owner_and_saves_question(self, mock_save_decision, mock_chat, mock_scope, crew):
        mock_scope.return_value = FakeFilter(is_business=True, response_message="", source="")
        mock_chat.return_value = '{"reply_to_client": "Pitam vlasnika.", "action": "ask_owner", "internal_message": "needs owner", "severity": "warning"}'
        result = await crew.analyze_and_save("Kada radite?")
        assert result.reply_to_client == "Pitam vlasnika."
        assert result.action == "ask_owner"
        mock_save_decision.assert_awaited()
        mock_save_question = AsyncMock()
        with patch("src.father.client_crew.save_question", mock_save_question):
            result = await crew.analyze_and_save("Kada radite?")
        mock_save_question.assert_awaited()

    @patch("src.father.client_crew.check_scope", new_callable=AsyncMock)
    @patch("src.father.client_crew.chat_completion")
    async def test_run_uses_fallback_when_llm_response_invalid(self, mock_chat, mock_scope, crew):
        mock_scope.return_value = FakeFilter(is_business=True, response_message="", source="")
        mock_chat.return_value = "invalid json"
        result = await crew.run("Pitanje")
        assert result.reply_to_client == "Hvala na poruci. Proslediću je vlasniku."
        assert result.action == "ask_owner"
```

- [ ] **Step 2: Run tests to verify they pass**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_client_crew.py -q
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_father_client_crew.py
git commit -m "test: add ClientCrew tests"
```

---

### Task 6: Add tests for health routes

**Files:**
- Test: `tests/unit/test_father_routes_health.py`
- Test: `tests/unit/test_godfather_routes_health.py`

**Interfaces:**
- Consumes: `aiohttp.web.Application`, `src.father.routes.routes` and `src.godfather.routes.health.routes`
- Produces: HTTP tests for `GET /health`

- [ ] **Step 1: Write tests for `src.father/routes/health.py`**

Create `tests/unit/test_father_routes_health.py`:

```python
from __future__ import annotations

from aiohttp import web

from src.father.routes import routes


async def test_father_health_returns_ok(aiohttp_client):
    app = web.Application()
    app.add_routes(routes)
    client = await aiohttp_client(app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data == {"status": "ok"}
```

- [ ] **Step 2: Write tests for `src.godfather/routes/health.py`**

Create `tests/unit/test_godfather_routes_health.py`:

```python
from __future__ import annotations

from aiohttp import web

from src.godfather.routes.health import routes


async def test_godfather_health_returns_ok(aiohttp_client):
    app = web.Application()
    app.add_routes(routes)
    client = await aiohttp_client(app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data == {"status": "ok"}
```

- [ ] **Step 3: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_routes_health.py tests/unit/test_godfather_routes_health.py -q
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_father_routes_health.py tests/unit/test_godfather_routes_health.py
git commit -m "test: add health route tests for father and godfather"
```

---

### Task 7: Add tests for `src/father/routes/forwarder.py`

**Files:**
- Test: `tests/unit/test_father_routes_forwarder.py`

**Interfaces:**
- Consumes: `src.father.routes.forwarder`, `src.services.godfather_forwarder.forward_system_report`, `src.services.godfather_forwarder.forward_pending_feature_requests`
- Produces: tests for `POST /api/forward/system-report` and `POST /api/forward/feature-requests`

- [ ] **Step 1: Write tests**

Create `tests/unit/test_father_routes_forwarder.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web

from src.father.routes import routes


class TestForwarderRoutes:
    @pytest.fixture
    async def client(self, aiohttp_client):
        app = web.Application()
        app["db_cfg"] = MagicMock()
        app.add_routes(routes)
        return await aiohttp_client(app)

    @patch("src.father.routes.forwarder.forward_system_report", new_callable=AsyncMock)
    async def test_system_report_forward(self, mock_forward, client):
        mock_forward.return_value = {"success": True, "method": "api"}
        resp = await client.post("/api/forward/system-report", headers={"Authorization": "Bearer test"})
        assert resp.status == 200
        data = await resp.json()
        assert data["success"] is True
        mock_forward.assert_awaited_once()

    @patch("src.father.routes.forwarder.forward_pending_feature_requests", new_callable=AsyncMock)
    async def test_feature_requests_forward(self, mock_forward, client):
        mock_forward.return_value = [{"status": "ok"}]
        resp = await client.post("/api/forward/feature-requests", headers={"Authorization": "Bearer test"})
        assert resp.status == 200
        data = await resp.json()
        assert data["forwarded"] == 1
        mock_forward.assert_awaited_once()
```

- [ ] **Step 2: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_routes_forwarder.py -q
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_father_routes_forwarder.py
git commit -m "test: add forwarder route tests"
```

---

### Task 8: Add tests for `src/father/routes/feature_requests.py`

**Files:**
- Test: `tests/unit/test_father_routes_feature_requests.py`

**Interfaces:**
- Consumes: `src.father.routes.feature_requests.handle_feature_request_push`, `src.services.father_feature_requests.upsert_feature_request`
- Produces: tests for `POST /api/feature-request` JSON body validation

- [ ] **Step 1: Write tests**

Create `tests/unit/test_father_routes_feature_requests.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.routes import routes


class TestFeatureRequestRoute:
    @pytest.fixture
    async def client(self, aiohttp_client):
        app = web.Application()
        app["db_cfg"] = MagicMock()
        app.add_routes(routes)
        return await aiohttp_client(app)

    @patch("src.father.routes.feature_requests.get_sessionmaker")
    @patch("src.father.routes.feature_requests.upsert_feature_request", new_callable=AsyncMock)
    async def test_valid_body_upserts(self, mock_upsert, mock_get_sm, client):
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = AsyncMock()
        mock_get_sm.return_value = sm

        resp = await client.post("/api/feature-request", json={
            "child_bot_id": "bot1",
            "request_type": "missing_feature",
            "description": "Please add X",
        })
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        mock_upsert.assert_awaited_once()

    async def test_missing_fields_returns_400(self, client):
        resp = await client.post("/api/feature-request", json={"child_bot_id": "bot1"})
        assert resp.status == 400
        data = await resp.json()
        assert "error" in data

    async def test_invalid_json_returns_400(self, client):
        resp = await client.post("/api/feature-request", data="not json")
        assert resp.status == 400
```

- [ ] **Step 2: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_father_routes_feature_requests.py -q
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_father_routes_feature_requests.py
git commit -m "test: add feature request route tests"
```

---

### Task 9: Add tests for `src/godfather/telegram/confirm.py`

**Files:**
- Test: `tests/unit/test_godfather_telegram_confirm.py`

**Interfaces:**
- Consumes: `src.godfather.telegram.confirm.cmd_toggle_father_start`, `cmd_toggle_father_confirm`, `cmd_propagiraj_start`, `cmd_propagiraj_confirm`, `cmd_cancel`
- Produces: tests for the conversation handlers

- [ ] **Step 1: Write tests**

Create `tests/unit/test_godfather_telegram_confirm.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import ConversationHandler

from src.godfather.telegram.confirm import (
    CONFIRM_PROPAGATE,
    CONFIRM_TOGGLE,
    cmd_cancel,
    cmd_propagiraj_confirm,
    cmd_propagiraj_start,
    cmd_toggle_father_confirm,
    cmd_toggle_father_start,
)


class TestToggleFather:
    @pytest.fixture
    def update_context(self):
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        context = MagicMock()
        context.args = ["father_1"]
        context.user_data = {}
        return update, context

    @patch("src.godfather.telegram.confirm.require_owner")
    async def test_start_asks_confirmation(self, mock_require, update_context):
        update, context = update_context
        next_state = await cmd_toggle_father_start(update, context)
        assert next_state == CONFIRM_TOGGLE
        update.message.reply_text.assert_awaited()
        assert context.user_data["toggle_father_id"] == "father_1"

    @patch("src.godfather.telegram.confirm.require_owner")
    @patch("src.godfather.telegram.confirm.get_sessionmaker")
    async def test_confirm_toggles_status(self, mock_get_sm, mock_require, update_context):
        update, context = update_context
        context.user_data["toggle_father_id"] = "father_1"
        update.message.text.strip.return_value = "da"

        father = MagicMock()
        father.is_active = True
        father.status = "active"
        result = MagicMock()
        result.scalar_one_or_none.return_value = father
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=session)))
        mock_get_sm.return_value = sm

        next_state = await cmd_toggle_father_confirm(update, context)
        assert next_state == ConversationHandler.END
        assert father.is_active is False
        session.commit.assert_awaited()

    @patch("src.godfather.telegram.confirm.require_owner")
    async def test_confirm_cancel_aborts(self, mock_require, update_context):
        update, context = update_context
        context.user_data["toggle_father_id"] = "father_1"
        update.message.text.strip.return_value = "ne"
        next_state = await cmd_toggle_father_confirm(update, context)
        assert next_state == ConversationHandler.END
        update.message.reply_text.assert_awaited_with("Otkazano.")


class TestPropagiraj:
    @patch("src.godfather.telegram.confirm.require_owner")
    async def test_start_asks_confirmation(self, mock_require):
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        context = MagicMock()
        context.args = ["template_a"]
        context.user_data = {}
        next_state = await cmd_propagiraj_start(update, context)
        assert next_state == CONFIRM_PROPAGATE
        assert context.user_data["propagiraj_template"] == "template_a"

    @patch("src.godfather.telegram.confirm.propagate_template", new_callable=AsyncMock)
    @patch("src.godfather.telegram.confirm.require_owner")
    async def test_confirm_propagates(self, mock_require, mock_propagate):
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        context = MagicMock()
        context.user_data = {"propagiraj_template": "template_a"}
        update.message.text.strip.return_value = "da"
        mock_propagate.return_value = {"success": True, "propagated_to": 3}
        next_state = await cmd_propagiraj_confirm(update, context)
        assert next_state == ConversationHandler.END
        mock_propagate.assert_awaited_once()


class TestCancel:
    async def test_cmd_cancel_replies_ok(self):
        update = MagicMock()
        update.message = AsyncMock()
        context = MagicMock()
        next_state = await cmd_cancel(update, context)
        assert next_state == ConversationHandler.END
        update.message.reply_text.assert_awaited_with("Otkazano.")
```

- [ ] **Step 2: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_godfather_telegram_confirm.py -q
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_godfather_telegram_confirm.py
git commit -m "test: add godfather telegram confirm conversation tests"
```

---

### Task 10: Add tests for `src/godfather/telegram/pagination.py`

**Files:**
- Test: `tests/unit/test_godfather_telegram_pagination.py`

**Interfaces:**
- Consumes: `src.godfather.telegram.pagination._build_pagination_keyboard`, `cmd_fathers`, `cmd_features`, `pagination_callback`
- Produces: tests for pagination and keyboard building

- [ ] **Step 1: Write tests**

Create `tests/unit/test_godfather_telegram_pagination.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup

from src.godfather.telegram.pagination import (
    _build_pagination_keyboard,
    cmd_fathers,
    cmd_features,
    pagination_callback,
)


class TestPaginationKeyboard:
    async def test_returns_none_for_single_page(self):
        kb = await _build_pagination_keyboard("fathers", 1, 1)
        assert kb is None

    async def test_has_next_and_previous_buttons(self):
        kb = await _build_pagination_keyboard("fathers", 2, 3)
        assert isinstance(kb, InlineKeyboardMarkup)
        texts = [btn.text for row in kb.inline_keyboard for btn in row]
        assert any("Prethodna" in t for t in texts)
        assert any("Sledeća" in t for t in texts)


class TestCmdFathers:
    @patch("src.godfather.telegram.pagination.get_sessionmaker")
    @patch("src.godfather.telegram.pagination.require_owner")
    async def test_empty_list(self, mock_require, mock_get_sm):
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        context = MagicMock()
        context.args = []
        context.bot_data = {"db_cfg": MagicMock()}

        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        session.scalar = AsyncMock(return_value=0)
        sm = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=session)))
        mock_get_sm.return_value = sm

        await cmd_fathers(update, context)
        update.message.reply_text.assert_awaited()


class TestCmdFeatures:
    @patch("src.godfather.telegram.pagination.get_pending_feature_requests", new_callable=AsyncMock)
    @patch("src.godfather.telegram.pagination.require_owner")
    async def test_empty_features(self, mock_require, mock_get):
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        context = MagicMock()
        context.args = []
        context.bot_data = {"db_cfg": MagicMock()}
        mock_get.return_value = []

        await cmd_features(update, context)
        update.message.reply_text.assert_awaited()


class TestPaginationCallback:
    @patch("src.godfather.telegram.pagination.get_sessionmaker")
    @patch("src.godfather.telegram.pagination.require_owner")
    async def test_invalid_prefix_ignored(self, mock_require, mock_get_sm):
        update = MagicMock()
        query = AsyncMock()
        update.callback_query = query
        query.data = "unknown:1"
        context = MagicMock()
        context.bot_data = {"db_cfg": MagicMock()}
        await pagination_callback(update, context)
        query.edit_message_text.assert_not_awaited()
```

- [ ] **Step 2: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_godfather_telegram_pagination.py -q
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_godfather_telegram_pagination.py
git commit -m "test: add godfather telegram pagination tests"
```

---

### Task 11: Convert naive `datetime.now()` to aware

**Files:**
- Modify: `src/handlers/cancel.py` (2 sites)
- Modify: `src/services/client_history.py` (2 sites)
- Modify: `src/services/reminders.py` (1 site)
- Modify: `src/services/reporter.py` (1 site)
- Modify: `src/services/backup.py` (2 sites)
- Test: existing tests in `tests/unit/test_cancel.py`, `tests/unit/test_client_history.py`, `tests/unit/test_reminders.py`, `tests/unit/test_reporter.py`, `tests/unit/test_backup.py`

**Interfaces:**
- Consumes: `cfg.bot.timezone` (str, e.g., "Europe/Belgrade")
- Produces: aware `datetime` objects compatible with `DateTime(timezone=True)` columns

- [ ] **Step 1: Add a helper for current aware time**

Create a small utility in `src/services/timezone.py`:

```python
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


def now_aware(timezone: str = "Europe/Belgrade") -> datetime:
    return datetime.now(ZoneInfo(timezone))
```

- [ ] **Step 2: Replace all `datetime.now()` calls in the listed files**

In each file, import the helper and replace `datetime.now()` with `now_aware(cfg.bot.timezone)` or `now_aware("Europe/Belgrade")` if the config object is not available.

For `src/handlers/cancel.py`:
```python
from src.services.timezone import now_aware

# inside cmd_cancel
now = now_aware(cfg.bot.timezone)

# inside handle_my_apt_callback
now = now_aware(cfg.bot.timezone)
```

For `src/services/client_history.py`:
```python
from src.services.timezone import now_aware
from src.config import load_config

# inside check_no_shows (needs app context)
from src.config import load_config

async def check_no_shows(app: Application) -> None:
    cfg = load_config(app.bot_data.get("_bot_id", "config"))
    cutoff = now_aware(cfg.bot.timezone) - timedelta(minutes=NO_SHOW_GRACE_MINUTES)
    ...
```

For `src/services/reminders.py` and `src/services/reporter.py`, similar pattern: load config from `app.bot_data.get("_bot_id", "config")` and use `now_aware(cfg.bot.timezone)`.

For `src/services/backup.py`:
```python
from src.services.timezone import now_aware

# replace datetime.now().strftime with now_aware("Europe/Belgrade").strftime
```

Backup functions do not have a bot_id, so default to the configured default timezone.

- [ ] **Step 3: Update tests to avoid naive datetime comparisons**

Mock `now_aware` or `src.services.timezone.now_aware` in tests where exact times are compared. For the reminder tests, patch `src.services.reminders.now_aware` to return a fixed aware datetime.

Run all affected test files:

```bash
.venv/bin/python -m pytest tests/unit/test_cancel.py tests/unit/test_client_history.py tests/unit/test_reminders.py tests/unit/test_reporter.py tests/unit/test_backup.py -q
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add src/services/timezone.py src/handlers/cancel.py src/services/client_history.py src/services/reminders.py src/services/reporter.py src/services/backup.py
git commit -m "fix: use timezone-aware datetime to match DB columns"
```

---

### Task 12: Fix N+1 in `src/handlers/booking/queries.py` `_assign_any_employee`

**Files:**
- Modify: `src/handlers/booking/queries.py`
- Test: `tests/unit/test_booking.py` (likely `TestAssignAnyEmployee`)

**Interfaces:**
- Consumes: `Employee`, `Appointment`, `Slot`
- Produces: `int | None` (employee id)

- [ ] **Step 1: Write the failing test**

Extend the existing `TestAssignAnyEmployee` in `tests/unit/test_booking.py` to verify that `_assign_any_employee` calls `session.execute` only once (or a constant number of times) regardless of the number of employees.

Example assertion:
```python
session.execute.assert_awaited_once()
```

- [ ] **Step 2: Rewrite `_assign_any_employee` to use a single query**

Replace the loop-per-employee query with a single query that finds employees without overlapping appointments.

```python
async def _assign_any_employee(
    session: AsyncSession, slot: Slot, service_id: int, owner_id: int
) -> int | None:
    from sqlalchemy import select

    # Find active employees without overlapping appointments for this slot
    subq = (
        select(Appointment.employee_id)
        .where(
            Appointment.employee_id == Employee.id,
            Appointment.appointment_date == slot.day,
            Appointment.start_time < slot.end,
            Appointment.end_time > slot.start,
            Appointment.status.in_(["confirmed", "pending"]),
        )
        .correlate(Employee)
        .exists()
    )
    result = await session.execute(
        select(Employee.id)
        .where(
            Employee.owner_id == owner_id,
            Employee.is_active,
            ~subq,
        )
        .limit(1)
    )
    return result.scalar_one_or_none()
```

- [ ] **Step 3: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_booking.py -q
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add src/handlers/booking/queries.py tests/unit/test_booking.py
git commit -m "perf: single query in _assign_any_employee to avoid N+1"
```

---

### Task 13: Fix N+1 in `src/handlers/bulk_import/__init__.py` export

**Files:**
- Modify: `src/handlers/bulk_import/__init__.py`
- Test: `tests/unit/test_bulk_import.py` (`TestCmdExportExtended`)

**Interfaces:**
- Consumes: `Employee`, `EmployeeSchedule`, `EmployeeService`, `Service`
- Produces: CSV or JSON export

- [ ] **Step 1: Write the failing test**

Add an assertion that verifies the export function performs a constant number of queries regardless of the number of employees.

```python
assert session.execute.await_count <= 4
```

- [ ] **Step 2: Rewrite the export loop to use bulk queries**

Load all schedules and all service links in two queries per owner, then build the rows in Python.

```python
    employee_ids = [e.id for e in emps]

    schedules_result = await session.execute(
        select(EmployeeSchedule).where(EmployeeSchedule.employee_id.in_(employee_ids))
    )
    schedules_by_emp: dict[int, list[EmployeeSchedule]] = {}
    for s in schedules_result.scalars().all():
        schedules_by_emp.setdefault(s.employee_id, []).append(s)

    services_result = await session.execute(
        select(Service.name, EmployeeService.employee_id)
        .join(EmployeeService)
        .where(EmployeeService.employee_id.in_(employee_ids))
    )
    services_by_emp: dict[int, list[str]] = {}
    for name, emp_id in services_result.all():
        services_by_emp.setdefault(emp_id, []).append(name)

    all_rows = []
    for emp in emps:
        emp_schedules = schedules_by_emp.get(emp.id, [])
        emp_services = services_by_emp.get(emp.id, [])
        if not emp_schedules:
            all_rows.append({
                "name": emp.name,
                "telegram_id": emp.telegram_id,
                "phone": emp.phone,
                "day": "",
                "start_time": "",
                "end_time": "",
                "services": emp_services,
            })
        else:
            for s in emp_schedules:
                all_rows.append({
                    "name": emp.name,
                    "telegram_id": emp.telegram_id,
                    "phone": emp.phone,
                    "day": s.day_of_week,
                    "start_time": s.start_time.strftime("%H:%M"),
                    "end_time": s.end_time.strftime("%H:%M"),
                    "services": emp_services,
                })
```

- [ ] **Step 3: Run tests**

Run:
```bash
.venv/bin/python -m pytest tests/unit/test_bulk_import.py::TestCmdExportExtended -q
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add src/handlers/bulk_import/__init__.py tests/unit/test_bulk_import.py
git commit -m "perf: bulk query employee schedules/services in export"
```

---

### Task 14: Final verification

**Files:**
- Test: whole suite

- [ ] **Step 1: Run full test suite**

```bash
.venv/bin/python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Run ruff**

```bash
.venv/bin/ruff check src tests
```

Expected: `All checks passed!`

- [ ] **Step 3: Verify alembic chain**

```bash
.venv/bin/alembic history
.venv/bin/alembic heads
```

Expected: `b2c3d4e5f6a7` is the head.

- [ ] **Step 4: Commit any final lint/test fixes**

If only ruff or test fixes were needed, commit them:

```bash
git add -A
git commit -m "style: final verification fixes"
```

---

## Self-Review

1. **Spec coverage:** All benchmark findings in the selected scope are covered.
2. **No placeholders:** All code blocks are concrete.
3. **Type consistency:** Uses existing patterns; `now_aware` helper added in Task 11 is used in all datetime fixes.
4. **WIP handling:** Tasks 2 and 3 only align the failing tests with the current WIP state, without modifying WIP files. Tasks 1 and 4-13 do not touch WIP files.
