# Deployment Checklist: Phase 2 Experiment Indexes

## Pre-Deployment Verification ✅ COMPLETE

| Check | Status |
|-------|--------|
| `phase2_experiment_indexes` flag in config/godfather.toml | ✅ True |
| Alembic at HEAD (`a61f2fa09481`) | ✅ |
| Migration file ready (`a61f2fa09481_add_f_experiments_indexes.py`) | ✅ Uses `CONCURRENTLY` for PG |
| Index tests pass | ✅ 3/3 pass |
| Lifecycle/migration/config tests | ✅ 36 passed |
| Phase 1 tests (schedule_time + guidance + import) | 8/8 pass |
| Core test suite | 114/124 pass (10 pre-existing failures) |
| Contract/Chaos tests | 14/14 pass |

---

## 🚀 Deployment Steps for Staging/Production

### On Staging/Production Server:

```bash
# 1. Go to deployment directory
cd /opt/moj_bot_sistem  # or your deployment path

# 2. Pull latest code (flag already in config/godfather.toml)
git pull origin main

# 3. Activate virtualenv
source .venv/bin/activate

# 4. Run migration (PostgreSQL - runs CONCURRENTLY, non-blocking)
alembic upgrade head

# 3. Verify indexes created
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

## Post-Deployment Verification

```bash
# Verify indexes exist
psql -c "
SELECT indexname 
FROM pg_indexes 
WHERE schemaname = 'father' 
  AND indexname LIKE 'ix_f_experiments%'
ORDER BY indexname;
"

# Test query plans use indexes
psql -c "EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE status = 'running';"
psql -c "EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE template = 'frizer' AND status = 'running';"
```

---

## Rollback Procedure (if issues)

```bash
# 1. Disable feature flag
sed -i 's/phase2_experiment_indexes = true/phase2_experiment_indexes = false/' config/godfather.toml

# 2. Restart services
systemctl restart godfather-bot

# 3. Optional: Downgrade migration
alembic downgrade -1
```

---

## Post-Deployment Monitoring

Monitor for 24h:
- Query performance on `f_experiments` table
- Godfather bot logs for any migration-related errors
- Metrics: `father_pick_duration_seconds`, `father_capacity_warnings_total`

---

**Ready for deployment** ✅

Run on staging first, then production after verification.
