# Phase 2 Migration: Horizontal Scaling & Bot/Data Takeover

**Date:** 2026-10-04  
**Status:** DRAFT - Pending Review  
**Scope:** Complete migration strategy od single-server (WSL2) → multi-server production  
**Depends on:** Core Robustness Spec (`2026-10-04-phase2-core-robustness-design.md`)  
**Integrates with:** Integration Spec (`2026-10-04-phase2-integration-design.md`)

---

## 1. Arhitektura Ciljnog Stanja

```
                    ┌─────────────────────────┐
                    │   LOAD BALANCER (nginx) │
                    │    godfather.domain     │
                    └───────────┬─────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
   ┌─────────┐             ┌─────────┐             ┌─────────┐
   │Godfather│             │Godfather│             │Godfather│  (active-passive HA)
   │   #1    │             │   #2    │             │   #3    │
   └────┬────┘             └────┬────┘             └────┬────┘
        │                       │                       │
        └───────────────────────┼───────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
   ┌─────────┐             ┌─────────┐             ┌─────────┐
   │ Father  │             │ Father  │             │ Father  │  (auto-scaled)
   │  #1     │             │  #2     │             │  #3     │  schema: father_1, father_2, father_3
   └────┬────┘             └────┬────┘             └────┬────┘
        │                       │                       │
        └───────────────────────┼───────────────────────┘
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
             ┌───────────┐             ┌───────────┐
             │ Postgres  │             │ Postgres  │  (Primary + Replica)
             │ Primary   │◄────────────│ Replica   │  (streaming replication)
             └───────────┘             └───────────┘
```

---

## 2. Migracija Child Šema (Sve 30+ Tabela) - Koristi Postojeću Infrastrukturu

### 2.1 `data_clone.py` + `clone_plan.py` Reuse

```python
# src/services/migration.py - NOVI MODUL
from src.services.data_clone import copy_data_between_schemas
from src.services.clone_plan import build_clone_plan

async def migrate_child_schema(
    db_cfg: DatabaseConfig,
    source_schema: str,
    target_schema: str,
    bot_id: str,
    dry_run: bool = False,
) -> dict:
    """
    Migrira CELOKUPNU child šemu koristeći istu infrastrukturu kao kloniranje.
    source_schema = father_X (npr. father_1)
    target_schema = father_Y (npr. father_2)
    """
    # build_clone_plan očekuje source bot u source_schema - to je tacno slucaj migracije
    plan = await build_clone_plan(
        db_cfg=db_cfg,
        source_schema=source_schema,
        target_schema=target_schema,
        bot_id=bot_id,
    )
    
    if dry_run:
        return {"plan": plan, "tables": len(plan.copy_order), "dry_run": True}
    
    # Progress callback za duge migracije
    progress = {"tables_done": 0, "total": len(plan.copy_order), "current": None}
    
    async def progress_callback(table_name: str, rows_copied: int):
        progress["tables_done"] += 1
        progress["current"] = table_name
        logger.info("Migration progress: %s (%d/%d)", table_name, progress["tables_done"], progress["total"])
    
    async with get_engine(db_cfg).begin() as conn:
        result = await copy_data_between_schemas(
            conn=conn,
            plan=plan,
            source_schema=source_schema,
            target_schema=target_schema,
            progress_callback=progress_callback,
        )
    
    return {"migrated_tables": result.tables, "rows": result.row_counts, "progress": progress}
```

### 2.2 COPY_ORDER (Iz `clone_plan.py` - FK Redosled)

| Grupa | Tabele | Redosled |
|-------|--------|----------|
| **Core** | `bot_registry`, `clients`, `services`, `employees` | 1-4 |
| **Appointments** | `appointments`, `recurring_rules`, `schedule_overrides` | 5-7 |
| **History/Events** | `client_history`, `bot_events`, `bot_questions`, `bot_answers` | 8-11 |
| **Business** | `promotions`, `employee_services`, `service_categories` | 12-14 |
| **Analytics** | `monthly_reports`, `daily_reports`, `feature_requests` | 15-17 |
| **AI/ML** | `ai_insights`, `ai_decisions`, `ai_cost_logs` | 18-20 |
| **AB Test** | `f_experiments*`, `f_cohort*`, `f_bandit*`, `f_golden_set*` | 21+ |

