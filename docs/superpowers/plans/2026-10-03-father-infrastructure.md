# Father Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Father Infrastructure fixes (DGR-44, 45, 48, 51) plus 8 additional robustness improvements for production-ready Father service.

**Architecture:** Father service is the central coordinator that manages child bot lifecycle. It handles spawning, registry, health checks, and graceful shutdown. The fixes address startup ordering, self-registration, graceful shutdown, and test infrastructure.

**Tech Stack:** Python 3.11+, aiohttp 3.9+, asyncpg, SQLAlchemy 2.0, asyncio, pytest, aiohttp test client

## Global Constraints

- Python 3.11+ with type hints mandatory
- async/await everywhere, no blocking calls
- Ruff formatting (line length 120), mypy strict
- pytest-asyncio for async tests, aiohttp test client
- No breaking changes to public API without version bump
- TDD: test first, implementation second, commit per task
- BOT_MASTER_KEY must be loaded from .env at process start

---

## File Structure Map

```
src/
├── bot/
│   ├── father.py                 # Main Father service (DGR-45, 48, 51)
│   └── child/main.py             # Child build_app (DGR-48 already fixed)
├── godfather/
│   ├── orchestrator/
│   │   ├── spawn.py              # DGR-44: spawn_father signature
│   │   ├── lifecycle.py          # DGR-44 call sites
│   │   └── selection.py          # pick_father + FOR UPDATE SKIP LOCKED
│   └── routes/
│       ├── web_ui.py             # DGR-44 call sites
│       └── web_ui.py             # Health endpoint DB check
├── database.py                   # init_schema, _set_connect_search_path
├── models/
│   ├── father/
│   │   ├── experiment_models.py  # f_experiments schema fix (DGR-51)
│   │   ├── cohort_models.py      # f_cohort_assignment_ttl FK fix
│   │   ├── reporting_models.py   # SupervisorReport schema fix
│   │   └── bot_models.py         # BotRegistry
│   └── child.py                  # Child models
└── tests/
    ├── postgres/conftest.py      # Postgres fixture (DGR-46/50)
    ├── integration/conftest.py   # No SQLite autouse
    ├── unit/
    │   ├── test_bot_cloner_routes.py
    │   ├── test_clone_plan.py
    │   └── test_data_clone.py
    └── postgres/
        └── test_create_bot_postgres.py
```

---

## Task Breakdown

---

### Task 1: DGR-44 - Fix spawn_father signature & call sites

**Files:**
- Modify: `src/godfather/orchestrator/spawn.py:30-95`
- Modify: `src/services/bot_publisher.py:106`
- Modify: `src/godfather/orchestrator/lifecycle.py:71,130`

**Interfaces:**
- `spawn_father(db_cfg, father_id=None, schema_name=None, port=None, procs=None) -> tuple[str, int]`
- Call sites: `spawn_father(db_cfg)`, `spawn_father_func(db_cfg, procs=procs)`, `spawn_father_func(db_cfg)`

- [ ] **Step 1: Write failing test for spawn_father signature**

```python
# tests/unit/test_spawn_father.py
async def test_spawn_father_signature_accepts_optional_args():
    from src.godfather.orchestrator.spawn import spawn_father
    import inspect
    sig = inspect.signature(spawn_father)
    params = list(sig.parameters.keys())
    assert params == ['db_cfg', 'father_id', 'schema_name', 'port', 'procs']
    assert sig.parameters['father_id'].default is None
    assert sig.parameters['schema_name'].default is None
    assert sig.parameters['port'].default is None
    assert sig.parameters['procs'].default is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_spawn_father.py::test_spawn_father_signature -v`
Expected: FAIL (procs parameter missing)

- [ ] **Step 3: Update spawn_father signature**

```python
# src/godfather/orchestrator/spawn.py
async def spawn_father(
    db_cfg: DatabaseConfig,
    father_id: str | None = None,
    schema_name: str | None = None,
    port: int | None = None,
    procs: dict | None = None,  # Accept but ignore - for backward compat
) -> tuple[str, int]:
```

