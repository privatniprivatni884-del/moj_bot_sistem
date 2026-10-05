# Phase 2 Integration: End-to-End Cloning Flow

**Date:** 2026-10-04  
**Status:** DRAFT - Pending Review  
**Scope:** Kako sve Phase 2 delovi rade ZAJEDNO za kloniranje at scale  
**Links:** Core Spec + Migration Spec

---

## 1. Complete Cloning Flow (Sa Phase 2)

```
USER: POST /api/clone-bot {source_bot_id, target_bot_id, template, idempotency_key}
  │
  ▼
GODFATHER: clone_bot endpoint
  │
  ├── 1. IDEMPOTENCY CHECK (NOVO)
  │     Redis/DB: GET idempotency_key → if exists, return existing result
  │
  ├── 2. VALIDATE source bot exists
  │
  ├── 3. PICK FATHER (Core Spec: Stavka 1)
  │     pick_father() → FOR UPDATE SKIP LOCKED
  │     ├── Ako ima slobodan father → vrati (id, url, schema)
  │     ├── Ako svi >80% → WARNING metrika + alert
  │     └── Ako svi 100% → vrati None
  │
  ├── 4. SPAWN FATHER (ako pick_father=None)
  │     spawn_father() → novi father schema (father_N)
  │     ├── init_schema (father_N)
  │     ├── create_all tables
  │     ├── self-registration u father_registry
  │     └── health check OK
  │
  ├── 5. BUILD CLONE PLAN
  │     clone_plan.py → build_clone_plan()
  │     ├── COPY_ORDER (30+ tabela, FK redosled)
  │     ├── FK rewrite map (bot_id, owner_id, service_id...)
  │     └── Plan token (HMAC)
  │
  ├── 6. EXECUTE DATA CLONE (SA PROGRESS)
  │     data_clone.py → copy_data_between_schemas()
  │     ├── COPY / INSERT SELECT po tabeli
  │     ├── FK rewrite u memoriji
  │     ├── Transakcija + rollback na grešku
  │     ├── Progress callback za polling endpoint
  │     └── Dry-run validacija pre execute
  │
  ├── 7. CHILD BOT SETUP
  │     ├── Generiši child TOML sa novi father.api_url
  │     ├── Register child sa father (registry_client.py)
  │     ├── Health check child /health endpoint (Core Spec: Stavka 4)
  │     └── Event queue flush (Core Spec: EventFlushError handling)
  │
  └── 8. RETURN SUCCESS
        {target_bot_id, father_id, schema, status: "cloned", clone_id}
        SET idempotency_key → result (TTL 24h)
```

---

## 2. Idempotency & Progress (NOVO)

### Idempotency Key
```python
# Clone request sa idempotency
POST /api/clone-bot
Headers: Idempotency-Key: uuid-v4-from-client

# Server:
async def clone_bot_endpoint(request):
    idempotency_key = request.headers.get("Idempotency-Key")
    if idempotency_key:
        cached = await redis.get(f"clone:{idempotency_key}")
        if cached:
            return json_response(cached, status=200)
    
    # ... execute clone ...
    
    if idempotency_key:
        await redis.setex(f"clone:{idempotency_key}", 86400, json.dumps(result))
```

### Progress Polling Endpoint
```python
# GET /api/clone-bot/{clone_id}/progress
async def clone_progress_endpoint(request):
    clone_id = request.match_info["clone_id"]
    progress = await redis.hgetall(f"clone_progress:{clone_id}")
    return json_response({
        "clone_id": clone_id,
        "phase": progress.get("phase", "unknown"),
        "tables_done": int(progress.get("tables_done", 0)),
        "total_tables": int(progress.get("total_tables", 0)),
        "current_table": progress.get("current_table"),
        "started_at": progress.get("started_at"),
        "estimated_remaining_seconds": progress.get("eta"),
    })
```

### Clone Phases (za Gauge)
```
clone_active{phase="validating"} → "picking" → "spawning" → 
"planning" → "copying" → "child_setup" → "health_check" → "done"
                    ↓
              "failed" / "cancelled" (NOVO)
```

