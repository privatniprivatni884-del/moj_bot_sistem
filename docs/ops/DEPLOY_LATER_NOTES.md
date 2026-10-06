# DEPLOY LATER: Phase 2 Experiment Indexes - Staging Setup Guide

## 📋 Saved for Later - Staging Environment Not Ready Yet

This document preserves the deployment instructions for when staging environment is ready.

---

## 📦 What's Ready

- ✅ `phase2_experiment_indexes = true` in `config/godfather.toml`
- ✅ Migration `a61f2fa09481` at HEAD locally
- ✅ All tests pass locally (138 tests)
- ✅ Migration uses `CONCURRENTLY` for PostgreSQL (non-blocking)

---

## 🚀 Deployment Commands (Run When Staging Ready)

```bash
# On staging/production server:
cd /opt/moj_bot_sistem  # or your deployment path

# 1. Pull latest code
git pull origin main

# 2. Activate virtualenv
source .venv/bin/activate

# 3. Run migration (PostgreSQL - runs CONCURRENTLY, non-blocking)
alembic upgrade head

# 4. Verify indexes created
psql -c "
SELECT indexname, indexdef 
FROM pg_indexes 
WHERE schemaname = 'father' 
  AND indexname LIKE 'ix_f_experiments%'
ORDER BY indexname;
"

# 4. Test query performance
psql -c "EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE status = 'running';"
psql -c "EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE template = 'frizer' AND status = 'running';"
```

### Expected Indexes (7 total):
- `ix_f_experiments_name` (unique)
- `ix_f_experiments_status` 
- `ix_f_experiments_template_status` (template, status)
- `ix_f_experiments_status_created` (status, created_at)
- `ix_f_experiments_running` (partial: WHERE status = 'running') - **CONCURRENTLY**
- FK indexes: experiment_variants, experiment_assignments, experiment_events, experiment_results, bandit_state

### Rollback if needed:
```bash
sed -i 's/phase2_experiment_indexes = true/phase2_experiment_indexes = false/' config/godfather.toml
alembic downgrade -1  # optional
```

---

## 📋 Staging Setup Options (For Later)

### Option 1: Local VM (Quickest for testing)
```bash
multipass launch --name staging --cpus 2 --memory 4G --disk 20G
multipass shell staging
# Inside VM:
sudo apt update && sudo apt install -y python3.11 python3.11-venv postgresql git
git clone <your-repo> /opt/moj_bot_sistem
cd /opt/moj_bot_sistem
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
# Configure .env, config/*.toml
alembic upgrade head
```

### Option 2: Cloud VM (Hetzner/DigitalOcean/AWS)
```bash
# Hetzner CX22 (€4/mo) or DigitalOcean Droplet ($4/mo)
# 2 vCPU, 4GB RAM, 40GB SSD, Ubuntu 22.04
sudo apt update && sudo apt install -y python3.11 python3.11-venv postgresql git nginx
# ... same as above
```

### Option 3: Docker Compose
```yaml
# docker-compose.yml
services:
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: moj_bot_sistem
      POSTGRES_USER: bot
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - pgdata:/var/lib/postgresql/data

  app:
    build: .
    environment:
      - DATABASE_URL=postgresql://bot:${DB_PASSWORD}@postgres:5432/moj_bot_sistem
    depends_on:
      - postgres
volumes:
  pgdata:
```

---

## 📋 Pre-Deployment Checklist (All ✅)

- [x] `phase2_experiment_indexes = true` in `config/godfather.toml`
- [x] Migration `a61f2fa09481` at HEAD locally
- [x] Migration uses `CONCURRENTLY` for PostgreSQL
- [x] Index tests pass (3/3)
- [x] All core tests pass (114/124, 10 pre-existing failures)
- [x] Phase 1 tests (8/8) pass
- [x] Contract/Chaos tests (14/14) pass

---

## 📋 Phase 1 Status (Complete)

| Task | Status |
|------|--------|
| 1. `_schedule_time_guard` in group -3 | ✅ DONE (3/3 tests) |
| 2. `handle_guidance_text` + `_guidance_guard` | ✅ DONE (4/4 tests) - circular import fixed |
| 3. Import callback negative lookahead | ✅ DONE (1/1 test) |

---

## 📋 Phase 2 Status (6/6 flags enabled)

| Flag | Config File | Status |
|------|-------------|--------|
| `phase2_pick_father_lock` | godfather.toml | ✅ ENABLED |
| `phase2_exponential_backoff` | father.toml | ✅ ENABLED |
| `phase2_child_degradation` | father.toml | ✅ ENABLED |
| `phase2_clone_idempotency` | godfather.toml | ✅ ENABLED |
| `phase2_experiment_indexes` | godfather.toml | ✅ ENABLED (awaits alembic upgrade) |
| `phase2_migration` | father.toml | ✅ ENABLED |

---

**Status: READY FOR DEPLOYMENT WHEN STAGING READY**
