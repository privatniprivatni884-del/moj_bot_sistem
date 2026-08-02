# Schema & Runtime Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix four confirmed runtime bugs: broken Postgres `search_path` per bot (shared engine pool), child bot questions using the Telegram ID instead of the DB owner id, godfather API forwarding failing with 401, and the father AI-monitor querying unqualified child-schema tables.

**Architecture:** (1) Key the engine/sessionmaker caches by URL **and** schema, and set `search_path` on every connection at connect time via a SQLAlchemy `connect` listener, so each bot's sessions always resolve its own tables. (2) In child `questions_loop`/`handle_bot_answer`, filter `BotQuestion.owner_id` by the DB owner id (`_owner_db_id`) while still using the Telegram ID for chat/user-scope checks. (3) Add `api_url`/`api_key` to `GodfatherConfig`, populated from the `BOT_MASTER_KEY` env var, so the father forwarder authenticates against the godfather. (4) Rewrite the two father AI-monitor raw-SQL helpers to iterate active child bots and schema-qualify every table reference. (5) Align the `BotRegistry.owner_telegram_id` model type with the DB's `bigint`.

**Tech Stack:** Python 3.14, SQLAlchemy 2.0.51 (asyncpg), pydantic v2, pytest (`asyncio_mode="auto"`).

## Global Constraints

- Every behavior change MUST ship with a unit test (project AGENTS.md rule).
- Tests run via `.venv/bin/python -m pytest tests/unit/<file>.py -q`; suite is `asyncio_mode="auto"` so `@pytest.mark.asyncio` is optional.
- Do NOT require a live PostgreSQL connection in any unit test. Unit tests use `MagicMock`/`AsyncMock`; the live-DB check (Task 1) is a manual verification step using `DB_PASSWORD=dev_password_123`.
- Run `ruff` before committing: `.venv/bin/ruff check src tests`.
- Follow the established style: `from __future__ import annotations`, lazy imports inside functions for optional deps, no new comments.
- The engine/sessionmaker caches are cleared by the autouse `_clear_caches` fixture in `tests/unit/test_database.py`; do not rely on cache state across tests.

---

## File Structure

| File | Responsibility | Action |
|------|----------------|--------|
| `src/database.py` | Engine/sessionmaker factory; cache keys; per-connection `search_path` | Modify |
| `tests/unit/test_database.py` | Unit tests for the above | Modify |
| `src/bot/child/startup.py` | `questions_loop`, `handle_bot_answer` owner-id filtering | Modify |
| `tests/unit/test_child.py` | Tests for the above | Modify |
| `src/crews/father/db.py` | AI-monitor raw-SQL queries against child schemas | Modify |
| `src/crews/father/monitor.py` | `ai_monitor_loop` consumer of the above | Modify |
| `tests/unit/test_crews_father_db.py`, `tests/unit/test_crews_father_monitor.py` | Tests for the above | Modify |
| `src/config.py` | `GodfatherConfig` fields + `load_config` env wiring | Modify |
| `tests/unit/test_config.py`, `tests/unit/test_godfather_forwarder.py` | Tests for the above | Modify |
| `src/models/father.py` | `BotRegistry.owner_telegram_id` type | Modify |
| `tests/unit/test_ai_db_models.py` | Model type test | Modify |

---

### Task 1: Key caches by URL+schema and set search_path per connection

`src/database.py` currently keys `_engines` and `_sessionmakers` by `cfg.url` only. Father, godfather, and child all use the identical DSN, so they share one connection pool. `init_schema()` sets `search_path` on a single connection only, so sessions checked out from other pooled connections resolve to the default schema and child queries fail with `relation "child_bot_questions" does not exist`.

**Files:**
- Modify: `src/database.py:1-28`
- Test: `tests/unit/test_database.py`

