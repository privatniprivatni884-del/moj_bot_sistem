# Phase 2 Migration: Horizontal Scaling & Bot/Data Takeover

**Date:** 2026-10-04  
**Status:** DRAFT - Pending Review  
**Scope:** Complete migration strategy od single-server (WSL2) → multi-server production  
**Depends on:** Core Robustness Spec (`2026-10-04-phase2-core-robustness-design.md`)  
**Provides:** Infrastructure za kloniranje at scale + zero-data-loss takeover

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
   │  #1     │             │  #2     │             │  #3     │  schema: father_1, father_2...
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

## 2. Migracija Child Šema (Sve 30+ Tabela)

### 2.1 Koristeći Postojeću `data_clone.py` Infrastrukturu

```python
# src/services/migration.py - NOVI MODUL
from src.services.data_clone import copy_data_between_schemas
from src.services.clone_plan import build_clone_plan, ClonePlan

async def migrate_child_schema(
    db_cfg: DatabaseConfig,
    source_schema: str,
    target_schema: str,
    bot_id: str,
    dry_run: bool = False,
) -> dict:
    """
    Migrira CELOKUPNU child šemu (sve tabele) sa source na target.
    Koristi clone_plan.py za FK redosled + data_clone.py za COPY.
    """
    # 1. Izgradi plan (ist onaj za kloniranje)
    plan = await build_clone_plan(
        db_cfg=db_cfg,
        source_schema=source_schema,
        target_schema=target_schema,
        bot_id=bot_id,
    )
    
    if dry_run:
        return {"plan": plan, "tables": len(plan.copy_order), "dry_run": True}
    
    # 2. Izvrši kopiranje sa transakcijom
    async with get_engine(db_cfg).begin() as conn:
        result = await copy_data_between_schemas(
            conn=conn,
            plan=plan,
            source_schema=source_schema,
            target_schema=target_schema,
        )
    
    return {"migrated_tables": result.tables, "rows": result.row_counts}
```

### 2.2 Tabele za Migraciju (Iz `clone_plan.py` COPY_ORDER)

| Grupa | Tabele | Redosled (FK) |
|-------|--------|---------------|
| **Core** | `bot_registry`, `clients`, `services`, `employees` | 1-4 |
| **Appointments** | `appointments`, `recurring_rules`, `schedule_overrides` | 5-7 |
| **History/Events** | `client_history`, `bot_events`, `bot_questions`, `bot_answers` | 8-11 |
| **Business** | `promotions`, `employee_services`, `service_categories` | 12-14 |
| **Analytics** | `monthly_reports`, `daily_reports`, `feature_requests` | 15-17 |
| **AI/ML** | `ai_insights`, `ai_decisions`, `ai_cost_logs` | 18-20 |
| **AB Test** | `f_experiments*`, `f_cohort*`, `f_bandit*`, `f_golden_set*` | 21+ |

---

## 3. Bot/Data Takeover Procedure

### 3.1 Kompletna Procedura (`migrate_bots_between_fathers`)