### 2.3 Large Tables: COPY vs INSERT SELECT

```python
# data_clone.py - optimizacija za velike tabele
async def copy_data_between_schemas(..., progress_callback=None):
    for table in plan.copy_order:
        if table.estimated_rows > 10000:
            # COPY for large tables (faster)
            await _copy_via_copy_command(conn, table, source_schema, target_schema)
        else:
            # INSERT SELECT for small tables
            await _insert_select(conn, table, source_schema, target_schema)
        
        if progress_callback:
            await progress_callback(table.name, table.row_count)
```

---

## 3. Bot/Data Takeover Procedure

### 3.1 Kompletna `migrate_bots_between_fathers`

```python
# src/godfather/orchestrator/migration.py
async def migrate_bots_between_fathers(
    db_cfg: DatabaseConfig,
    source_father_id: str,
    target_father_id: str,
    bot_ids: list[str] | None = None,
    dry_run: bool = False,
    freeze_appointments: bool = True,
    parallel: int = 1,  # NOVO: paralelne migracije
) -> dict:
    """
    KOMPLETNA migracija:
    1. Freeze appointments (sa timeout)
    2. Migrira child šeme (sve tabele via data_clone.py) - PARALELNO
    3. Ažurira father_registry counts
    4. Ažurira child TOML config (father.api_url)
    5. Restart child boti (graceful drain)
    6. Health check verifikacija (Core Spec: child /health endpoint)
    7. Unfreeze appointments
    """
    sm = database.get_sessionmaker(db_cfg)
    results = {"migrated": [], "failed": [], "steps": {}, "started_at": datetime.now(timezone.utc)}
    
    async with sm() as session:
        src = await _get_father_row(session, source_father_id)
        tgt = await _get_father_row(session, target_father_id)
        if not src or not tgt:
            raise ValueError("Father not found")
        
        src_schema = _safe_schema(src.schema_name or "father")
        tgt_schema = _safe_schema(tgt.schema_name or "father")
        tgt_url = _api_url(tgt)
        
        if bot_ids is None:
            bot_rows = await session.execute(
                text(f'SELECT bot_id FROM "{src_schema}".bot_registry WHERE is_active = true')
            )
            bot_ids = [r.bot_id for r in bot_rows.fetchall()]
        
        results["steps"]["total_bots"] = len(bot_ids)
        
        # 1. FREEZE appointments SA TIMEOUT
        if freeze_appointments:
            await _freeze_appointments(db_cfg, src_schema, bot_ids, timeout_minutes=10)
            results["steps"]["frozen"] = True
        
        # 2. MIGRIRAJ PARALELNO (semaphore za limit)
        semaphore = asyncio.Semaphore(parallel)
        
        async def migrate_one(bot_id: str):
            async with semaphore:
                try:
                    migration_result = await migrate_child_schema(
                        db_cfg, src_schema, tgt_schema, bot_id, dry_run=dry_run
                    )
                    
                    if not dry_run:
                        await _update_bot_registry_father(db_cfg, tgt_schema, bot_id, target_father_id)
                        update_child_father_url(bot_id, tgt_url, Path("conf"))
                    
                    return {"bot_id": bot_id, "success": True, "details": migration_result}
                except Exception as e:
                    logger.error("Migration failed for %s: %s", bot_id, e)
                    return {"bot_id": bot_id, "success": False, "error": str(e)}
        
        # Execute parallel
        tasks = [migrate_one(bid) for bid in bot_ids]
        migration_results = await asyncio.gather(*tasks)
        
        for r in migration_results:
            if r["success"]:
                results["migrated"].append(r)
            else:
                results["failed"].append(r)
        
        # 3. Ažuriraj father_registry counts
        if not dry_run and results["migrated"]:
            async with sm() as session:
                src_row = await _get_father_row(session, source_father_id)
                tgt_row = await _get_father_row(session, target_father_id)
                src_row.child_bot_count = max(0, (src_row.child_bot_count or 0) - len(results["migrated"]))
                tgt_row.child_bot_count = (tgt_row.child_bot_count or 0) + len(results["migrated"])
                src_row.status = "draining" if src_row.child_bot_count == 0 else "active"
                src_row.is_active = src_row.child_bot_count > 0
                await session.commit()
        
        results["steps"]["registry_updated"] = not dry_run
    
    # 4. RESTART child boti (GRACEFUL DRAIN)
    if not dry_run:
        await _graceful_restart_bots(results["migrated"])
        results["steps"]["bots_restarted"] = True
        
        # 5. HEALTH CHECK verifikacija
        await _verify_migration_health(results["migrated"])
        results["steps"]["health_verified"] = True
        
        # 6. UNFREEZE appointments
        if freeze_appointments:
            await _unfreeze_appointments(db_cfg, tgt_schema, [m["bot_id"] for m in results["migrated"]])
            results["steps"]["unfrozen"] = True
    
    results["completed_at"] = datetime.now(timezone.utc)
    results["duration_seconds"] = (results["completed_at"] - results["started_at"]).total_seconds()
    
    return results
```