**Interfaces:**
- Consumes: `DatabaseConfig.url`, `DatabaseConfig.db_schema` (both already exist).
- Produces: `get_engine(cfg)` and `get_sessionmaker(cfg)` return distinct objects per `(url, db_schema)` pair; every connection created for a given engine has `search_path` set to that schema. New module-level helper `_set_connect_search_path(dbapi_conn, engine, schema) -> None`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_database.py`:

```python
class TestKeyingBySchema:
    def test_engines_distinct_per_schema_same_url(self):
        cfg_a = _make_cfg()
        cfg_b = _make_cfg().model_copy(update={"db_schema": "other_schema"})
        e_a = get_engine(cfg_a)
        e_b = get_engine(cfg_b)
        assert e_a is not e_b

    def test_engines_cached_same_schema(self):
        cfg = _make_cfg()
        assert get_engine(cfg) is get_engine(cfg)

    def test_sessionmakers_distinct_per_schema_same_url(self):
        cfg_a = _make_cfg()
        cfg_b = _make_cfg().model_copy(update={"db_schema": "other_schema"})
        sm_a = get_sessionmaker(cfg_a)
        sm_b = get_sessionmaker(cfg_b)
        assert sm_a is not sm_b


class TestSetConnectSearchPath:
    def test_quotes_schema_and_executes(self):
        from src.database import _set_connect_search_path

        dbapi_conn = MagicMock()
        engine = MagicMock()
        engine.dialect.identifier_preparer.quote_schema.return_value = '"frizer_e276ed25"'

        _set_connect_search_path(dbapi_conn, engine, "frizer_e276ed25")

        dbapi_conn._connection.execute.assert_called_once_with(
            'SET search_path TO "frizer_e276ed25"'
        )
        dbapi_conn.await_.assert_called_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_database.py -q`

Expected: FAIL — `TestKeyingBySchema::test_engines_distinct_per_schema_same_url` asserts `is not` but both return the cached engine for the same URL; `test_sessionmakers_distinct_per_schema_same_url` likewise. `TestSetConnectSearchPath` FAILS with `ModuleNotFoundError: No module named 'src.database._set_connect_search_path'` (function does not exist).

- [ ] **Step 3: Implement the fix in `src/database.py`**

Replace lines 1-27 (`from __future__ import annotations` through the end of `get_sessionmaker`) with:

```python
from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import DatabaseConfig

_engines: dict[str, AsyncEngine] = {}
_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def _engine_key(cfg: DatabaseConfig) -> str:
    return f"{cfg.url}|{cfg.db_schema}"


def _set_connect_search_path(dbapi_conn, engine: AsyncEngine, schema: str) -> None:
    quoted = engine.dialect.identifier_preparer.quote_schema(schema)
    dbapi_conn.await_(dbapi_conn._connection.execute(f"SET search_path TO {quoted}"))


def get_engine(cfg: DatabaseConfig) -> AsyncEngine:
    key = _engine_key(cfg)
    if key not in _engines:
        engine = create_async_engine(cfg.url, echo=False, pool_size=5, max_overflow=10)
        engine_schema = cfg.db_schema

        @event.listens_for(engine.sync_engine, "connect")
        def _apply_search_path(dbapi_conn, connection_record):
            _set_connect_search_path(dbapi_conn, engine, engine_schema)

        _engines[key] = engine
    return _engines[key]


def get_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker[AsyncSession]:
    key = _engine_key(cfg)
    if key not in _sessionmakers:
        engine = get_engine(cfg)
        _sessionmakers[key] = async_sessionmaker(engine, expire_on_commit=False)
    return _sessionmakers[key]
```

Note: the nested function name `_apply_search_path` deliberately differs from the module-level `_set_connect_search_path` so the closure is captured once per engine and does not shadow the helper.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_database.py -q`

Expected: PASS (all tests including the pre-existing `TestInitSchema`, `TestCloseAll`, `TestGetSession`, `TestGetEngine`, `TestGetSessionmaker`).

- [ ] **Step 5: Manual verification against live DB**