---

## 3. Failure Scenarios & Recovery

| Scenario | Detection | Recovery |
|----------|-----------|----------|
| **pick_father race** | FOR UPDATE SKIP LOCKED sprečava | Retry sa lock_timeout |
| **Father pun (100%)** | pick_father vraća None | spawn_father() → auto-scale |
| **Data clone fail** | Transakcija rollback | Retry ili alert operator |
| **Child registration fail** | Health check `father_sync` degraded | Child radi degraded, retry registration |
| **Father crash posle clone** | Backoff + dead detection (Core: Stavka 3) | `takeover()` → `migrate_bots_between_fathers()` (Migration Spec) |
| **Migracija fail** | Migration metrics + health check | Rollback procedure (Migration Spec) |
| **Partial clone** (NOVO) | Neki tabele copied, onda fail | Compensation: DELETE copied tables, rollback |

### Compensation Transactions (NOVO)
```python
async def clone_with_compensation(...):
    completed_tables = []
    try:
        for table in plan.copy_order:
            await copy_table(table)
            completed_tables.append(table)
    except Exception as e:
        # ROLLBACK: obriši već kopirane tabele u target schema
        for table in reversed(completed_tables):
            await conn.execute(text(f'DELETE FROM "{target_schema}".{table.name} WHERE bot_id = :bid'), {"bid": bot_id})
        raise CloneFailedError(f"Failed at {table.name}: {e}") from e
```

### Dead Letter Queue (NOVO)
```python
# Failed clones → DLQ za manual review
async def clone_bot_endpoint(request):
    try:
        return await execute_clone()
    except Exception as e:
        await dlq.publish({
            "clone_request": request.json,
            "error": str(e),
            "traceback": traceback.format_exc(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        raise
```

---

## 4. Dry-Run za Clone (NOVO)

```bash
POST /api/clone-bot
Headers: X-Dry-Run: true

Response:
{
  "dry_run": true,
  "plan": {...},
  "estimated_duration_seconds": 45,
  "estimated_rows": 125000,
  "warnings": ["father_1 at 85% capacity"]
}
```

---

## 5. Cancellation Support (NOVO)

```python
# POST /api/clone-bot/{clone_id}/cancel
async def cancel_clone(clone_id):
    # 1. Cancel data_clone task
    # 2. Rollback partial tables (compensation)
    # 3. Cleanup child TOML if created
    # 4. Update clone status = "cancelled"
    pass
```

---

## 6. Metrike za End-to-End Cloning

```python
# Prometheus
clone_request_total = Counter('clone_request_total', 'result', ['template'])
clone_duration = Histogram('clone_duration_seconds', 'phase', ['template'])
clone_pick_father_duration = Histogram('clone_pick_father_duration_seconds')
clone_data_copy_duration = Histogram('clone_data_copy_duration_seconds', 'table')
clone_child_startup_duration = Histogram('clone_child_startup_duration_seconds')
clone_active = Gauge('clone_active', 'phase')
clone_queue_wait = Histogram('clone_queue_wait_seconds')  # NOVO
```

---

## 7. SLO Definicije (NOVO)

| SLO | Target | Measurement |
|-----|--------|-------------|
| **Clone success rate** | >99.5% | `clone_request_total{result="success"} / clone_request_total` |
| **Clone p99 latency** | <30s | `histogram_quantile(0.99, clone_duration)` |
| **Pick father p99** | <500ms | `histogram_quantile(0.99, clone_pick_father_duration)` |
| **Child health check p99** | <5s | `histogram_quantile(0.99, clone_child_startup_duration)` |
| **Migration success rate** | >99% | `father_migration_total{result="success"} / father_migration_total` |

---

## 8. Kapacitet Planning (Sa Phase 2)

