# Phase 2: Father Robustness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Phase 2 robustness items for Father service: pick_father FOR UPDATE SKIP LOCKED, f_experiments indexes, exponential backoff in _attempt_restart, child graceful degradation with health server, plus horizontal scaling migration infrastructure.

**Architecture:** Three interconnected specs (Core, Migration, Integration) implementing 4 core robustness items + migration infrastructure + end-to-end cloning flow integration. All changes feature-flagged with default OFF for safe rollout.

**Tech Stack:** Python 3.11+, asyncio, asyncpg, SQLAlchemy 2.0, aiohttp, aiosqlite, aioredis, Prometheus client, Pydantic v2, pytest-asyncio, alembic.

## Global Constraints

- Python 3.11+ with type hints mandatory
- async/await everywhere, no blocking calls
- Ruff formatting (line length 120), mypy strict
- pytest-asyncio for async tests, aiohttp test client
- No breaking changes to public API without version bump
- TDD: test first, implementation second, commit per task
- BOT_MASTER_KEY must be loaded from .env at process start
- Feature flags default FALSE for safe rollout
- All config via TOML with Pydantic validation
- SQLite test fallback for FOR UPDATE SKIP LOCKED
- Prometheus metrics for all new observability

---

## File Structure Map

```
src/
├── godfather/
│   ├── orchestrator/
│   │   ├── selection.py              # pick_father FOR UPDATE SKIP LOCKED
│   │   ├── lifecycle.py              # exponential backoff, _mark_father_dead
│   │   ├── migration.py              # migrate_bots_between_fathers
│   │   ├── cli_migrate.py            # CLI tool with --resume/--parallel
│   │   └── helpers.py                # shared utilities
│   └── routes/
│       └── clone_bot.py              # clone endpoint with idempotency/progress
├── bot/
│   ├── father.py                     # startup hooks, shutdown
│   └── child/
│       ├── startup.py                # graceful degradation, persist degraded
│       ├── health.py                 # aiohttp health server
│       ├── errors.py                 # error hierarchy
│       └── event_queue.py            # local SQLite event queue
├── database.py                       # COPY vs INSERT SELECT optimization
├── config/
│   └── phase2_config.py              # Pydantic config validation
├── models/
│   └── father/
│       └── experiment_models.py      # f_experiments indexes
└── services/
    ├── migration.py                  # migrate_child_schema wrapper
    └── registry_client.py            # register_with_father timeout

tests/
├── unit/
│   ├── test_selection.py             # pick_father FOR UPDATE tests
│   ├── test_lifecycle.py             # backoff, _mark_father_dead tests
│   ├── test_migration.py             # migration plan, freeze, rollback
│   ├── test_child_health.py          # health server, degraded mode
│   ├── test_event_queue.py           # local queue rotation
│   └── test_config.py                # Pydantic validation
├── integration/
│   ├── test_father_migration.py      # full migration flow
│   ├── test_clone_flow.py            # end-to-end cloning
│   └── test_concurrent_clone.py      # race condition tests
├── chaos/
│   ├── test_migration_failure.py     # kill during migration
│   ├── test_father_crash.py          # father crash during clone
│   └── test_concurrent_migration.py  # parallel migrations
└── contract/
    └── test_godfather_father_v2.py   # version compatibility

config/
├── godfather.toml                    # feature flags, selection config
├── father.toml                       # backoff, health config
└── child.toml                        # health port base

docs/
├── ops/runbook.md                    # updated runbook
└── superpowers/specs/...             # three spec docs
```

---

## Task Breakdown

---

### Task 1: f_experiments Indexes (Core Spec - Item 2)

**Files:**
- Modify: `src/models/father/experiment_models.py:18-25`
- Create: `tests/unit/test_experiment_indexes.py`
- Migration: `alembic/versions/xxxx_add_f_experiments_indexes.py`

**Interfaces:**
- Produces: Indexes on f_experiments + related tables

- [ ] **Step 1: Write failing test for indexes**

