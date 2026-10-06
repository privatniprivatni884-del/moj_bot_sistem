# Staging Deployment Requirements - Moj Bot Sistem

## 📋 Pre-Deployment Checklist

### Server Provisioning
- [ ] **Server provisioned** (VM/cloud instance)
  - [ ] 2+ vCPU, 4GB+ RAM, 20GB+ SSD
  - [ ] Ubuntu 22.04 LTS (or compatible)
  - [ ] SSH access configured
  - [ ] Non-root user with sudo privileges

- [ ] **PostgreSQL 15+ installed**
  - [ ] `sudo apt install -y postgresql-15 postgresql-client-15`
  - [ ] Database created: `moj_bot_sistem`
  - [ ] User created: `bot` with password
  - [ ] Extensions: `uuid-ossp`, `pg_trgm` (if needed)

### Application Deployment
- [ ] **Code deployed**
  - [ ] `git clone <repo> /opt/moj_bot_sistem`
  - [ ] `cd /opt/moj_bot_sistem`
  - [ ] `python3.11 -m venv .venv`
  - [ ] `source .venv/bin/activate`
  - [ ] `pip install -e .`

- [ ] **Configuration**
  - [ ] `.env` file with secrets (BOT_MASTER_KEY, DB_PASSWORD, etc.)
  - [ ] `config/godfather.toml` - feature flags
  - [ ] `config/father.toml` - feature flags
  - [ ] `config/config.toml` - global config

### Database Migration
- [ ] **Run migrations**
  - [ ] `alembic upgrade head` (run on staging first!)
  - [ ] Verify all migrations applied: `alembic current`

### Post-Migration Verification
- [ ] **Verify indexes created** (Phase 2 Experiment Indexes)
  ```sql
  SELECT indexname, indexdef 
  FROM pg_indexes 
  WHERE schemaname = 'father' 
    AND indexname LIKE 'ix_f_experiments%'
  ORDER BY indexname;
  ```
  Expected 7 indexes on `f_experiments` + 5 FK indexes.

- [ ] **Test query performance**
  ```sql
  EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE status = 'running';
  EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE template = 'frizer' AND status = 'running';
  ```

### Service Startup
- [ ] **Start services**
  - [ ] `systemctl start godfather-bot`
  - [ ] `systemctl start father-bot@father1`
  - [ ] `systemctl start child-bot@<bot-id>` (for each child)

- [ ] **Health checks**
  - [ ] `curl http://localhost:8002/health` (Godfather)
  - [ ] `curl http://localhost:8001/health` (Father)
  - [ ] Child bot health endpoints

### Post-Deployment Monitoring (24h)
- [ ] Monitor logs: `journalctl -u godfather-bot -u father-bot@father1 -f`
- [ ] Check metrics: `father_pick_duration_seconds`, `father_capacity_warnings_total`
- [ ] Monitor error rates
- [ ] Verify health endpoints return `{"status": "ok", "db": true}`

---

## 🔄 Rollback Procedure

If issues arise:

```bash
# 1. Disable feature flag
sed -i 's/phase2_experiment_indexes = true/phase2_experiment_indexes = false/' config/godfather.toml

# 2. Restart services
systemctl restart godfather-bot father-bot@father1

# 3. Optional: Downgrade migration (if schema issues)
alembic downgrade -1
```

---

## 📋 Quick Reference Commands

```bash
# Full deployment sequence
cd /opt/moj_bot_sistem
git pull origin main
source .venv/bin/activate
alembic upgrade head
systemctl restart godfather-bot father-bot@father1

# Verify
alembic current
psql -c "SELECT indexname FROM pg_indexes WHERE schemaname = 'father' AND indexname LIKE 'ix_f_experiments%';"
curl -H "Authorization: Bearer <token>" http://localhost:8002/health
```

---

## 📋 Phase 2 Feature Flags Status (All ✅)

| Flag | File | Status |
|------|------|--------|
| `phase2_pick_father_lock` | godfather.toml | ✅ |
| `phase2_exponential_backoff` | father.toml | ✅ |
| `phase2_child_degradation` | father.toml | ✅ |
| `phase2_clone_idempotency` | godfather.toml | ✅ |
| `phase2_experiment_indexes` | godfather.toml | ✅ (awaits alembic) |
| `phase2_migration` | father.toml | ✅ |

---

## 📋 Rollback Plan

| Scenario | Action |
|----------|--------|
| Index creation hangs | `alembic downgrade -1`, disable flag |
| Query performance degrades | Disable flag, `alembic downgrade -1` |
| Migration fails | Check logs, `alembic downgrade -1`, fix, retry |
| Performance regression | Disable flag, analyze query plans |

---

**Saved:** $(date)  
**Status:** Ready for deployment when server available
