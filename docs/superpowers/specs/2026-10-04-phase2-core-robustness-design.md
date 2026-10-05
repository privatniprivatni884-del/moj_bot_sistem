# Phase 2 Core: Father Robustness (4 stavke)

**Date:** 2026-10-04  
**Status:** DRAFT - Pending Review  
**Scope:** 4 robustness stavke - BEZ migracije (migracija u zasebnom spec-u)  
**Depends on:** Father Infrastructure (DGR-44,45,48,51) ✅ COMPLETE

---

## 1. Stavka 1: pick_father FOR UPDATE SKIP LOCKED

### Problem
Race condition pri konkurentnim `/clone-bot` zahtevima. Dva zahteva vide istog fathera sa `count < max_bots` → oba izaberu istog → prelazak limita.

### Rešenje
```python
# src/godfather/orchestrator/selection.py
async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    max_bots = _gf_cfg().godfather.max_bots_per_father
    warning_threshold = math.ceil(max_bots * _gf_cfg().godfather.warning_utilization_pct / 100)
    
    sm = database.get_sessionmaker(db_cfg)
    best: tuple[str, str, str] | None = None
    best_count = -1
    
    async with sm() as session:
        stmt = select(FatherRegistry).where(
            FatherRegistry.is_active.is_(True),
            FatherRegistry.status.in_(("active", "starting")),  # starting TAMBI counts toward capacity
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
            
            # 80% WARNING - emituj metrik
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

### Config (config/godfather.toml)
```toml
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

### Metrike (Prometheus)
```python
father_pick_duration = Histogram('father_pick_duration_seconds', 'result')
father_pick_lock_wait = Histogram('father_pick_lock_wait_seconds')
father_capacity_warnings = Counter('father_capacity_warnings_total', 'father_id')
```

### Integracija sa kloniranjem
- `spawn_father()` se poziva kada `pick_father()` vrati `None` (svi puni)
- Warning metrika triggera auto-scaling alert → operater dodaje novog fathera
- **Veza sa Migration spec:** Kad se doda novi father, migracija premešta botove sa punih

---

## 2. Stavka 2: f_experiments Indeksi

### Indeksi (src/models/father/experiment_models.py)
```python
class Experiment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_experiments"
    __table_args__ = (
        Index("ix_f_experiments_name", "name", unique=True),
        Index("ix_f_experiments_status", "status"),
        Index("ix_f_experiments_template_status", "template", "status"),
        Index("ix_f_experiments_status_created", "status", "created_at"),
        # Parcijalni index za najčešći query
        Index("ix_f_experiments_running", "status", postgresql_where=text("status = 'running'")),
        # FK indeksi za related tabele
        Index("ix_f_experiment_variants_exp_id", "experiment_id"),
        Index("ix_f_experiment_assignments_exp_id", "experiment_id"),
        Index("ix_f_experiment_events_exp_created", "experiment_id", "created_at"),
        Index("ix_f_experiment_results_exp_window", "experiment_id", "window_days"),
        Index("ix_f_bandit_state_exp_id", "experiment_id"),
        {"schema": FATHER_SCHEMA},
    )
```

**Napomena:** `unique=True` na `name` zahteva `citext` extension ili `lower(name)` za case-insensitive unique constraint. Dodaj u migraciju:
```sql
CREATE EXTENSION IF NOT EXISTS citext;
-- ili koristiti: Index("ix_f_experiments_name_lower", text("lower(name)"), unique=True)
```

### Migracija indeksa (CONCURRENTLY - zasebna transakcija)
```python
# Alembic migracija - CREATE INDEX CONCURRENTLY ne može u transakciji
def upgrade():
    op.execute("CREATE INDEX CONCURRENTLY ix_f_experiments_name ON father.f_experiments (name)")
    op.execute("CREATE INDEX CONCURRENTLY ix_f_experiments_status ON father.f_experiments (status)")
    # ...
```

### Integracija sa kloniranjem
- Eksperimenti se kloniraju zajedno sa botom (data_clone.py)
- Indeksi ubrzavaju `pick_father` → `count` query-eve ako eksperimenti rade po fatheru

---

## 3. Stavka 3: Exponential Backoff u _attempt_restart