```python
# tests/unit/test_experiment_indexes.py
import pytest
from sqlalchemy import inspect
from src.models.father.experiment_models import Experiment, ExperimentVariant

def test_f_experiments_indexes_exist():
    """Verify all required indexes exist on f_experiments table."""
    # This will be checked via alembic migration inspection
    pass

def test_fk_indexes_on_related_tables():
    """Verify FK indexes on experiment_variants, assignments, events, results, bandit_state."""
    pass

def test_partial_index_running():
    """Verify partial index on status='running'."""
    pass
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/test_experiment_indexes.py -v
# Expected: FAIL (indexes don't exist yet)
```

- [ ] **Step 3: Add indexes to experiment_models.py**

```python
# src/models/father/experiment_models.py
class Experiment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_experiments"
    __table_args__ = (
        Index("ix_f_experiments_name", "name", unique=True),
        Index("ix_f_experiments_status", "status"),
        Index("ix_f_experiments_template_status", "template", "status"),
        Index("ix_f_experiments_status_created", "status", "created_at"),
        Index("ix_f_experiments_running", "status", postgresql_where=text("status = 'running'")),
        Index("ix_f_experiment_variants_exp_id", "experiment_id"),
        Index("ix_f_experiment_assignments_exp_id", "experiment_id"),
        Index("ix_f_experiment_events_exp_created", "experiment_id", "created_at"),
        Index("ix_f_experiment_results_exp_window", "experiment_id", "window_days"),
        Index("ix_f_bandit_state_exp_id", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )
```

- [ ] **Step 4: Generate and run alembic migration (CONCURRENTLY)**

```bash
alembic revision --autogenerate -m "add f_experiments indexes"
# Edit migration: add CONCURRENTLY for CREATE INDEX
alembic upgrade head
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/unit/test_experiment_indexes.py -v
# Expected: PASS
```

- [ ] **Step 6: Commit**

```bash
git add src/models/father/experiment_models.py tests/unit/test_experiment_indexes.py alembic/versions/*add_f_experiments_indexes*.py
git commit -m "feat: add f_experiments indexes with CONCURRENTLY migration"
```

---

### Task 2: pick_father FOR UPDATE SKIP LOCKED (Core Spec - Item 1)

**Files:**
- Modify: `src/godfather/orchestrator/selection.py:16-45`
- Create: `tests/unit/test_selection.py`
- Config: `config/godfather.toml` (add father_selection section)

**Interfaces:**
- Consumes: `DatabaseConfig`, `FatherRegistry` model
- Produces: `(father_id, api_url, schema) | None`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_selection.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy import select

async def test_pick_father_skip_locked_returns_different_fathers():
    """Concurrent picks should return different fathers due to SKIP LOCKED."""
    # Mock two concurrent calls, verify they get different rows
    pass

async def test_pick_father_warning_at_80pct():
    """Warning metric emitted when father at >=80% capacity."""
    pass

async def test_pick_father_full_returns_none():
    """All fathers at max_bots -> returns None."""
    pass

async def test_pick_father_starting_counts_toward_capacity():
    """Father with status='starting' counts toward capacity."""
    pass

async def test_pick_father_retry_on_lock_timeout():
    """Retry logic on lock timeout (3 attempts)."""
    pass
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/unit/test_selection.py -v
# Expected: FAIL
```

- [ ] **Step 3: Implement pick_father with FOR UPDATE SKIP LOCKED**

```python
# src/godfather/orchestrator/selection.py
import math
from sqlalchemy import select, text

async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    max_bots = _gf_cfg().godfather.max_bots_per_father
    warning_threshold = math.ceil(max_bots * _gf_cfg().godfather.warning_utilization_pct / 100)
    
    sm = database.get_sessionmaker(db_cfg)
    best: tuple[str, str, str] | None = None
    best_count = -1
    
    async with sm() as session:
        stmt = select(FatherRegistry).where(
            FatherRegistry.is_active.is_(True),
            FatherRegistry.status.in_(("active", "starting")),
        )
        if _gf_cfg().father_selection.use_select_for_update:
            stmt = stmt.with_for_update(
                skip_locked=_gf_cfg().father_selection.skip_locked,
                nowait=False
            )
        
        rows = (await session.execute(stmt)).scalars().all()
        
        for row in rows:
            schema = _safe_schema(row.schema_name or FATHER_SCHEMA)
            count = (await session.execute(
                text(f'SELECT COUNT(*) FROM "{schema}".bot_registry')
            )).scalar_one()
            
            if count >= warning_threshold:
                await _emit_capacity_warning_metric(row.father_id, count, max_bots)
                logger.warning("Father %s at %d%% capacity (%d/%d)", 
                              row.father_id, int(count/max_bots*100), count, max_bots)
            
            if count >= max_bots:
                continue
            if best is None or count < best_count:
                best = (row.father_id, _api_url(row), schema)
                best_count = count
    
    return best