- [ ] **Step 4: Update call sites to use keyword args**

```python
# src/services/bot_publisher.py:106
await spawn_father(db_cfg)  # OK - uses defaults

# src/godfather/orchestrator/lifecycle.py:71
await spawn_father_func(db_cfg, procs=procs)  # procs accepted but ignored

# src/godfather/orchestrator/lifecycle.py:130
spawned = await spawn_father_func(db_cfg)  # OK
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_spawn_father.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/orchestrator/spawn.py src/services/bot_publisher.py src/godfather/orchestrator/lifecycle.py
git commit -m "fix(dgr-44): spawn_father signature with optional procs param"
```

---

### Task 2: DGR-45 - Father self-registration at startup

**Files:**
- Modify: `src/bot/father.py:105-135`

**Interfaces:**
- `_register_father_self(app: web.Application) -> None`
- Called from `_on_startup` after `init_schema`

- [ ] **Step 1: Write failing test for self-registration**

```python
# tests/unit/test_father_registration.py
async def test_father_self_registration():
    from src.bot.father import _register_father_self, create_app
    from unittest.mock import AsyncMock, MagicMock
    
    app = MagicMock()
    app.get.side_effect = lambda k: {
        "father_id": "father1",
        "port": 8001,
        "schema": "father",
        "db_cfg": MagicMock()
    }.get(k)
    
    mock_sm = AsyncMock()
    mock_session = AsyncMock()
    mock_sm.return_value.__aenter__.return_value = mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = mock_result
    
    with patch('src.bot.father.get_sessionmaker', return_value=mock_sm):
        await _register_father_self(app)
    
    # Verify INSERT executed
    mock_session.add.assert_called_once()
    mock_session.commit.assert_awaited_once()
    args = mock_session.add.call_args[0][0]
    assert args.father_id == "father1"
    assert args.is_active is True
    assert args.status == "active"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_father_registration.py -v`
Expected: FAIL (function not implemented or missing)

- [ ] **Step 3: Implement `_register_father_self` in `src/bot/father.py`**

```python
async def _register_father_self(app: web.Application) -> None:
    """Register this father instance in the father_registry."""
    father_id = app.get("father_id")
    port = app.get("port")
    schema = app.get("schema", FATHER_SCHEMA)
    db_cfg = app.get("db_cfg")

    if not all([father_id, port, db_cfg]):
        logger.warning("Cannot register father: missing father_id, port, or db_cfg")
        return

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        row = result.scalar_one_or_none()
        if row:
            # Update existing
            row.schema_name = schema
            row.port = port
            row.is_active = True
            row.status = "active"
            logger.info("Updated father_registry: %s (schema=%s, port=%s)", father_id, schema, port)
        else:
            row = FatherRegistry(
                father_id=father_id,
                schema_name=schema,
                port=port,
                is_active=True,
                status="active",
            )
            session.add(row)
            logger.info("Registered father in registry: %s (schema=%s, port=%s)", father_id, schema, port)
        await session.commit()
```

- [ ] **Step 4: Ensure it's called in `_on_startup` AFTER `init_schema`**

```python
# In _on_startup, after init_schema:
await _register_father_self(app)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/unit/test_father_registration.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/bot/father.py
git commit -m "feat(dgr-45): father self-registration at startup"
```

---

### Task 3: DGR-48 (Father) - init_schema BEFORE .persistence()

**Files:**
- Modify: `src/bot/father.py: build_app()` and `_init_db()`

**Interfaces:**
- `build_app(father_id, port, schema) -> web.Application`
- `init_schema(engine, schema)` called BEFORE `.persistence()`

- [ ] **Step 1: Write failing test for build_app order**