### 3.2 Freeze/Unfreeze Appointments SA TIMEOUT

```python
async def _freeze_appointments(db_cfg, schema, bot_ids, timeout_minutes: int = 10):
    """Postavi appointments na 'frozen' - ne dopušta nove bookings. Sa timeout za sigurnost."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        for bot_id in bot_ids:
            await session.execute(
                text(f'''
                    UPDATE "{schema}".appointments
                    SET status = 'frozen', frozen_at = NOW(), freeze_expires_at = NOW() + INTERVAL '{timeout_minutes} minutes'
                    WHERE status IN ('pending', 'confirmed', 'in_progress') AND bot_id = :bot_id
                '''),
                {"bot_id": bot_id}
            )
        await session.commit()
    
    # Schedule auto-unfreeze ako migracija provalja (background task)
    asyncio.create_task(_auto_unfreeze_after_timeout(db_cfg, schema, bot_ids, timeout_minutes))

async def _auto_unfreeze_after_timeout(db_cfg, schema, bot_ids, timeout_minutes):
    await asyncio.sleep(timeout_minutes * 60)
    try:
        await _unfreeze_appointments(db_cfg, schema, bot_ids)
        logger.warning("AUTO-UNFREEZE executed for %s after %d min", bot_ids, timeout_minutes)
    except Exception as e:
        logger.error("Auto-unfreeze failed: %s", e)

async def _unfreeze_appointments(db_cfg, schema, bot_ids):
    """Vrati appointments u aktivno stanje."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        for bot_id in bot_ids:
            await session.execute(
                text(f'''
                    UPDATE "{schema}".appointments
                    SET status = 'confirmed', frozen_at = NULL, freeze_expires_at = NULL
                    WHERE status = 'frozen' AND bot_id = :bot_id
                '''),
                {"bot_id": bot_id}
            )
        await session.commit()
```

---

## 4. CLI za Operatore (SA RESUME/PARALLEL)

```python
# src/godfather/orchestrator/cli_migrate.py
import argparse

async def main():
    parser = argparse.ArgumentParser(description="Father Bot Migration Tool")
    parser.add_argument("--source", required=True, help="Source father_id")
    parser.add_argument("--target", required=True, help="Target father_id")
    parser.add_argument("--bots", nargs="+", help="Specific bot_ids (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="Plan only")
    parser.add_argument("--no-freeze", action="store_true", help="Skip appointment freeze")
    parser.add_argument("--verify-only", action="store_true", help="Only health check")
    parser.add_argument("--parallel", type=int, default=3, help="Parallel migrations (default: 3)")
    parser.add_argument("--resume", action="store_true", help="Resume failed partial migration")
    parser.add_argument("--force", action="store_true", help="Override safety checks")
    
    args = parser.parse_args()
    
    db_cfg = load_db_config("godfather")
    
    if args.verify_only:
        result = await verify_migration_health(db_cfg, args.target, args.bots)
    elif args.resume:
        result = await resume_migration(db_cfg, args.source, args.target)
    else:
        result = await migrate_bots_between_fathers(
            db_cfg=db_cfg,
            source_father_id=args.source,
            target_father_id=args.target,
            bot_ids=args.bots,
            dry_run=args.dry_run,
            freeze_appointments=not args.no_freeze,
            parallel=args.parallel,
        )
    
    print(json.dumps(result, indent=2, default=str))

async def resume_migration(db_cfg, source, target):
    """Resume failed migration - re-run only failed bots."""
    # Read previous migration state from DB/log
    # Re-run only failed bot_ids
    pass
```