Run:

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && DB_PASSWORD=dev_password_123 .venv/bin/python - <<'EOF'
import asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine
from src.database import _set_connect_search_path

async def main():
    engine = create_async_engine(
        "postgresql+asyncpg://bot:dev_password_123@127.0.0.1:5432/moj_bot_sistem",
        pool_size=1, max_overflow=0,
    )
    @event.listens_for(engine.sync_engine, "connect")
    def _listener(dbapi_conn, rec):
        _set_connect_search_path(dbapi_conn, engine, "frizer_e276ed25")
    async with engine.connect() as conn:
        print("search_path:", (await conn.execute(text("SHOW search_path"))).scalar())
        print("owners:", (await conn.execute(text("SELECT count(*) FROM owners"))).scalar())
    await engine.dispose()

asyncio.run(main())
EOF
```

Expected: prints `search_path: frizer_e276ed25` and `owners: 1`.

- [ ] **Step 6: Run full suite + lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests`

Expected: PASS; ruff clean.

- [ ] **Step 7: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/database.py tests/unit/test_database.py && git commit -m "fix: key engine/sessionmaker caches by url+schema and set per-connection search_path"
```

---

### Task 2: Child questions use the DB owner id

Child `questions_loop` and `handle_bot_answer` filter `BotQuestion.owner_id == <telegram id>` (e.g. `5718409587`), but the column is an `integer` FK to `owners.id`, which stores the DB id (e.g. `1`). Result: pending questions are never delivered and answers never match, and passing a value that does not fit int32 causes an overflow once search_path is fixed.

**Files:**
- Modify: `src/bot/child/startup.py:103-118` and `:137-153`
- Test: `tests/unit/test_child.py:806-875`

**Interfaces:**
- Consumes: `app.bot_data["_owner_id"]` (Telegram id, int), `app.bot_data["_owner_db_id"]` (owners.id, int), `app.bot_data["_sessionmaker"]` — all set in `_on_startup` (`startup.py:36-39`).
- Produces: `questions_loop` sends to `chat_id=_owner_id` but queries with `owner_id == _owner_db_id`; `handle_bot_answer` scope-checks `update.effective_user.id != _owner_id` and queries with `owner_id == _owner_db_id`.

- [ ] **Step 1: Write the failing tests**

Update the two existing tests in `tests/unit/test_child.py`:

Replace `app.bot_data = {"_sessionmaker": sm, "_owner_id": 12345}` (line 825) with:

```python
    app.bot_data = {"_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
```

and add, after `app.bot.send_message.assert_awaited_once()` (line 844):

```python
    stmt = mock_session.execute.call_args[0][0]
    params = stmt.compile().params
    assert params.get("owner_id_1") == 1
    assert params.get("status_1") == "pending"
```

Replace `context.bot_data = {"_sessionmaker": sm, "_owner_id": 12345}` (line 870) with:

```python
    context.bot_data = {"_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
```

and add, after `session.commit.assert_awaited_once()` (line 875):

```python
    stmt = session.execute.call_args[0][0]
    assert stmt.compile().params.get("owner_id_1") == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_child.py -q`

Expected: FAIL — the code still filters by the Telegram id, so `owner_id_1` binds to `12345` (or the whole assertions raise because the loop skips: `app.bot_data` has no `_owner_db_id`, so `questions_loop` `continue`s and `send_message` is never awaited).

- [ ] **Step 3: Implement the fix in `src/bot/child/startup.py`**

In `questions_loop`, replace lines 102-118:

```python
            sm = app.bot_data.get("_sessionmaker")
            owner_id = app.bot_data.get("_owner_id")
            bot = app.bot
            if not sm or not owner_id or not bot:
                continue

            async with sm() as session:
                result = await session.execute(
                    select(BotQuestion).where(
                        BotQuestion.owner_id == owner_id,
                        BotQuestion.status == "pending",
                    )
                )
                pending = result.scalars().all()
                for q in pending:
                    await bot.send_message(
                        chat_id=owner_id,
                        text=f"🤖 *Pitanje:*\n{q.question}",
                    )
```

with:

```python
            sm = app.bot_data.get("_sessionmaker")
            owner_id = app.bot_data.get("_owner_id")
            owner_db_id = app.bot_data.get("_owner_db_id")
            bot = app.bot
            if not sm or not owner_id or not owner_db_id or not bot:
                continue

            async with sm() as session:
                result = await session.execute(
                    select(BotQuestion).where(
                        BotQuestion.owner_id == owner_db_id,
                        BotQuestion.status == "pending",
                    )
                )
                pending = result.scalars().all()
                for q in pending:
                    await bot.send_message(
                        chat_id=owner_id,
                        text=f"🤖 *Pitanje:*\n{q.question}",
                    )
```

In `handle_bot_answer`, replace lines 137-148:

```python
    owner_id = context.bot_data.get("_owner_id")
    sm = context.bot_data.get("_sessionmaker")
    if not owner_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    async with sm() as session:
        result = await session.execute(
            select(BotQuestion)
            .where(
                BotQuestion.owner_id == owner_id,
                BotQuestion.status == "asked",
            )
```

with:

```python
    owner_id = context.bot_data.get("_owner_id")
    owner_db_id = context.bot_data.get("_owner_db_id")
    sm = context.bot_data.get("_sessionmaker")
    if not owner_id or not owner_db_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    async with sm() as session:
        result = await session.execute(
            select(BotQuestion)
            .where(
                BotQuestion.owner_id == owner_db_id,
                BotQuestion.status == "asked",
            )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_child.py -q`

Expected: PASS.

- [ ] **Step 5: Run full suite + lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests`

Expected: PASS; ruff clean.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/bot/child/startup.py tests/unit/test_child.py && git commit -m "fix: filter child bot questions by db owner id not telegram id"
```

---

### Task 3: Father AI-monitor queries iterate active child bots

`src/crews/father/db.py:get_owners_with_changes` and `get_clients_with_changes` run unqualified raw SQL against child-schema tables (`owners`, `services`, `employees`, `appointments`). The father's sessions resolve to the `father` schema, so these fail ~187×/hr with `relation "owners" does not exist` / `relation "appointments" does not exist`.

**Files:**
- Modify: `src/crews/father/db.py:1-11` and `:88-142`
- Modify: `src/crews/father/monitor.py:40-52`
- Test: `tests/unit/test_crews_father_db.py:53-143`, `tests/unit/test_crews_father_monitor.py`

**Interfaces:**
- Consumes: `DatabaseConfig`; `BotRegistry` (father schema) for active bot ids.
- Produces: new async helper `_active_child_bots(db_cfg: DatabaseConfig) -> list[tuple[str, str]]` returning `(bot_id, schema)` pairs; `get_owners_with_changes(db_cfg)` returns dicts with keys `bot_id, id, telegram_id, business_name, timezone, service_count, employee_count`; `get_clients_with_changes(db_cfg)` returns dicts with keys `bot_id, client_name, cancellations, no_shows`. Consumers: `ai_monitor_loop` in `monitor.py` and `test_crews_father_monitor.py`.

- [ ] **Step 1: Write the failing tests**

Update `tests/unit/test_crews_father_db.py`. Replace the bodies of `test_get_owners_with_changes_returns_list` and `test_get_clients_with_changes_returns_list_of_dicts`:

```python
@pytest.mark.asyncio
async def test_get_owners_with_changes_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [
        (1, 12345, "Salon", "Europe/Belgrade", 3, 2)
    ]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[("frizer-e276ed25", "frizer_e276ed25")],
        ),
    ):
        results = await get_owners_with_changes(db_cfg)

    assert isinstance(results, list)
    assert len(results) == 1
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert results[0]["business_name"] == "Salon"
    assert "frizer_e276ed25.owners" in str(session.execute.call_args[0][0])
```

```python
@pytest.mark.asyncio
async def test_get_clients_with_changes_returns_list_of_dicts():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [
        ("John", 3, 1),
        ("Jane", 0, 2),
    ]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[("frizer-e276ed25", "frizer_e276ed25")],
        ),
    ):
        results = await get_clients_with_changes(db_cfg)

    assert isinstance(results, list)
    assert len(results) == 2
    assert results[0]["client_name"] == "John"
    assert results[0]["cancellations"] == 3
    assert results[0]["no_shows"] == 1
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert "frizer_e276ed25.appointments" in str(session.execute.call_args[0][0])
```

Add a new test:

```python
@pytest.mark.asyncio
async def test_get_owners_with_changes_merges_multiple_bots():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [(1, 12345, "Salon", "Europe/Belgrade", 3, 2)]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[
                ("frizer-e276ed25", "frizer_e276ed25"),
                ("salon-b2", "salon_b2"),
            ],
        ),
    ):
        results = await get_owners_with_changes(db_cfg)

    assert len(results) == 2
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert results[1]["bot_id"] == "salon-b2"
    assert session.execute.await_count == 2