| Metrika | Pre Phase 2 | Posle Phase 2 |
|---------|-------------|---------------|
| **Kloniranje/min** | 1-2 (serijski) | **10-15** (paralelno, lock-free) |
| **Max botova** | ~25 (1 father) | **750** (30 father × 25) |
| **Father restart downtime** | ~5s (bez backoff) | **~90s za 3 pokušaja** (sa backoff) |
| **Child dostupnost** | 99.9% (tiho gubi podatke) | **99.95%** (hard stop na kritične) |
| **Migracija botova** | Nema | **<5min/bot** (freeze → copy → verify) |

---

## 9. Config Matrix (Svi Phase 2 Fajlovi)

### config/godfather.toml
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

[features]
phase2_pick_father_lock = false
phase2_experiment_indexes = false
phase2_exponential_backoff = false
phase2_child_degradation = false
phase2_migration = false
```

### config/father.toml
```toml
[father]
restart_max_per_window = 3
restart_window_seconds = 600
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
restart_max_lifetime = 10

[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8081
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]

[features]
phase2_pick_father_lock = false
phase2_experiment_indexes = false
phase2_exponential_backoff = false
phase2_child_degradation = false
phase2_migration = false
```

### config/child.toml (per bot)
```toml
[father]
api_url = "http://127.0.0.1:8001"

[health]
port = 8081  # Dinamički: 8081 + hash(bot_id) % 1000
```

### Environment Variable Overrides (NOVO)
```bash
# Svi config ključevi mogu biti overriden env var-ima
GODFATHER__MAX_BOTS_PER_FATHER=25
GODFATHER__WARNING_UTILIZATION_PCT=80
FATHER__RESTART_BACKOFF_BASE_SECONDS=30
FATHER_HEALTH__HEALTH_PORT_BASE=8081
FEATURES__PHASE2_CHILD_DEGRADATION=true
```

---

## 10. Deployment Order (Zero-Downtime + Canary)

```
1. DEPLOY Core Spec changes (4 stavke) - CANARY 10%
   ├── pick_father lock
   ├── experiment indexes
   ├── exponential backoff
   └── child degradation + health server
   │
   ▼ Verify: 96+ tests pass, health endpoints OK, metrics normal

2. DEPLOY Migration Spec
   ├── migration.py modul
   ├── CLI tool
   └── monitoring alerts
   │
   ▼ Verify: dry-run migration works

3. INFRASTRUCTURE SCALE
   ├── Postgres Primary + Replica
   ├── Godfather #2 (passive) - Consul leader election
   ├── Father #2, #3... (auto-scaled)
   └── Load Balancer (nginx)
   │
   ▼ Verify: pick_father distributes load

4. MIGRATE EXISTING BOTS
   ├── Dry run father_1 → father_2
   ├── Execute (batched, --parallel 3)
   ├── Health verify
   └── Decommission father_1

5. FULL ROLLOUT 100%
```

### Database Migration Order
```bash
# 1. Indexes (CONCURRENTLY, no lock)
alembic upgrade head  # f_experiments indexes

# 2. Code deploy (feature flags OFF)
# 3. Feature flags ON (gradual)
# 4. Verify metrics
```

---

## 11. Runbook References

| Operacija | Core Spec | Migration Spec | Runbook |
|-----------|-----------|----------------|---------|
| Novo kloniranje | Stavka 1, 4 | - | `docs/ops/runbook.md#kloniranje` |
| Father crash | Stavka 3 | - | `docs/ops/runbook.md#father-crash` |
| Skaliranje | - | Phase C | `docs/ops/runbook.md#skaliranje` |
| Migracija botova | - | Phase D | `docs/ops/runbook.md#migracija` |
| Decommission | - | Phase E | `docs/ops/runbook.md#decommission` |

---

## 12. Testing Matrix

| Test Tip | Core Spec | Migration Spec | Integration |
|----------|-----------|----------------|-------------|
| Unit | 96+ postojeći + 4 nova | 10+ nova | - |
| Integration | pick_father concurrency | migration dry/run | full clone flow |
| Chaos | kill father during clone | kill during migration | concurrent clone+migration |
| Contract | Godfather/Father/Child API compatibility | | |

---

## 13. Version Compatibility & SemVer (NOVO)