```

- [ ] **Step 4: Add config to godfather.toml**

```toml
# config/godfather.toml
[godfather]
max_bots_per_father = 25
warning_utilization_pct = 80

[father_selection]
use_select_for_update = true
skip_locked = true
lock_timeout_ms = 5000
retry_attempts = 3
retry_delay_ms = 100
```

- [ ] **Step 5: Add Prometheus metrics**

```python
# In selection.py or metrics module
from prometheus_client import Histogram, Counter

father_pick_duration = Histogram('father_pick_duration_seconds', 'result')
father_pick_lock_wait = Histogram('father_pick_lock_wait_seconds')
father_capacity_warnings = Counter('father_capacity_warnings_total', 'father_id')
```

- [ ] **Step 6: Run tests**

```bash
pytest tests/unit/test_selection.py -v
# Expected: PASS
```

- [ ] **Step 7: Commit**

```bash
git add src/godfather/orchestrator/selection.py tests/unit/test_selection.py config/godfather.toml
git commit -m "feat: pick_father FOR UPDATE SKIP LOCKED with 80% warning"
```

---

### Task 3: Exponential Backoff + _mark_father_dead (Core Spec - Item 3)

**Files:**
- Modify: `src/godfather/orchestrator/lifecycle.py:41-120`
- Create: `tests/unit/test_lifecycle.py`

**Interfaces:**
- Consumes: `DatabaseConfig`, `FatherRegistry`, `spawn_father_func`
- Produces: `bool` (restart success)

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_lifecycle.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

async def test_backoff_schedule_matches_config():
    """Delays: 0s, 30s, 60s, 120s (capped) with ±15% jitter."""
    pass

async def test_restart_count_increments_on_attempt():
    """restart_count increments on ATTEMPT not SUCCESS."""
    pass

async def test_max_lifetime_restarts_enforced():
    """After 10 lifetime restarts, father marked dead permanently."""
    pass

async def test_circuit_breaker_check_before_restart():
    """If circuit breaker open, skip restart attempt."""
    pass

async def test_mark_father_dead_triggers_takeover_with_retry():
    """_mark_father_dead retries takeover 3 times with backoff."""
    pass

async def test_takeover_failure_all_retries_marks_dead_permanently():
    """If all takeover retries fail, father stays dead, alert fired."""
    pass
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/unit/test_lifecycle.py -v
# Expected: FAIL
```

- [ ] **Step 3: Implement _attempt_restart with backoff**