```

Add a test for the helper:

```python
@pytest.mark.asyncio
async def test_active_child_bots_maps_bot_id_to_schema():
    from src.crews.father.db import _active_child_bots

    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    bot_result = MagicMock()
    bot_result.all.return_value = [("frizer-e276ed25",), ("salon-b2",)]
    session.execute = AsyncMock(return_value=bot_result)
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        result = await _active_child_bots(db_cfg)

    assert result == [("frizer-e276ed25", "frizer_e276ed25"), ("salon-b2", "salon_b2")]
```

In `tests/unit/test_crews_father_monitor.py`, add `"bot_id": "frizer-e276ed25"` to the mocked owner dicts at lines 60 and 94, and `"bot_id": "frizer-e276ed25"` to the mocked client dict at line 131, so the loop exercises the new `bot_id` lookups.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_crews_father_db.py tests/unit/test_crews_father_monitor.py -q`

Expected: FAIL — `_active_child_bots` does not exist; the new dict keys `bot_id` are absent; the SQL string contains the unqualified `FROM owners` (no schema).

- [ ] **Step 3: Implement the fix**

In `src/crews/father/db.py`, change the import on line 10 to include `get_engine`:

```python
from src.database import get_engine, get_sessionmaker
```

and add `BotRegistry` to the import on line 11:

```python
from src.models.father import AiDecision, AiDecisionLog, AiInsight, BotRegistry
```

Add the helper and replace the two functions (lines 88-142) with:

```python
async def _active_child_bots(db_cfg: DatabaseConfig) -> list[tuple[str, str]]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.bot_id).where(BotRegistry.is_active.is_(True))
        )
        return [(bot_id, bot_id.replace("-", "_")) for (bot_id,) in result.all()]


async def get_owners_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    results: list[dict] = []
    for bot_id, schema in await _active_child_bots(db_cfg):
        q = preparer.quote_schema(schema)
        async with sm() as session:
            result = await session.execute(
                sa_text(f"""
                    SELECT o.id, o.telegram_id, o.business_name, o.timezone,
                           COUNT(s.id) as service_count,
                           COUNT(e.id) as employee_count
                    FROM {q}.owners o
                    LEFT JOIN {q}.services s ON s.owner_id = o.id
                    LEFT JOIN {q}.employees e ON e.owner_id = o.id
                    WHERE o.is_active = TRUE
                    GROUP BY o.id
                    ORDER BY o.id
                """)
            )
            rows = result.all()
        results.extend(
            {
                "bot_id": bot_id,
                "id": r[0],
                "telegram_id": r[1],
                "business_name": r[2],
                "timezone": r[3],
                "service_count": r[4],
                "employee_count": r[5],
            }
            for r in rows
        )
    return results


async def get_clients_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    results: list[dict] = []
    for bot_id, schema in await _active_child_bots(db_cfg):
        q = preparer.quote_schema(schema)
        async with sm() as session:
            result = await session.execute(
                sa_text(f"""
                    SELECT
                        a.client_name,
                        COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
                        COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows
                    FROM {q}.appointments a
                    WHERE a.created_at > NOW() - INTERVAL '7 days'
                    GROUP BY a.client_name
                    ORDER BY cancellations DESC
                    LIMIT 20
                """)
            )
            rows = result.all()
        results.extend(
            {
                "bot_id": bot_id,
                "client_name": r[0],
                "cancellations": r[1],
                "no_shows": r[2],
            }
            for r in rows
        )
    return results
```