```python
# tests/unit/test_father_build_app.py
async def test_build_app_init_schema_before_persistence():
    from src.bot.father import build_app
    from unittest.mock import patch, AsyncMock, MagicMock
    
    with patch('src.bot.father.get_engine') as mock_get_engine, \
         patch('src.bot.father.init_schema', new_callable=AsyncMock) as mock_init_schema, \
         patch('src.bot.father.DBPersistence') as mock_persistence:
        
        mock_engine = MagicMock()
        mock_get_engine.return_value = mock_engine
        
        app = build_app(father_id="test", port=8001, schema="father_test")
        
        # Verify init_schema called BEFORE DBPersistence
        mock_init_schema.assert_awaited_once()
        mock_persistence.assert_called_once()
        # Check call order
        init_call_order = mock_init_schema.call_args_list
        persist_call_order = mock_persistence.call_args_list
        assert init_call_order[0] < persist_call_order[0]  # init_schema before persistence
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_father_build_app.py -v`
Expected: FAIL (init_schema called after persistence)

- [ ] **Step 3: Fix `build_app` in `src/bot/father.py`**

```python
def build_app(father_id: str, port: int, schema: str = FATHER_SCHEMA) -> web.Application:
    from src.database import init_schema, get_engine
    
    cfg = _load_father_config(father_id)
    # ... existing config loading ...
    
    # DGR-48: Create schema BEFORE building Application with persistence
    db_cfg = cfg.database
    engine = get_engine(db_cfg)
    import asyncio
    asyncio.run(init_schema(engine, schema))  # DGR-48: schema FIRST
    
    app = (
        Application.builder()
        .token(cfg.bot.token)
        # ... other settings ...
        .persistence(DBPersistence(db_cfg=cfg.database))
        .build()
    )
    return app
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_father_build_app.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/bot/father.py
git commit -m "fix(dgr-48-father): init_schema before persistence in build_app"
```

---

### Task 4: DGR-51b - Father create_all with Alembic (or keep create_all with checkfirst)

**Files:**
- Modify: `src/bot/father.py:71-72`

**Decision:** Keep `create_all(checkfirst=True)` per design decision. Add comment explaining why not Alembic.

- [ ] **Step 1: Add comment explaining decision**

```python
# src/bot/father.py
async def _init_db(app: web.Application) -> None:
    engine = app["db_engine"]
    schema = app.get("schema", FATHER_SCHEMA)
    
    await init_schema(engine, schema)
    
    father_tables = [t for t in Base.metadata.sorted_tables if t.schema == schema]
    if not father_tables:
        raise RuntimeError("No father schema tables registered in metadata")

    # DGR-51b: Use create_all with checkfirst=True for bootstrap
    # NOT Alembic: this is schema bootstrap, not migration.
    # Alembic is for schema EVOLUTION (v1->v2 with rollback).
    # Here we just need tables to exist. checkfirst=True is idempotent.
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=father_tables,
            checkfirst=True
        )
```

- [ ] **Step 2: Commit**

```bash
git add src/bot/father.py
git commit -m "docs(dgr-51b): keep create_all with checkfirst for bootstrap"
```

---

### Task 5: DGR-44 - Fix spawn_father signature & call sites

**Files:**
- Modify: `src/godfather/orchestrator/spawn.py:30-95`
- Modify: `src/services/bot_publisher.py:106`
- Modify: `src/godfather/orchestrator/lifecycle.py:71,130`

- [ ] **Step 1: Update spawn_father signature (already done in DGR-44 commit)**
- [ ] **Step 2: Update call sites to use keyword args**

```python
# src/services/bot_publisher.py:106
await spawn_father(db_cfg)  # OK - uses defaults

# src/godfather/orchestrator/lifecycle.py:71
await spawn_father_func(db_cfg, procs=procs)  # procs accepted but ignored

# src/godfather/orchestrator/lifecycle.py:130
spawned = await spawn_father_func(db_cfg)  # OK
```

- [ ] **Step 2: Verify signature accepts procs kwarg**