### Algoritam (src/godfather/orchestrator/lifecycle.py)
```python
async def _attempt_restart(...) -> bool:
    cfg = _gf_cfg().father
    now = datetime.now(timezone.utc)
    
    # Proveri window
    if father.restart_count >= cfg.restart_max_per_window:
        if father.restart_window_start and \
           (now - father.restart_window_start.replace(tzinfo=timezone.utc)).total_seconds() < cfg.restart_window_seconds:
            await _mark_father_dead(db_cfg, father.father_id)
            return False
        father.restart_count = 0
        father.restart_window_start = now
    
    # Backoff sa jitter (secrets.SystemRandom za consistency)
    import secrets
    attempt = father.restart_count
    base = cfg.restart_backoff_base_seconds
    max_delay = cfg.restart_backoff_max_seconds
    multiplier = cfg.restart_backoff_multiplier
    jitter_pct = cfg.restart_jitter_pct
    
    delay = min(base * (multiplier ** attempt), max_delay)
    jitter = delay * jitter_pct * (secrets.randbelow(200) / 100 - 1)  # ±jitter%
    final_delay = max(0, delay + jitter)
    
    if attempt > 0:
        logger.info("Father %s restart attempt %d: waiting %.1fs", father.father_id, attempt+1, final_delay)
        await asyncio.sleep(final_delay)
    
    father.restart_count += 1
    if father.restart_count == 1:
        father.restart_window_start = now
    father.last_restart_at = now
    
    # Circuit breaker check pre restart
    from src.father.observability.circuit_breaker import get_circuit
    if get_circuit(f"father:{father.father_id}").is_open:
        logger.warning("Father %s circuit breaker open, skipping restart", father.father_id)
        return False
    
    try:
        await spawn_father_func(db_cfg, procs=procs)
        return True
    except Exception as e:
        logger.error("Father %s restart failed: %s", father.father_id, e)
        return False


async def _mark_father_dead(db_cfg: DatabaseConfig, father_id: str):
    """Mark father as dead + trigger circuit breaker + takeover SA RETRY."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(FatherRegistry)
            .where(FatherRegistry.father_id == father_id)
            .values(status="dead", is_active=False)
        )
        await session.commit()
    
    # Circuit breaker
    from src.father.observability.circuit_breaker import get_circuit
    get_circuit(f"father:{father_id}").force_open()
    
    # Trigger takeover SA RETRY (max 3 puta)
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

### Config (config/father.toml)
```toml
[father]
restart_max_per_window = 3
restart_window_seconds = 600
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
# NOVO: max lifetime restarts
restart_max_lifetime = 10
```

### Metrike
```python
father_restart_attempts = Counter('father_restart_attempts_total', 'father_id', 'result')
father_restart_duration = Histogram('father_restart_duration_seconds', 'father_id')
father_dead_total = Counter('father_dead_total', 'father_id')
```

### Integracija sa kloniranjem
- Kad father umre (`status=dead`), `takeover()` preuzima botove na zdravog fathera
- **Veza sa Migration spec:** Planirana migracija koristi istu `migrate_bots_between_fathers()` logiku
- Child botovi dobije novi `father.api_url` u TOML-u

---

## 4. Stavka 4: Child Graceful Degradation

### Error Hijerarhija (src/bot/child/errors.py - NOVI FAJL)
```python
class BotStartupError(Exception): pass
class CriticalStartupError(BotStartupError): pass
class DegradedStartupError(BotStartupError): pass

ERROR_MAP = {
    "OperationalError": CriticalStartupError,      # DB down
    "InvalidToken": CriticalStartupError,           # Telegram token
    "MigrationError": CriticalStartupError,         # Schema migracija
    "FatherRegistrationError": DegradedStartupError,
    "FatherUnreachableError": DegradedStartupError,
    "ReminderLoopError": DegradedStartupError,
    "NoShowLoopError": DegradedStartupError,
    "DailyReportError": DegradedStartupError,
    "QuestionsLoopError": DegradedStartupError,
    "EventFlushError": DegradedStartupError,        # queue locally
    "KBLookupError": DegradedStartupError,
}
```

### Health Server (NOVI: src/bot/child/health.py)
```python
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
    # Basic auth za localhost (opciono)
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

### Startup Flow (src/bot/child/startup.py - izmenjen)
```python
async def _on_startup(app: Application) -> None:
    bot_id = app.bot_data.get("_bot_id", "config")
    degraded: set[str] = set()
    
    try:
        cfg = _child.load_config(bot_id)
        
        # CRITICAL
        sm = await _setup_db(cfg)
        app.bot_data["_sessionmaker"] = sm
        
        async with sm() as session:
            owner = await _child.sync_config_to_db(cfg, session)
        if not owner: raise RuntimeError("Owner sync failed")
        app.bot_data["_owner_id"] = owner.telegram_id
        
        # HIGH - Father registration
        try:
            await asyncio.wait_for(
                register_with_father(bot_id, cfg.bot, cfg.database, father_api_url=cfg.father.api_url),
                timeout=cfg.father.father_registration_timeout_seconds
            )
        except Exception as e:
            logger.error("Father registration failed: %s - DEGRADED", e)
            degraded.add("father_sync")
        
        # MEDIUM/LOW - Loop-ovi
        for name, loop_func in LOOPS:
            try:
                task = asyncio.create_task(loop_func(app))
                _REMINDER_TASKS.append(task)
            except Exception as e:
                logger.warning("Loop %s failed: %s", name, e)
                degraded.add(name)
        
        # PERSIST degraded features u DB
        if degraded:
            await _persist_degraded_features(sm, bot_id, degraded)
            app.bot_data["_degraded_features"] = degraded
            logger.warning("Bot %s DEGRADED: %s", bot_id, degraded)
        else:
            logger.info("Bot %s OK", bot_id)
        
        # Health server start - port iz config sa collision avoidance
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
    """Alociraj health port sa collision avoidance."""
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
    """Sačuvaj degraded features u bot_registry za persistence across restarts."""
    async with sm() as session:
        await session.execute(
            text('UPDATE "father".bot_registry SET degraded_features = :df WHERE bot_id = :bid'),
            {"df": list(degraded), "bid": bot_id}
        )
        await session.commit()


async def _on_shutdown(app: Application) -> None:
    """Graceful shutdown - zatvori health server."""
    runner = app.bot_data.get("_health_runner")
    if runner:
        await runner.cleanup()
    # ... existing shutdown code
```