In `src/crews/father/monitor.py`, update the consumers to use the new `bot_id` key:

Replace line 40 `source_bot_id=str(owner.get("id", "")),` with:

```python
                        source_bot_id=str(owner.get("bot_id", "")),
```

Replace line 46 `await save_insight(db_cfg, owner.get("business_name", "unknown"), insight)` with:

```python
                    await save_insight(db_cfg, owner.get("bot_id", "unknown"), insight)
```

Replace line 52 `await save_insight(db_cfg, client.get("client_name", "unknown"), insight)` with:

```python
                    await save_insight(db_cfg, client.get("bot_id", "unknown"), insight)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_crews_father_db.py tests/unit/test_crews_father_monitor.py -q`

Expected: PASS.

- [ ] **Step 5: Run full suite + lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests`

Expected: PASS; ruff clean.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/crews/father/db.py src/crews/father/monitor.py tests/unit/test_crews_father_db.py tests/unit/test_crews_father_monitor.py && git commit -m "fix: schema-qualify father AI-monitor queries per active child bot"
```

---

### Task 4: Godfather API auth (401)

The father forwarder posts to the godfather with an empty API key (`_godfather_api_key = ""`), so `POST /api/system-report` returns 401. `GodfatherConfig` has no `api_url`/`api_key` fields, so `_load_config` in the forwarder always falls back to its module defaults.

**Files:**
- Modify: `src/config.py:63-65` and `:94-98`
- Test: `tests/unit/test_config.py`, `tests/unit/test_godfather_forwarder.py`

**Interfaces:**
- Consumes: env var `BOT_MASTER_KEY` (same value the godfather validates against in `src/godfather/auth.py:_get_master_key`).
- Produces: `GodfatherConfig.api_url: str = "http://127.0.0.1:8002"`, `GodfatherConfig.api_key: str = ""`; `load_config` injects `BOT_MASTER_KEY` into `godfather.api_key` when set. `src/services/godfather_forwarder.py:_load_config` (unchanged) then reads both fields via `getattr`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_config.py`:

```python
class TestGodfatherConfig:
    def test_godfather_api_key_from_env(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "tok", "owner_id": 1},
            "godfather": {"api_url": "http://127.0.0.1:9000"},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.setenv("BOT_MASTER_KEY", "secret-key")
        result = load_config("x")

        assert result.godfather.api_url == "http://127.0.0.1:9000"
        assert result.godfather.api_key == "secret-key"

    def test_godfather_api_key_defaults_from_config(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "tok", "owner_id": 1},
            "godfather": {"api_key": "file-key"},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.delenv("BOT_MASTER_KEY", raising=False)
        result = load_config("x")

        assert result.godfather.api_key == "file-key"
        assert result.godfather.api_url == "http://127.0.0.1:8002"