### Koriscenje
```bash
# Dry run
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --dry-run

# Execute sa paralelnim migracijama
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --execute --parallel 5

# Resume neuspešnih
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --resume

# Samo health check
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --verify-only
```

---

## 5. Faze Migracije (Zero-Downtime)

### Phase A: Preparation (Live)
```bash
# 1. Backup
scripts/backup.sh --full

# 2. Provision infra
# - 2x Godfather servers (HA)
# - 2x Father servers (initial)
# - Postgres Primary + Replica
# - Shared config volume /opt/moj_bot_sistem/config/

# 3. Postgres Replication
# Primary: wal_level=replica, max_wal_senders=10, wal_keep_size=1GB
# Replica: hot_standby=on, primary_conninfo='host=primary port=5432'
# Monitoring: pg_stat_replication, replication lag alert

# 4. Shared Config
mv config/*.toml /opt/moj_bot_sistem/config/
# Update systemd: EnvironmentFile=/opt/moj_bot_sistem/config/father.toml
```

### Phase B: Godfather HA (Active-Passive) - SA LEADER ELECTION

```bash
# 1. Consul/etcd setup za leader election
# docker run -d consul:latest agent -server -bootstrap-expect=1
# ili etcd cluster

# 2. Godfather instances register u Consul
# health check: /health endpoint

# 3. Leader election
# Godfather #1 = leader (acquires lock)
# Godfather #2 = standby (watches lock)

# 4. Config sync
# Consul KV store za shared config
# Ili shared volume + inotify reload
```

### Phase C: Father Horizontal Scaling
```bash
# 1. Deploy Father #2
# - Nova šema: father_2
# - Port: 8002
systemctl enable --now child-bot@father2

# 2. Verifikacija pick_father
python -m src.godfather.orchestrator.cli_pick_father --test

# 3. Test kloniranje
create_bot.sh --template frizer --owner-id 123 --token $TOKEN

# 4. AUTO-SCALE DOWN (NOVO)
# Kada utilization < 30% > 1h, signal za scale-down
```

### Phase D: Migracija Postojećih Botova
```bash
# 1. Dry run
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --dry-run

# 2. Execute (batched, parallel)
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --execute --parallel 3

# 3. Verifikacija
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --verify-only
```

### Phase E: Decommission
```bash
# Kad father_1 nema više botova
UPDATE godfather.father_registry SET status='decommissioned', is_active=false WHERE father_id='father_1';
systemctl stop child-bot@father1
```

---

## 6. Kapacitet i Performanse

| Metrika | Vrednost | Napomena |
|---------|----------|----------|
| **Max botova/father** | 25 (config) | `max_bots_per_father` |
| **Max fathera** | 30 (portovi 8001-8030) | RAM limit ~8GB |
| **Max botova ukupno** | 750 (30 × 25) | |
| **Migracija/bot** | ~30-60s | zavisi od data size |
| **Paralelne migracije** | 3-5 (config `--parallel`) | Postgres connection limit |
| **Freeze window** | <5min po botu | Sa auto-unfreeze timeout 10min |

---

## 7. Monitoring & Alerting (Migracija)

```yaml
- alert: FatherMigrationInProgress
  expr: father_migration_bots{phase="migrating"} > 0
  for: 1m
  labels: {severity: info}

- alert: FatherMigrationStuck
  expr: father_migration_bots{phase="migrating"} > 0
  for: 30m
  labels: {severity: critical}

- alert: FatherMigrationFailed
  expr: increase(father_migration_total{result="failed"}[5m]) > 0
  labels: {severity: critical}

- alert: FatherMigrationPartialFailure
  expr: father_migration_failed_bots > 0
  labels: {severity: warning}
```

### Metrike
```python
father_migration_total = Counter('father_migration_total', 'status', ['source', 'target', 'result'])
father_migration_duration = Histogram('father_migration_duration_seconds', 'source', 'target')
father_migration_bots = Gauge('father_migration_bots', 'phase', ['source', 'target', 'phase'])
father_migration_failed_bots = Gauge('father_migration_failed_bots', 'source', 'target')
```