| Komponenta | Min Ver | Max Ver | Napomena |
|------------|---------|---------|----------|
| Godfather | v2.0.0 | v2.x.x | Phase 2 baseline |
| Father | v2.0.0 | v2.x.x | Auto-register, health |
| Child Bot | v2.0.0 | v2.x.x | Health server, degradation |
| DB Schema | v2.0.0 | v2.x.x | Alembic za father_* |

### API Versioning
```python
# /api/v1/clone-bot (current)
# /api/v2/clone-bot (future breaking changes)
```

### Contract Tests
```python
# tests/contract/test_godfather_father_v2.py
async def test_clone_bot_v2_contract():
    """Godfather v2.x compatible sa Father v2.x"""
    pass
```

---

## 14. Rollback Strategy (Sve Phase 2)

```bash
# Kompletan rollback na Pre-Phase-2:
# 1. Feature flagovi OFF
phase2_pick_father_lock = false
phase2_experiment_indexes = false
phase2_exponential_backoff = false
phase2_child_degradation = false
phase2_migration = false

# 2. Drop indexes (CONCURRENTLY)
DROP INDEX CONCURRENTLY ix_f_experiments_*;

# 3. Restart servisi
systemctl restart godfather father child-bot@*

# 4. Verifikacija
pytest tests/unit/ -k "not phase2"
```

---

## 15. Success Criteria (Definition of Done)

- [ ] **pick_father:** 0 race conditions pri 50 paralelnih zahteva
- [ ] **Indexes:** `EXPLAIN ANALYZE` pokaže Index Scan na `f_experiments`
- [ ] **Backoff:** Father restart loop sprečen, takeover radi <2min
- [ ] **Child degradation:** DB down → SystemExit, Father down → degraded mode
- [ ] **Migration:** 10 botova migrirao <30min, 0 data loss, health check OK
- [ ] **Scale:** 100 botova klonirano <10min, svi healthy
- [ ] **Monitoring:** Svi alerti testirani, dashboard prikazuje metrics
- [ ] **Idempotency:** Duplicate request sa istim key-om vrati isti rezultat
- [ ] **Progress:** Polling endpoint vraća real-time status
- [ ] **SLO:** p99 clone <30s, success rate >99.5%

---

## 16. Open Questions / Known Limitations (DODATO)

| # | Pitanje / Ograničenje | Rizik | Plan rešenja |
|---|----------------------|-------|--------------|
| 1 | **Godfather HA leader election** - Consul/etcd/static? Default: static single leader | Medium | Phase B: implementirati Consul lock, fallback static |
| 2 | **Child health port collision** - 8081+hash%1000 teoretski možda kolizija | Low | `_allocate_health_port()` sa socket bind proverom (Core Spec implementirano) |
| 3 | **Event queue overflow** - MAX_QUEUE_SIZE=10000 pri dugom outage-u | Medium | Rotating buffer (drop oldest 10%) + watermark alert na 80% (Core Spec implementirano) |
| 4 | **Alembic multi-father sync** - `sync_father_schema_migrations()` ne detaljno | Medium | Phase C: implementirati pre migracije |
| 5 | **Contract tests** - nema konkretnih primera | Low | Dodati u test plan |
| 6 | **Child config reload** - kako child vidi novi father URL? | Medium | Consul watch ili inotify na shared volume |
| 7 | **WAL retention** - 1GB dovoljno za 750 botova? | Low | Testirati u load test-u, adjustable config |
| 8 | **Idempotency key storage** - Redis vs DB? | Low | Redis (TTL 24h) - implementirano |
| 9 | **Progress polling** - Redis vs DB za clone progress? | Low | Redis - implementirano |
| 10 | **DLQ storage** - gde čuvati failed clones? | Low | DB tabela `clone_dlq` + retention 30d |

---

## 17. Next Steps

1. **Review** Core Spec + Migration Spec + Integration Spec
2. **Approve** sve tri dokumenta
3. **Invoke** `writing-plans` za implementation plan
4. **Execute** po planu (subagent-driven ili inline)