```

Append to `tests/unit/test_godfather_forwarder.py`:

```python
class TestLoadConfig:
    @pytest.mark.unit
    def test_load_config_reads_godfather_settings(self):
        import src.services.godfather_forwarder as fwd

        app = MagicMock()
        app.get.return_value = "config"
        fake_cfg = MagicMock()
        fake_cfg.godfather.api_url = "http://10.0.0.5:8002"
        fake_cfg.godfather.api_key = "abc123"

        with patch("src.services.godfather_forwarder.load_config", return_value=fake_cfg):
            fwd._load_config(app)

        assert fwd._godfather_api_url == "http://10.0.0.5:8002"
        assert fwd._godfather_api_key == "abc123"

        fwd._godfather_api_url = "http://127.0.0.1:8002"
        fwd._godfather_api_key = ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_godfather_forwarder.py -q`

Expected: FAIL — `AttributeError: 'GodfatherConfig' object has no attribute 'api_url'` (no such field), and `test_load_config_reads_godfather_settings` fails because `load_config` never sets `api_key` from the env.

- [ ] **Step 3: Implement the fix in `src/config.py`**

Replace lines 63-65:

```python
class GodfatherConfig(BaseModel):
    token_encrypted: str = ""
    owner_telegram_id: int = 0
    api_url: str = "http://127.0.0.1:8002"
    api_key: str = ""
```

Replace the `return Config(...)` block (lines 94-98):

```python
    godfather_raw = dict(raw.get("godfather", {}))
    godfather_raw["api_key"] = os.environ.get(
        "BOT_MASTER_KEY", godfather_raw.get("api_key", "")
    )

    return Config(
        bot=BotConfig(**bot_data),
        database=DatabaseConfig(**db_raw),
        log_level=raw.get("log_level", "INFO"),
        godfather=GodfatherConfig(**godfather_raw),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_godfather_forwarder.py -q`

Expected: PASS.

- [ ] **Step 5: Run full suite + lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests`

Expected: PASS; ruff clean.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/config.py tests/unit/test_config.py tests/unit/test_godfather_forwarder.py && git commit -m "fix: wire godfather api key from BOT_MASTER_KEY env"
```

---

### Task 5: Align BotRegistry.owner_telegram_id with bigint

The DB column `father.bot_registry.owner_telegram_id` is `bigint` and holds `5718409587` (does not fit int32), but the model declares `Integer`. Aligning the type prevents int32 overflow on writes.

**Files:**
- Modify: `src/models/father.py:2` and `:60`
- Test: `tests/unit/test_ai_db_models.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `BotRegistry.owner_telegram_id` typed `BigInteger`.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/test_ai_db_models.py`:

```python
from sqlalchemy import BigInteger

from src.models.father import BotRegistry


def test_bot_registry_owner_telegram_id_is_bigint():
    col = inspect(BotRegistry).columns["owner_telegram_id"]
    assert isinstance(col.type, BigInteger)
```

(Add the `from sqlalchemy import BigInteger` import alongside the existing `from sqlalchemy import inspect`, and the `BotRegistry` import to the existing `src.models.father` import on line 6.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_ai_db_models.py -q`

Expected: FAIL — `assert isinstance(<Integer>, BigInteger)` fails.

- [ ] **Step 3: Implement the fix**

In `src/models/father.py`, change line 2 from:

```python
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func
```

to:

```python
from sqlalchemy import BigInteger, Boolean, DateTime, Float, Integer, String, Text, func
```

Change line 60:

```python
    owner_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_ai_db_models.py -q`

Expected: PASS.

- [ ] **Step 5: Run full suite + lint**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests`

Expected: PASS; ruff clean.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/models/father.py tests/unit/test_ai_db_models.py && git commit -m "fix: align BotRegistry.owner_telegram_id model type with bigint column"
```

---

## Post-Plan Verification

After all five tasks are merged, run the complete suite and confirm zero failures:

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q && .venv/bin/ruff check src tests
```

Expected: PASS; ruff clean; `git log --oneline -6` shows the five new commits.

Restart the bots in order (father → godfather → child) with the `DB_PASSWORD`/`BOT_MASTER_KEY` environment exported, then confirm in the logs that:
- Child log no longer shows `relation "child_bot_questions" does not exist`.
- Father log no longer shows `relation "owners" does not exist` / `relation "appointments" does not exist`.
- Godfather access log no longer shows `POST /api/system-report ... 401`.