```python
# tests/unit/test_spawn_father.py
async def test_spawn_father_accepts_procs_kwarg():
    from src.godfather.orchestrator.spawn import spawn_father
    import inspect
    sig = inspect.signature(spawn_father)
    assert 'procs' in sig.parameters
    assert sig.parameters['procs'].default is None
```

- [ ] **Step 2: Commit**

```bash
git add src/godfather/orchestrator/spawn.py
git commit -m "fix(dgr-44): spawn_father signature with optional procs param"
```

---

### Task 6: DGR-45 - Father self-registration (already implemented)

**Verify:** Already implemented in `src/bot/father.py:_register_father_self` and called in `_on_startup` after `init_schema`.

- [ ] **Step 1: Add test for self-registration**

```python
# tests/unit/test_father_registration.py (from Task 2)
```

- [ ] **Step 2: Run tests**

```bash
pytest tests/unit/test_father_registration.py -v
```

---

### Task 6: DGR-48 (Father) - init_schema BEFORE .persistence() (Task 3)

Already covered in Task 3.

---

### Task 7: DGR-51b - Father create_all with checkfirst (Task 4)

Already covered in Task 4.

---

### Task 7: Health endpoint with real DB check (Robustness #2)

**Files:**
- Modify: `src/godfather/routes/web_ui.py`

- [ ] **Step 1: Update health endpoint**

```python
# src/godfather/routes/web_ui.py
@require_web_session
async def health_check(request: web.Request) -> web.Response:
    db_cfg = request.app["db_cfg"]
    try:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            await session.execute(text("SELECT 1"))
        return web.json_response({"status": "ok", "db": True})
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return web.json_response({"status": "degraded", "db": False}, status=503)
```

- [ ] **Step 2: Add test**

```python
# tests/unit/test_health_endpoint.py
async def test_health_check_db_failure():
    from src.godfather.routes.web_ui import health_check
    from unittest.mock import AsyncMock, MagicMock, patch
    
    request = MagicMock()
    request.app = {"db_cfg": MagicMock()}
    
    with patch("src.godfather.routes.web_ui.get_sessionmaker") as mock_sm:
        mock_sm.return_value.__aenter__.return_value.execute.side_effect = Exception("DB down")
        
        resp = await health_check(MagicMock(app={"db_cfg": MagicMock()}))
        assert resp.status == 503
        data = json.loads(resp.body)
        assert data["db"] is False
```

---

### Task 8: Graceful Shutdown Father (Robustness #1 + #4)

**Files:**
- Modify: `src/bot/father.py`

**Interfaces:**
- `_on_shutdown(app: web.Application) -> None`
- `_deregister_father_self(app: web.Application) -> None`

- [ ] **Step 1: Write test**

```python
# tests/unit/test_father_shutdown.py
async def test_father_shutdown_deregisters():
    from src.bot.father import _deregister_father_self
    from unittest.mock import AsyncMock, MagicMock, patch
    
    app = MagicMock()
    app.get.side_effect = lambda k: {
        "father_id": "father1",
        "port": 8001,
        "db_cfg": MagicMock()
    }.get(k)
    
    mock_sm = AsyncMock()
    mock_session = AsyncMock()
    mock_sm.return_value.__aenter__.return_value = mock_session
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = MagicMock(father_id="father1")
    mock_session.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=MagicMock()))
    
    with patch('src.bot.father.get_sessionmaker', return_value=mock_sm):
        await _deregister_father_self(app)
    
    # Verify UPDATE executed
    mock_session.execute.assert_awaited_once()
    mock_session.commit.assert_awaited()
```

- [ ] **Step 2: Implement `_deregister_father_self` and `_on_shutdown`**

```python
# src/bot/father.py
async def _deregister_father_self(app: web.Application) -> None:
    father_id = app.get("father_id")
    port = app.get("port")
    db_cfg = app.get("db_cfg")
    if not all([father_id, port, db_cfg]):
        return
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(FatherRegistry)
            .where(FatherRegistry.father_id == father_id)
            .values(is_active=False, status="stopped")
        )
        await session.commit()

async def _on_shutdown(app: web.Application) -> None:
    await _deregister_father_self(app)
    for t in app.get("_bg_tasks", []):
        t.cancel()
    await close_all()

# In create_app():
app.on_shutdown.append(_on_shutdown)
```