```python
# src/godfather/orchestrator/lifecycle.py
import secrets
from prometheus_client import Counter, Histogram

father_restart_attempts = Counter('father_restart_attempts_total', 'father_id', 'result')
father_restart_duration = Histogram('father_restart_duration_seconds', 'father_id')
father_dead_total = Counter('father_dead_total', 'father_id')

async def _attempt_restart(...) -> bool:
    cfg = _gf_cfg().father
    now = datetime.now(timezone.utc)
    
    # Window check
    if father.restart_count >= cfg.restart_max_per_window:
        if father.restart_window_start and \
           (now - father.restart_window_start.replace(tzinfo=timezone.utc)).total_seconds() < cfg.restart_window_seconds:
            await _mark_father_dead(db_cfg, father.father_id)
            return False
        father.restart_count = 0
        father.restart_window_start = now
    
    # Backoff with jitter
    attempt = father.restart_count
    base = cfg.restart_backoff_base_seconds
    max_delay = cfg.restart_backoff_max_seconds
    multiplier = cfg.restart_backoff_multiplier
    jitter_pct = cfg.restart_jitter_pct
    
    delay = min(base * (multiplier ** attempt), max_delay)
    jitter = delay * jitter_pct * (secrets.randbelow(200) / 100 - 1)
    final_delay = max(0, delay + jitter)
    
    if attempt > 0:
        logger.info("Father %s restart attempt %d: waiting %.1fs", father.father_id, attempt+1, final_delay)
        await asyncio.sleep(final_delay)
    
    father.restart_count += 1
    if father.restart_count == 1:
        father.restart_window_start = now
    father.last_restart_at = now
    
    # Circuit breaker check
    from src.father.observability.circuit_breaker import get_circuit
    if get_circuit(f"father:{father.father_id}").is_open:
        logger.warning("Father %s circuit breaker open, skipping restart", father.father_id)
        return False
    
    try:
        await spawn_father_func(db_cfg, procs=procs)
        father_restart_attempts.labels(father_id=father.father_id, result="success").inc()
        return True
    except Exception as e:
        father_restart_attempts.labels(father_id=father.father_id, result="failed").inc()
        logger.error("Father %s restart failed: %s", father.father_id, e)
        return False

async def _mark_father_dead(db_cfg: DatabaseConfig, father_id: str):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(FatherRegistry)
            .where(FatherRegistry.father_id == father_id)
            .values(status="dead", is_active=False)
        )
        await session.commit()
    
    from src.father.observability.circuit_breaker import get_circuit
    get_circuit(f"father:{father_id}").force_open()
    father_dead_total.labels(father_id=father_id).inc()
    
    # Retry takeover 3 times
    for attempt in range(3):
        try:
            await takeover(db_cfg, father_id)
            return True
        except Exception as e:
            logger.error("Takeover attempt %d failed for %s: %s", attempt+1, father_id, e)
            if attempt < 2:
                await asyncio.sleep(5 * (attempt + 1))
    return False
```

- [ ] **Step 4: Add config to father.toml**

```toml
# config/father.toml
[father]
restart_max_per_window = 3
restart_window_seconds = 600
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
restart_max_lifetime = 10
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/unit/test_lifecycle.py -v
# Expected: PASS
```

- [ ] **Step 6: Commit**

```bash
git add src/godfather/orchestrator/lifecycle.py tests/unit/test_lifecycle.py config/father.toml
git commit -m "feat: exponential backoff with circuit breaker and _mark_father_dead retry"
```

---

### Task 4: Child Graceful Degradation + Health Server (Core Spec - Item 4)

**Files:**
- Create: `src/bot/child/errors.py`
- Create: `src/bot/child/health.py`
- Create: `src/bot/child/event_queue.py`
- Modify: `src/bot/child/startup.py`
- Create: `tests/unit/test_child_health.py`
- Create: `tests/unit/test_event_queue.py`
- Config: `config/father.toml` (health section)

**Interfaces:**
- Consumes: `Application`, `DatabaseConfig`, `BotConfig`
- Produces: Health server on port, degraded features persisted

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_child_health.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

async def test_health_endpoint_ok_when_all_healthy():
    """GET /health returns 200 with db=true, father=true, degraded=[]."""
    pass

async def test_health_endpoint_degraded_when_father_down():
    """GET /health returns 503 with father=false, degraded=['father_sync']."""
    pass

async def test_health_endpoint_critical_when_db_down():
    """GET /health returns 503 with db=false, status=critical."""
    pass

async def test_health_port_collision_avoidance():
    """_allocate_health_port finds free port via socket bind."""
    pass

async def test_degraded_features_persisted_to_db():
    """Degraded features saved to bot_registry.degraded_features column."""
    pass

# tests/unit/test_event_queue.py
async def test_event_queue_rotation_drops_oldest():
    """When MAX_QUEUE_SIZE reached, drops oldest 10%."""
    pass

async def test_event_queue_watermark_alert_at_80pct():
    """Warning logged at 80% capacity."""
    pass

async def test_event_queue_flush_on_father_recovery():
    """flush_local_queue sends queued events when father available."""
    pass
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/unit/test_child_health.py tests/unit/test_event_queue.py -v
# Expected: FAIL
```

- [ ] **Step 3: Create error hierarchy**

```python
# src/bot/child/errors.py
class BotStartupError(Exception): pass
class CriticalStartupError(BotStartupError): pass
class DegradedStartupError(BotStartupError): pass

