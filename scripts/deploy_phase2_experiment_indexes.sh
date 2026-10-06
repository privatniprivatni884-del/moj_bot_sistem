#!/bin/bash
set -euo pipefail

echo "=== Phase 2: Enabling experiment_indexes on staging ==="

# 1. Update config
echo "Updating config/godfather.toml..."
sed -i 's/phase2_experiment_indexes = false/phase2_experiment_indexes = true/' config/godfather.toml

# 2. Run alembic migration
echo "Running alembic migration..."
alembic upgrade head

# 3. Verify indexes
echo "Verifying indexes..."
psql -d "$DATABASE_URL" -c "
SELECT indexname, indexdef 
FROM pg_indexes 
WHERE schemaname = 'father' 
  AND indexname LIKE 'ix_f_experiments%'
ORDER BY indexname;
"

# 4. Test query performance
echo "Testing query performance..."
psql -d "$DATABASE_URL" -c "
EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE status = 'running';
"
psql -d "$DATABASE_URL" -c "
EXPLAIN ANALYZE SELECT * FROM father.f_experiments WHERE template = 'frizer' AND status = 'running';
"

echo "=== Done ==="