```python
# src/godfather/orchestrator/migration.py
async def migrate_bots_between_fathers(
    db_cfg: DatabaseConfig,
    source_father_id: str,
    target_father_id: str,
    bot_ids: list[str] | None = None,  # None = svi
    dry_run: bool = False,
    freeze_appointments: bool = True,
) -> dict:
    """
    KOMPLETNA migracija botova između fathera:
    1. Freeze appointments (opciono)
    2. Migrira child šeme (sve tabele)
    3. Ažurira father_registry counts
    4. Ažurira child TOML config (father.api_url)
    5. Restart child boti (sa novim father URL)
    6. Health check verifikacija
    7. Unfreeze appointments
    """
    sm = database.get_sessionmaker(db_cfg)
    results = {"migrated": [], "failed": [], "steps": {}}
    
    async with sm() as session:
        # Validacija
        src = await _get_father_row(session, source_father_id)
        tgt = await _get_father_row(session, target_father_id)
        if not src or not tgt:
            raise ValueError("Father not found")
        
        src_schema = _safe_schema(src.schema_name or "father")
        tgt_schema = _safe_schema(tgt.schema_name or "father")
        tgt_url = _api_url(tgt)
        
        # Botovi za migraciju
        if bot_ids is None:
            bot_rows = await session.execute(
                text(f'SELECT bot_id FROM "{src_schema}".bot_registry WHERE is_active = true')
            )
            bot_ids = [r.bot_id for r in bot_rows.fetchall()]
        
        results["steps"]["total_bots"] = len(bot_ids)
        
        # 1. FREEZE appointments (sprečava nove bookings u toku migracije)
        if freeze_appointments:
            await _freeze_appointments(db_cfg, src_schema, bot_ids)
            results["steps"]["frozen"] = True
        
        # 2. MIGRIRAJ SVE child šeme
        for bot_id in bot_ids:
            try:
                # Koristi data_clone.py infrastrukturu
                migration_result = await migrate_child_schema(
                    db_cfg, src_schema, tgt_schema, bot_id, dry_run=dry_run
                )
                
                if not dry_run:
                    # Ažuriraj bot_registry u target schema
                    await _update_bot_registry_father(session, tgt_schema, bot_id, target_father_id)
                    
                    # Ažuriraj child TOML
                    update_child_father_url(bot_id, tgt_url, Path("conf"))
                
                results["migrated"].append({"bot_id": bot_id, "tables": migration_result})
                
            except Exception as e:
                logger.error("Migration failed for %s: %s", bot_id, e)
                results["failed"].append({"bot_id": bot_id, "error": str(e)})
        
        # 3. Ažuriraj father_registry counts
        if not dry_run and results["migrated"]:
            src.child_bot_count = max(0, (src.child_bot_count or 0) - len(results["migrated"]))
            tgt.child_bot_count = (tgt.child_bot_count or 0) + len(results["migrated"])
            src.status = "draining" if src.child_bot_count == 0 else "active"
            src.is_active = src.child_bot_count > 0
            await session.commit()
        
        results["steps"]["registry_updated"] = not dry_run
    
    # 4. RESTART child boti (van transakcije)
    if not dry_run:
        await _restart_migrated_bots(results["migrated"])
        results["steps"]["bots_restarted"] = True
        
        # 5. HEALTH CHECK verifikacija
        await _verify_migration_health(results["migrated"])
        results["steps"]["health_verified"] = True
        
        # 6. UNFREEZE appointments
        if freeze_appointments:
            await _unfreeze_appointments(db_cfg, tgt_schema, [m["bot_id"] for m in results["migrated"]])
            results["steps"]["unfrozen"] = True
    
    return results
```

### 3.2 Freeze/Unfreeze Appointments

```python
async def _freeze_appointments(db_cfg, schema, bot_ids):
    """Postavi appointments na 'frozen' - ne dopušta nove bookings."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        for bot_id in bot_ids:
            await session.execute(
                text(f'''
                    UPDATE "{schema}".appointments
                    SET status = 'frozen', frozen_at = NOW()
                    WHERE status IN ('pending', 'confirmed') AND bot_id = :bot_id
                '''),
                {"bot_id": bot_id}
            )
        await session.commit()

async def _unfreeze_appointments(db_cfg, schema, bot_ids):
    """Vrati appointments u aktivno stanje."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        for bot_id in bot_ids:
            await session.execute(
                text(f'''
                    UPDATE "{schema}".appointments
                    SET status = 'confirmed', frozen_at = NULL
                    WHERE status = 'frozen' AND bot_id = :bot_id
                '''),
                {"bot_id": bot_id}
            )
        await session.commit()
```

---

## 4. CLI za Operatore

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
    
    args = parser.parse_args()
    
    db_cfg = load_db_config("godfather")
    
    if args.verify_only:
        result = await verify_migration_health(db_cfg, args.target, args.bots)
    else:
        result = await migrate_bots_between_fathers(
            db_cfg=db_cfg,
            source_father_id=args.source,
            target_father_id=args.target,
            bot_ids=args.bots,
            dry_run=args.dry_run,
            freeze_appointments=not args.no_freeze,
        )
    
    print(json.dumps(result, indent=2, default=str))