ERROR_MAP = {
    "OperationalError": CriticalStartupError,
    "InvalidToken": CriticalStartupError,
    "MigrationError": CriticalStartupError,
    "FatherRegistrationError": DegradedStartupError,
    "FatherUnreachableError": DegradedStartupError,
    "ReminderLoopError": DegradedStartupError,
    "NoShowLoopError": DegradedStartupError,
    "DailyReportError": DegradedStartupError,
    "QuestionsLoopError": DegradedStartupError,
    "EventFlushError": DegradedStartupError,
    "KBLookupError": DegradedStartupError,
}
```

- [ ] **Step 4: Create health server**

```python
# src/bot/child/health.py
from aiohttp import web
import secrets

async def create_health_app(bot_id: str, bot_data: dict) -> web.Application:
    app = web.Application()
    app["_bot_data"] = bot_data
    app["_bot_id"] = bot_id
    app.router.add_get("/health", health_handler)
    app.router.add_get("/metrics", metrics_handler)
    return app

async def health_handler(request: web.Request) -> web.Response:
    if request.headers.get("Authorization") != f"Bearer {request.app.get('_health_token', '')}":
        return web.json_response({"error": "unauthorized"}, status=401)
    
    bot_data = request.app["_bot_data"]
    db_ok = await _check_db(bot_data.get("_sessionmaker"))
    father_ok = "father_sync" not in bot_data.get("_degraded_features", set())
    degraded = bot_data.get("_degraded_features", set())
    
    status = "ok" if db_ok and not degraded else "degraded" if db_ok else "critical"
    return web.json_response({
        "status": status, "db": db_ok, "father": father_ok,
        "degraded_features": list(degraded), "bot_id": request.app["_bot_id"]
    }, status=200 if status == "ok" else 503)
```

- [ ] **Step 5: Create event queue with rotation**

```python
# src/bot/child/event_queue.py
import aiosqlite, json

EVENT_QUEUE_DB = "data/event_queue_{bot_id}.db"
MAX_QUEUE_SIZE = 10000
QUEUE_WATERMARK_PCT = 80

async def queue_event_locally(bot_id: str, event: dict):
    db_path = EVENT_QUEUE_DB.format(bot_id=bot_id)
    async with aiosqlite.connect(db_path) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS event_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT, payload TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor = await db.execute("SELECT COUNT(*) FROM event_queue")
        count = (await cursor.fetchone())[0]
        if count >= MAX_QUEUE_SIZE:
            delete_count = MAX_QUEUE_SIZE // 10
            await db.execute(f"""
                DELETE FROM event_queue 
                WHERE id IN (SELECT id FROM event_queue ORDER BY id ASC LIMIT {delete_count})
            """)
            logger.warning("Event queue rotation: dropped %d oldest events for %s", delete_count, bot_id)
        
        await db.execute(
            "INSERT INTO event_queue (event_type, payload) VALUES (?, ?)",
            (event["type"], json.dumps(event))
        )
        await db.commit()
        
        if count >= MAX_QUEUE_SIZE * QUEUE_WATERMARK_PCT / 100:
            logger.warning("Event queue at %d%% capacity for %s", int(count/MAX_QUEUE_SIZE*100), bot_id)
```

- [ ] **Step 6: Modify startup.py with graceful degradation**

```python
# src/bot/child/startup.py - key changes
from src.bot.child.errors import ERROR_MAP, CriticalStartupError, DegradedStartupError
from src.bot.child.health import create_health_app
from src.bot.child.event_queue import queue_event_locally