### Config
```toml
[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8081
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]
```

### EventFlushError - Lokalni Queue (SQLite) SA ROTATION
```python
# src/bot/child/event_queue.py
import aiosqlite
import json

EVENT_QUEUE_DB = "data/event_queue_{bot_id}.db"
MAX_QUEUE_SIZE = 10000
QUEUE_WATERMARK_PCT = 80  # Alert na 80%

async def queue_event_locally(bot_id: str, event: dict):
    """Queue event locally when father unreachable. Rotating buffer."""
    db_path = EVENT_QUEUE_DB.format(bot_id=bot_id)
    async with aiosqlite.connect(db_path) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS event_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT, payload TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Check size limit - rotating buffer (drop oldest)
        cursor = await db.execute("SELECT COUNT(*) FROM event_queue")
        count = (await cursor.fetchone())[0]
        if count >= MAX_QUEUE_SIZE:
            # Drop oldest 10%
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
        
        # Alert if watermark exceeded
        if count >= MAX_QUEUE_SIZE * QUEUE_WATERMARK_PCT / 100:
            logger.warning("Event queue at %d%% capacity for %s", int(count/MAX_QUEUE_SIZE*100), bot_id)

async def flush_local_queue(bot_id: str, father_url: str):
    """Flush queued events when father available."""
    # ...
```

### Integracija sa kloniranjem
- Novi klonirani bot dobija health endpoint automatski
- Father može da monitorira child health preko `/health` na child portu
- **Veza sa Migration spec:** Prilikom migracije, child bot restartuje sa novim father URL-om → health provera potvrđuje uspešnu migraciju

---

## 5. Feature Flagovi (Sve stavke) - DEFAULT FALSE ZA SIGURNOST

```toml
[features]
phase2_pick_father_lock = false
phase2_experiment_indexes = false
phase2_exponential_backoff = false
phase2_child_degradation = false
phase2_migration = false
```

---

## 6. Config Schema Validacija (Pydantic)

```python
# src/config/phase2_config.py
from pydantic import BaseModel, Field
from typing import Literal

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

# Startup validation
def validate_phase2_config():
    from src.config import load_config
    cfg = load_config("godfather")
    FatherSelectionConfig(**cfg.get("father_selection", {}))
    BackoffConfig(**cfg.get("father", {}))
    # ...
```

---

## 7. Cross-Reference

| Ovaj Spec | Povezan Spec | Tačka Integracije |
|-----------|--------------|-------------------|
| pick_father lock | Migration | Novi father → auto-scale trigger |
| Backoff + dead father | Migration | `takeover()` koristi migracionu logiku |
| Child degradation | Migration | Health check verifikuje migraciju |
| Experiment indexes | - | Perf za father selection |

---

## 8. Rollback (Po Stavci)

| Stavka | Rollback |
|--------|----------|
| pick_father lock | `use_select_for_update=false` |
| Experiment indexes | `DROP INDEX CONCURRENTLY ix_f_experiments_*` |
| Exponential backoff | `restart_backoff_base_seconds=0` |
| Child degradation | Feature flag `phase2_child_degradation=false` |

---

## 9. Open Questions / Known Limitations (DODATO)

| # | Pitanje / Ograničenje | Rizik | Plan rešenja |
|---|----------------------|-------|--------------|
| 1 | **Godfather HA leader election** - Consul/etcd/static? Default: static single leader | Medium | Phase B: implementirati Consul lock, fallback static |
| 2 | **Child health port collision** - 8081+hash%1000 teoretski možda kolizija | Low | `_allocate_health_port()` sa socket bind proverom (implementirano) |
| 3 | **Event queue overflow** - MAX_QUEUE_SIZE=10000 pri dugom outage-u | Medium | Rotating buffer (drop oldest 10%) + watermark alert na 80% (implementirano) |
| 4 | **Alembic multi-father sync** - `sync_father_schema_migrations()` ne detaljno | Medium | Phase C: implementirati pre migracije |
| 5 | **Contract tests** - nema konkretnih primera | Low | Dodati u test plan |
| 6 | **Child config reload** - kako child vidi novi father URL? | Medium | Consul watch ili inotify na shared volume |
| 7 | **WAL retention** - 1GB dovoljno za 750 botova? | Low | Testirati u load test-u, adjustable config |

---

**Next:** Migration Spec `2026-10-04-phase2-migration-design.md`