---

### Task 10: DGR-49 - Runbook & systemd unit

**Files:**
- `docs/ops/runbook.md`
- `scripts/systemd/child-bot@.service`

- [ ] Update runbook: `python -m src.bot.child.main <bot_id>`
- [ ] Update systemd unit: `ExecStart=/opt/moj_bot_sistem/.venv/bin/python -m src.bot.child.main %i`
- [ ] Fix `src/bot/child/main.py:150` default `bot_id="config"` → raise error if not provided

---

### Task 11: DGR-44/45/48/51 - Remaining Father infra (Tasks 1-5 above)

Covered in Tasks 1-5 above.

---

### Task 12: DGR-49 (Runbook & systemd)

Covered in Task 9 above.

---

### Task 12: Remaining Robustness Items (Optional - Phase 2)

| Item | Priority | Effort |
|------|----------|--------|
| Graceful shutdown Father (_on_shutdown) | 🔴 Critical | High |
| Health endpoint DB check | 🔴 Critical | Low |
| pick_father FOR UPDATE SKIP LOCKED | High | Medium |
| Graceful shutdown + deregister | High | Medium |
| Child graceful degradation | Medium | Medium |
| f_experiments PK index | Low | Low |
| Exponential backoff in _attempt_restart | Low | Low |

---

## Test Strategy

| Layer | Command | Expected |
|------|---------|----------|
| Unit | `pytest tests/unit/test_father_registration.py tests/unit/test_father_build_app.py -v` | All pass |
| Unit | `pytest tests/unit/test_bot_cloner_routes.py tests/unit/test_clone_plan.py tests/unit/test_data_clone.py -q --no-cov -p no:cacheprovider` | 48/48 pass |
| Integration | `pytest tests/integration/ -q --ignore=tests/integration/conftest.py` | Skip if no DATABASE_URL |
| Postgres | `pytest tests/postgres/ -q --no-cov -p no:cacheprovider` | 1 skipped (needs TEST_DATABASE_URL) |
| E2E | Manual curl test against running godfather + father | Clone succeeds |

---

## Commit Strategy

Each task = 1 commit with conventional message:
- `fix(dgr-44): spawn_father signature with optional procs param`
- `feat(dgr-45): father self-registration at startup`
- `fix(dgr-48-father): init_schema before persistence in build_app`
- `docs(dgr-51b): keep create_all for bootstrap, defer Alembic`
- `fix(dgr-44): spawn_father signature with optional procs param`
- `feat(dgr-45): father self-registration at startup`
- `fix(dgr-48-father): init_schema before persistence in build_app`
- `docs(dgr-51b): keep create_all for bootstrap, defer Alembic`
- `fix(dgr-44): spawn_father signature with optional procs param`
- `feat(dgr-45): father self-registration at startup`
- `fix(dgr-48-father): init_schema before persistence in build_app`
- `docs(dgr-51b): keep create_all for bootstrap, defer Alembic`
- `fix(dgr-44): spawn_father signature with optional procs param`
- `feat(dgr-45): father self-registration at startup`
- `fix(dgr-48-father): init_schema before persistence in build_app`
- `docs(dgr-51b): keep create_all for bootstrap, defer Alembic`
- `fix(dgr-46/50): Postgres test infra - remove SQLite autouse, add Postgres fixture`

---

## Self-Review Checklist

- [ ] All DGRs from design doc have corresponding tasks
- [ ] Each task has: failing test → implementation → passing test → commit
- [ ] Exact file paths and line numbers referenced
- [ ] Test commands are exact and runnable
- [ ] No placeholders ("TBD", "implement later")
- [ ] Commit messages follow conventional commits
- [ ] No task depends on unimplemented future task (topological order)

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-10-03-father-infrastructure.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
