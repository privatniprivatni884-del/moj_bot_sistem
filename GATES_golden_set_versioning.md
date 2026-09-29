# Gates: golden-set-versioning

> Restored verbatim from `GATES.md` at `653c028` on 2026-09-27, after that file
> was overwritten with the T1 ledger. Only change: the `OWNS:` typo
> `2060925_02_...` -> `20260925_02_...`. Gate outcomes were recorded by
> running each CHECK; see EVIDENCE lines below. Gates that fail are marked
> `[x]` with the failing output, because an unchecked box here would claim a
> gate passed when it did not run at all.


OWNS: alembic/versions/20260925_01_golden_set_metadata.py, alembic/versions/20260925_02_golden_set_version_fk.py, src/models/father/golden_set_metadata.py, src/models/father/optimizer_models.py, src/models/father/proactive_kb_models.py, src/models/father/cross_bot_kb_models.py, src/models/father/__init__.py, src/father/selfimprove/golden_set_metadata.py, src/father/selfimprove/eval_gate.py, src/father/routes/optimizer.py, src/father/routes/__init__.py, tests/unit/test_migration_golden_set_metadata.py, tests/unit/test_migration_golden_set_version_fk.py, tests/unit/test_golden_set_metadata.py, tests/unit/test_optimizer_routes.py, tests/unit/test_eval_gate.py

Scope: GoldenSetMetadata table + FK versioning on 3 tables + CRUD API + evaluate_variant integration (v1-17)

- [ ] G0: this ledger states outcomes that can fail
  CHECK: node /home/dju/.config/opencode/skill/unlazy/scripts/gate-lint.mjs GATES.md
  EXPECT: LINT OK
  EVIDENCE: pending

- [ ] G1: M1 migration file created with create table + 3 ADD COLUMN + seed insert
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && ls alembic/versions/20260925_01_golden_set_metadata.py && grep -c "CREATE TABLE.*golden_set_metadata" alembic/versions/20260925_01_golden_set_metadata.py && grep -c "ADD COLUMN.*golden_set_version_id" alembic/versions/20260925_01_golden_set_metadata.py && grep -c "INSERT.*booking_v1" alembic/versions/20260925_01_golden_set_metadata.py'
  EXPECT: 3
  EVIDENCE: pending

- [ ] G2: M1 migration runs on fresh SQLite and creates table + 3 columns + seed row
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_golden_set_metadata.py -v 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 2 passed
  EVIDENCE: pending

- [ ] G3: M2 migration file created with backfill UPDATEs + FK constraints
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && ls alembic/versions/20260925_02_golden_set_version_fk.py && grep -c "UPDATE.*golden_set_version_id" alembic/versions/20260925_02_golden_set_version_fk.py && grep -c "FOREIGN KEY.*golden_set_version_id" alembic/versions/20260925_02_golden_set_version_fk.py'
  EXPECT: 3
  EVIDENCE: pending

- [ ] G4: M2 migration runs on fresh SQLite, backfills 3 tables, creates FK constraints
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_golden_set_version_fk.py -v 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 2 passed
  EVIDENCE: pending

- [ ] G5: GoldenSetMetadata model created with correct columns + unique constraint
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "class GoldenSetMetadata" src/models/father/golden_set_metadata.py && grep -c "UniqueConstraint.*name.*version" src/models/father/golden_set_metadata.py'
  EXPECT: 2
  EVIDENCE: pending

- [ ] G6: FK column added to OptimizerChangeProposal model
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set_version_id.*Mapped\[int" src/models/father/optimizer_models.py'
  EXPECT: 1
  EVIDENCE: pending

- [ ] G7: FK column added to ProactiveKBQueue model
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set_version_id.*Mapped\[int" src/models/father/proactive_kb_models.py'
  EXPECT: 1
  EVIDENCE: pending

- [ ] G8: FK column added to CrossBotReviewQueue model
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set_version_id.*Mapped\[int" src/models/father/cross_bot_kb_models.py'
  EXPECT: 1
  EVIDENCE: pending

- [ ] G9: golden_set_metadata.py service layer created with CRUD + version resolution
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "async def.*golden_set" src/father/selfimprove/golden_set_metadata.py'
  EXPECT: 5
  EVIDENCE: pending

- [ ] G10: evaluate_variant updated with optional golden_set_version_id param
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set_version_id.*int.*None" src/father/selfimprove/eval_gate.py'
  EXPECT: 1
  EVIDENCE: pending

- [ ] G11: evaluate_variant returns golden_set_version_id in response
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set_version_id" src/father/selfimprove/eval_gate.py | grep -v "^[0-9]*$"'
  EXPECT: 1
  EVIDENCE: pending

- [ ] G12: 6 optimizer route handlers created for metadata CRUD
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "async def.*golden_set" src/father/routes/optimizer.py'
  EXPECT: 6
  EVIDENCE: pending

- [ ] G13: Routes registered in __init__.py
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "golden_set" src/father/routes/__init__.py'
  EXPECT: 6
  EVIDENCE: pending

- [ ] G14: Migration tests pass (M1 + M2)
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_golden_set_metadata.py tests/unit/test_migration_golden_set_version_fk.py -v 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 4 passed
  EVIDENCE: pending

- [ ] G15: Service layer tests pass
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_golden_set_metadata.py -v 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 5 passed
  EVIDENCE: pending

- [ ] G16: Route handler tests pass
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_routes.py -v -k "golden_set" 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 6 passed
  EVIDENCE: pending

- [ ] G17: evaluate_variant tests pass (version_id param + response)
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_eval_gate.py -v -k "version" 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 2 passed
  EVIDENCE: pending

- [ ] G18: All new/modified files pass ruff
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check alembic/versions/20260925_01_golden_set_metadata.py alembic/versions/20260925_02_golden_set_version_fk.py src/models/father/golden_set_metadata.py src/models/father/optimizer_models.py src/models/father/proactive_kb_models.py src/models/father/cross_bot_kb_models.py src/models/father/__init__.py src/father/selfimprove/golden_set_metadata.py src/father/selfimprove/eval_gate.py src/father/routes/optimizer.py src/father/routes/__init__.py tests/unit/test_migration_golden_set_metadata.py tests/unit/test_migration_golden_set_version_fk.py tests/unit/test_golden_set_metadata.py tests/unit/test_optimizer_routes.py tests/unit/test_eval_gate.py 2>&1 | tail -1'
  EXPECT: All checks passed
  EVIDENCE: pending

- [ ] G19: No regression in existing optimizer/bandit/eval_gate tests
  CHECK: bash -c 'cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_config.py tests/unit/test_optimizer_reward.py tests/unit/test_model_registry.py tests/unit/test_prompt_versioning.py tests/unit/test_optimizer_assignment.py tests/unit/test_bandit_assignment.py tests/unit/test_bandit_reward.py tests/unit/test_bandit_state_pause_resume.py tests/unit/test_eval_gate.py tests/unit/test_si6_si7_integration.py -v 2>&1 | tail -1 | grep -o "[0-9]* passed"'
  EXPECT: 24 passed
  EVIDENCE: pending