---

## 8. Integracija sa Core Spec

| Core Stavka | Kako Koristi Migration |
|-------------|------------------------|
| **pick_father lock** | Novi father se odmah pojavljuje u selection poolu |
| **Exponential backoff** | `takeover()` poziva `migrate_bots_between_fathers()` |
| **Child degradation** | Health endpoint `/health` verifikuje uspešnu migraciju |
| **Experiment indexes** | Migriraju se zajedno sa f_experiments tabelama |

---

## 9. Rollback Procedure (KOMPLETAN - SVE TABELE)

```python
async def rollback_migration(db_cfg, source_father_id, target_father_id, migrated_bot_ids):
    """Puni rollback sve tabele, ne samo bot_registry."""
    for bot_id in migrated_bot_ids:
        # 1. Stop child bot
        await _stop_child_bot(bot_id)
        
        # 2. Restore ALL tables from backup (point-in-time recovery)
        await _restore_child_schema_from_backup(db_cfg, bot_id)
        
        # 3. Restore child TOML config
        await _restore_child_toml(bot_id)
        
        # 4. Restart child bot
        await _start_child_bot(bot_id)
    
    # 5. Cleanup target father counts
    await _decrement_father_count(db_cfg, target_father_id, len(migrated_bot_ids))
```

```bash
# Automated rollback trigger
# Ako > 2 bota failnu u istoj migraciji → auto-rollback
```

---

## 10. Service Discovery za Child Bots

```python
# Child bots pronađu novi father preko:
# 1. Consul service discovery (preporučeno)
# 2. DNS SRV records (_father._tcp.domain)
# 3. Config reload (inotify na shared volume)

async def update_child_father_discovery(bot_id: str, new_father_url: str):
    """Update child's father reference via Consul."""
    # consul.kv.put(f"bots/{bot_id}/father_url", new_father_url)
    pass
```

---

## 11. Schema Drift Handling

```python
async def sync_father_schema_migrations(db_cfg, source_schema, target_schema):
    """Sync Alembic migrations from source to target father schema."""
    # 1. Get applied migrations from source
    # 2. Apply missing to target
    # 3. Verify schema parity
    pass
```

---

## 12. Test Strategy

```bash
# Unit
pytest tests/unit/test_migration_plan.py
pytest tests/unit/test_migration_freeze.py

# Integration
pytest tests/integration/test_father_migration.py -v

# Chaos
pytest tests/chaos/test_migration_failure.py -v
pytest tests/chaos/test_concurrent_migration.py -v
pytest tests/chaos/test_migration_rollback.py -v
```

---

## 13. Open Questions / Known Limitations (DODATO)

| # | Pitanje / Ograničenje | Rizik | Plan rešenja |
|---|----------------------|-------|--------------|
| 1 | **Service Discovery:** Consul vs etcd vs static config? Default: Consul | Medium | Phase B: implementirati Consul, fallback static |
| 2 | **DNS Cutover:** TTL 60s za child bot father_url promenu | Low | Consul watch + inotify reload |
| 3 | **Schema Drift:** Source ima migracije koje target nema | Medium | `sync_father_schema_migrations()` pre migracije |
| 4 | **Partial Migration:** Rollback samo neuspešnih botova | Medium | `--resume` flag re-runs samo failed |
| 5 | **WAL retention:** 1GB dovoljno za 750 botova? | Low | Testirati u load test-u, adjustable config |
| 6 | **Alembic multi-father:** sync migracija između father šema | Medium | Implementirati u Phase C |

---

## 14. Config Additions (DODATO)

```toml
# config/godfather.toml - dodatak
[migration]
parallel_default = 3
freeze_timeout_minutes = 10
auto_rollback_threshold = 2  # failed bots trigger rollback
progress_callback_interval_seconds = 5
```

---

**Depends on:** Core Spec `2026-10-04-phase2-core-robustness-design.md`  
**Integrates with:** Integration Spec `2026-10-04-phase2-integration-design.md`  
**Next:** Implementation plan via `writing-plans`