```

### Koriscenje
```bash
# Dry run
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --dry-run

# Execute
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --execute

# Samo health check posle migracije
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
# Primary: wal_level=replica, max_wal_senders=10
# Replica: hot_standby=on, primary_conninfo='host=primary port=5432'

# 4. Shared Config
mv config/*.toml /opt/moj_bot_sistem/config/
# Update systemd: EnvironmentFile=/opt/moj_bot_sistem/config/father.toml
```

### Phase B: Godfather HA (Active-Passive)
```bash
# 1. Deploy Godfather #2 (passive)
systemctl enable --now godfather@passive

# 2. Leader Election (Consul/etcd ili static)
# Godfather #1 = leader, #2 = standby

# 3. Health check
curl https://gf1.domain/health && curl https://gf2.domain/health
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
# Proveri da l je pao na father_2
```

### Phase D: Migracija Postojećih Botova
```bash
# 1. Dry run
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --dry-run

# 2. Execute (može po grupi botova)
python -m src.godfather.orchestrator.cli_migrate --source father_1 --target father_2 --execute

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
| **Max botova ukupno** | 750 | 30 × 25 |
| **Migracija/bot** | ~30-60s | zavisi od data size |
| **Paralelne migracije** | 3-5 | Postgres connection limit |
| **Freeze window** | <5min po botu | Appointments frozen |

---

## 7. Rollback Procedure

```bash
# Ako migracija provalja:
# 1. Stop affected child bots
systemctl stop child-bot@<bot_id>

# 2. Restore bot_registry iz backup
# 3. Restore child TOML configs
# 4. Restart child bots
systemctl start child-bot@<bot_id>

# 5. Cleanup target father
UPDATE godfather.father_registry 
SET child_bot_count = child_bot_count - N 
WHERE father_id = 'father_2';
```

---

## 8. Monitoring & Alerting (Migracija)

```yaml
# Prometheus alerts
- alert: FatherMigrationInProgress
  expr: father_migration_bots{phase="migrating"} > 0
  for: 1m
  labels:
    severity: info
  annotations:
    summary: "Migration in progress: {{ $value }} bots"

- alert: FatherMigrationStuck
  expr: father_migration_bots{phase="migrating"} > 0
  for: 30m
  labels:
    severity: critical
  annotations:
    summary: "Migration stuck >30min"

- alert: FatherMigrationFailed
  expr: increase(father_migration_total{result="failed"}[5m]) > 0
  labels:
    severity: critical
```

---

## 9. Integracija sa Core Spec

| Core Stavka | Kako Koristi Migration |
|-------------|------------------------|
| **pick_father lock** | Novi father se odmah pojavljuje u selection poolu |
| **Exponential backoff** | `takeover()` poziva `migrate_bots_between_fathers()` |
| **Child degradation** | Health endpoint `/health` verifikuje uspešnu migraciju |
| **Experiment indexes** | Migriraju se zajedno sa f_experiments tabelama |

---

## 10. Test Strategy

```bash
# Unit
pytest tests/unit/test_migration_plan.py
pytest tests/unit/test_migration_freeze.py

# Integration
pytest tests/integration/test_father_migration.py -v

# Chaos
pytest tests/chaos/test_migration_failure.py -v
pytest tests/chaos/test_concurrent_migration.py -v
```

---

## 11. Open Questions

1. **Service Discovery:** Consul vs etcd vs static config za child bots?
2. **DNS Cutover:** TTL za child bot father_url promenu?
3. **Schema Drift:** Ako source ima migracije koje target nema?
4. **Partial Migration:** Rollback samo neuspešnih botova?

---

**Depends on Core Spec:** `2026-10-04-phase2-core-robustness-design.md`  
**Next:** Implementation plan preko `writing-plans` skill