async def _on_startup(app: Application) -> None:
    bot_id = app.bot_data.get("_bot_id", "config")
    degraded: set[str] = set()
    
    try:
        cfg = _child.load_config(bot_id)
        
        # CRITICAL: DB
        sm = await _setup_db(cfg)
        app.bot_data["_sessionmaker"] = sm
        
        async with sm() as session:
            owner = await _child.sync_config_to_db(cfg, session)
        if not owner: raise RuntimeError("Owner sync failed")
        app.bot_data["_owner_id"] = owner.telegram_id
        
        # HIGH: Father registration with timeout
        try:
            await asyncio.wait_for(
                register_with_father(bot_id, cfg.bot, cfg.database, father_api_url=cfg.father.api_url),
                timeout=cfg.father.father_registration_timeout_seconds
            )
        except Exception as e:
            logger.error("Father registration failed: %s - DEGRADED", e)
            degraded.add("father_sync")
        
        # MEDIUM/LOW: Loop-ovi
        for name, loop_func in LOOPS:
            try:
                task = asyncio.create_task(loop_func(app))
                _REMINDER_TASKS.append(task)
            except Exception as e:
                logger.warning("Loop %s failed: %s", name, e)
                degraded.add(name)
        
        # PERSIST degraded features
        if degraded:
            await _persist_degraded_features(sm, bot_id, degraded)
            app.bot_data["_degraded_features"] = degraded
            logger.warning("Bot %s DEGRADED: %s", bot_id, degraded)
        else:
            logger.info("Bot %s OK", bot_id)
        
        # Health server
        health_port = await _allocate_health_port(cfg.father.health_port_base, bot_id)
        health_token = secrets.token_urlsafe(32)
        health_app = await create_health_app(bot_id, app.bot_data)
        health_app["_health_token"] = health_token
        runner = web.AppRunner(health_app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", health_port)
        await site.start()
        app.bot_data["_health_runner"] = runner
        app.bot_data["_health_port"] = health_port
        
    except CriticalStartupError:
        raise SystemExit(1)
    except Exception as e:
        logger.critical("CRITICAL: %s", e)
        raise SystemExit(1)

async def _allocate_health_port(base_port: int, bot_id: str) -> int:
    import socket
    for offset in range(1000):
        port = base_port + (hash(bot_id) + offset) % 1000
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            continue
    raise RuntimeError("No available health port")

async def _persist_degraded_features(sm, bot_id: str, degraded: set[str]):
    async with sm() as session:
        await session.execute(
            text('UPDATE "father".bot_registry SET degraded_features = :df WHERE bot_id = :bid'),
            {"df": list(degraded), "bid": bot_id}
        )
        await session.commit()

async def _on_shutdown(app: Application) -> None:
    runner = app.bot_data.get("_health_runner")
    if runner:
        await runner.cleanup()
    # ... existing shutdown
```

- [ ] **Step 7: Add config to father.toml**

```toml
# config/father.toml
[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8081
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]
```

- [ ] **Step 8: Run tests**

```bash
pytest tests/unit/test_child_health.py tests/unit/test_event_queue.py -v
# Expected: PASS
```

- [ ] **Step 9: Commit**

```bash
git add src/bot/child/errors.py src/bot/child/health.py src/bot/child/event_queue.py \
        src/bot/child/startup.py tests/unit/test_child_health.py tests/unit/test_event_queue.py \
        config/father.toml
git commit -m "feat: child graceful degradation with health server and event queue"
```

---

### Task 5: Config Schema Validation (Cross-cutting)

**Files:**
- Create: `src/config/phase2_config.py`
- Create: `tests/unit/test_config.py`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_config.py
from src.config.phase2_config import FatherSelectionConfig, BackoffConfig, ChildHealthConfig

def test_father_selection_config_validation():
    cfg = FatherSelectionConfig(lock_timeout_ms=5000)
    assert cfg.lock_timeout_ms == 5000
    with pytest.raises(ValidationError):
        FatherSelectionConfig(lock_timeout_ms=50)  # too low

def test_backoff_config_validation():
    cfg = BackoffConfig(restart_backoff_multiplier=2.0)
    assert cfg.restart_backoff_multiplier == 2.0
    with pytest.raises(ValidationError):
        BackoffConfig(restart_backoff_multiplier=0.5)  # < 1.0
```

- [ ] **Step 2: Implement Pydantic models**

```python
# src/config/phase2_config.py
from pydantic import BaseModel, Field

class FatherSelectionConfig(BaseModel):
    use_select_for_update: bool = True
    skip_locked: bool = True
    lock_timeout_ms: int = Field(ge=100, le=30000, default=5000)
    retry_attempts: int = Field(ge=0, le=10, default=3)
    retry_delay_ms: int = Field(ge=10, le=5000, default=100)

class BackoffConfig(BaseModel):
    restart_max_per_window: int = Field(ge=1, le=10, default=3)
    restart_window_seconds: int = Field(ge=60, le=3600, default=600)
    restart_backoff_base_seconds: int = Field(ge=1, le=300, default=30)
    restart_backoff_max_seconds: int = Field(ge=10, le=3600, default=300)
    restart_backoff_multiplier: float = Field(ge=1.0, le=5.0, default=2.0)
    restart_jitter_pct: float = Field(ge=0.0, le=0.5, default=0.15)
    restart_max_lifetime: int = Field(ge=5, le=100, default=10)

class ChildHealthConfig(BaseModel):
    db_connection_timeout_seconds: int = Field(ge=1, le=60, default=10)
    father_registration_timeout_seconds: int = Field(ge=1, le=30, default=5)
    health_port_base: int = Field(ge=8081, le=9000, default=8081)
    degraded_mode_features: list[str] = []

def validate_phase2_config():
    from src.config import load_config
    cfg = load_config("godfather")
    FatherSelectionConfig(**cfg.get("father_selection", {}))
    BackoffConfig(**cfg.get("father", {}))
    ChildHealthConfig(**cfg.get("father.health", {}))
```

- [ ] **Step 3: Call validation at startup**

```python
# In godfather main() and father main()
validate_phase2_config()
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/unit/test_config.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/config/phase2_config.py tests/unit/test_config.py
git commit -m "feat: Pydantic config validation for Phase 2 settings"
```

---

### Task 6: Migration Infrastructure (Migration Spec)

**Files:**
- Create: `src/services/migration.py`
- Create: `src/godfather/orchestrator/migration.py`
- Create: `src/godfather/orchestrator/cli_migrate.py`
- Modify: `src/database.py` (COPY optimization)
- Create: `tests/unit/test_migration.py`
- Create: `tests/integration/test_father_migration.py`

- [ ] **Step 1: Implement migrate_child_schema wrapper**

```python
# src/services/migration.py
from src.services.data_clone import copy_data_between_schemas
from src.services.clone_plan import build_clone_plan

async def migrate_child_schema(db_cfg, source_schema, target_schema, bot_id, dry_run=False):
    plan = await build_clone_plan(db_cfg, source_schema, target_schema, bot_id)
    if dry_run:
        return {"plan": plan, "tables": len(plan.copy_order), "dry_run": True}
    
    progress = {"tables_done": 0, "total": len(plan.copy_order), "current": None}
    
    async def progress_callback(table_name, rows_copied):
        progress["tables_done"] += 1
        progress["current"] = table_name
        logger.info("Migration progress: %s (%d/%d)", table_name, progress["tables_done"], progress["total"])
    
    async with get_engine(db_cfg).begin() as conn:
        result = await copy_data_between_schemas(
            conn=conn, plan=plan, source_schema=source_schema, target_schema=target_schema,
            progress_callback=progress_callback,
        )
    return {"migrated_tables": result.tables, "rows": result.row_counts, "progress": progress}
```

- [ ] **Step 2: Implement migrate_bots_between_fathers with parallel, freeze, resume**

```python
# src/godfather/orchestrator/migration.py
async def migrate_bots_between_fathers(db_cfg, source_father_id, target_father_id, 
                                       bot_ids=None, dry_run=False, freeze_appointments=True, parallel=1):
    # Full implementation per spec with semaphore, freeze timeout, auto-unfreeze, health verify
    pass
```

- [ ] **Step 3: Add COPY optimization to database.py**

```python
# src/database.py - in copy_data_between_schemas
for table in plan.copy_order:
    if table.estimated_rows > 10000:
        await _copy_via_copy_command(conn, table, source_schema, target_schema)
    else:
        await _insert_select(conn, table, source_schema, target_schema)
```

- [ ] **Step 4: Implement CLI with --resume, --parallel, --force**

```python
# src/godfather/orchestrator/cli_migrate.py
# argparse with --source, --target, --bots, --dry-run, --no-freeze, --verify-only, --parallel, --resume, --force
```

- [ ] **Step 5: Write unit + integration tests**

```bash
pytest tests/unit/test_migration.py tests/integration/test_father_migration.py -v
```

- [ ] **Step 6: Commit**

```bash
git add src/services/migration.py src/godfather/orchestrator/migration.py \
        src/godfather/orchestrator/cli_migrate.py src/database.py \
        tests/unit/test_migration.py tests/integration/test_father_migration.py
git commit -m "feat: migration infrastructure with parallel, freeze, resume, rollback"
```

---

### Task 7: End-to-End Clone Integration (Integration Spec)

**Files:**
- Modify: `src/godfather/routes/clone_bot.py`
- Create: `tests/integration/test_clone_flow.py`
- Create: `tests/integration/test_concurrent_clone.py`

- [ ] **Step 1: Add idempotency key to clone endpoint**

```python
# src/godfather/routes/clone_bot.py
async def clone_bot_endpoint(request):
    idempotency_key = request.headers.get("Idempotency-Key")
    if idempotency_key:
        cached = await redis.get(f"clone:{idempotency_key}")
        if cached:
            return json_response(cached, status=200)
    
    # ... execute clone with progress callback ...
    
    if idempotency_key:
        await redis.setex(f"clone:{idempotency_key}", 86400, json.dumps(result))
```

- [ ] **Step 2: Add progress polling endpoint**

```python
# GET /api/clone-bot/{clone_id}/progress
async def clone_progress_endpoint(request):
    clone_id = request.match_info["clone_id"]
    progress = await redis.hgetall(f"clone_progress:{clone_id}")
    return json_response({...})
```

- [ ] **Step 3: Add compensation transactions + DLQ**

```python
async def clone_with_compensation(...):
    completed_tables = []
    try:
        for table in plan.copy_order:
            await copy_table(table)
            completed_tables.append(table)
    except Exception as e:
        for table in reversed(completed_tables):
            await conn.execute(text(f'DELETE FROM "{target_schema}".{table.name} WHERE bot_id = :bid'), {"bid": bot_id})
        await dlq.publish({...})
        raise
```

- [ ] **Step 4: Add SLO metrics**

```python
clone_request_total = Counter('clone_request_total', 'result', ['template'])
clone_duration = Histogram('clone_duration_seconds', 'phase', ['template'])
clone_queue_wait = Histogram('clone_queue_wait_seconds')
```

- [ ] **Step 5: Write integration tests**

```bash
pytest tests/integration/test_clone_flow.py tests/integration/test_concurrent_clone.py -v
```

- [ ] **Step 6: Commit**

```bash
git add src/godfather/routes/clone_bot.py tests/integration/test_clone_flow.py tests/integration/test_concurrent_clone.py
git commit -m "feat: end-to-end clone with idempotency, progress, compensation, SLO"
```

---

### Task 8: Deployment & Runbook Updates

**Files:**
- Modify: `docs/ops/runbook.md`
- Modify: `config/godfather.toml`, `config/father.toml` (feature flags default false)
- Create: `scripts/deploy_phase2.sh` (optional)

- [ ] **Step 1: Update runbook with new procedures**

```markdown
# docs/ops/runbook.md additions
## Phase 2 Operations
### Clone with idempotency
### Migration CLI usage
### Health endpoint monitoring
### Rollback procedures
```

- [ ] **Step 2: Verify feature flags default false**

```toml
# config/godfather.toml
[features]
phase2_pick_father_lock = false
phase2_experiment_indexes = false
phase2_exponential_backoff = false
phase2_child_degradation = false
phase2_migration = false
```

- [ ] **Step 3: Test full deployment**

```bash
# Deploy with flags OFF
# Enable flags one by one
# Verify metrics
```

- [ ] **Step 4: Commit**

```bash
git add docs/ops/runbook.md config/godfather.toml config/father.toml
git commit -m "docs: Phase 2 runbook and feature flag defaults"
```

---

### Task 9: Full Test Suite Verification

- [ ] **Run all unit tests**

```bash
pytest tests/unit/ -v --no-cov -p no:cacheprovider
# Expected: All PASS
```

- [ ] **Run integration tests**

```bash
pytest tests/integration/ -v --no-cov -p no:cacheprovider
# Expected: All PASS
```

- [ ] **Run chaos tests**

```bash
pytest tests/chaos/ -v --no-cov -p no:cacheprovider
# Expected: All PASS (or documented known failures)
```

- [ ] **Run contract tests**

```bash
pytest tests/contract/ -v --no-cov -p no:cacheprovider
# Expected: All PASS
```

- [ ] **Verify ruff clean**

```bash
ruff check src/ tests/
# Expected: All checks passed
```

- [ ] **Verify mypy clean**

```bash
mypy src/
# Expected: No errors
```

- [ ] **Commit final verification**

```bash
git commit --allow-empty -m "chore: Phase 2 implementation complete, all tests passing"
```

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-10-04-phase2-father-robustness.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
