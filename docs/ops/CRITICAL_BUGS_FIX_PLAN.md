# Critical Bugs Fix Plan - Pre-Deployment

## 🔴 Critical Bugs Analysis & Fix Plan

### **DGR-43: Boolean Parameters Fail on PostgreSQL** 🔴 CRITICAL
**File**: `src/services/bot_publisher.py:132`
**Issue**: Boolean values (True/False) passed as positional parameters fail on PostgreSQL
**Root Cause**: SQLite accepts integer 1/0 for BOOLEAN, PostgreSQL requires proper boolean binding

**Fix Location**: `src/services/bot_publisher.py:132`
```python
# CURRENT (line 132):
VALUES (:a, :cl, :pk, :ps, :pm, :ct, ...)

# FIX: Use named parameters with proper boolean binding
VALUES (:cross_learning, :privacy_kb, :privacy_schedule, 
        :privacy_missing, :privacy_cross, :cross_template, ...)
```

**Files to Fix**:
1. `src/services/bot_publisher.py` - line 132 (create_bot function)

---

### **DGR-44: spawn_father Wrong Args** 🔴 CRITICAL
**Files**: 
- `src/services/bot_publisher.py:106`
- `src/godfather/orchestrator/lifecycle.py:71, 130`

**Problem**: `spawn_father(db_cfg)` called with 1 arg, but signature requires 4 args:
```python
async def spawn_father(db_cfg, father_id: str, schema_name: str, port: int = None)
```

**Call Sites to Fix**:
1. `src/services/bot_publisher.py:106` - `await spawn_father(db_cfg)`
2. `src/godfather/orchestrator/lifecycle.py:71` - `await spawn_father(db_cfg)`
3. `src/godfather/orchestrator/lifecycle.py:130` - `await spawn_father(db_cfg)`

**Fix Options**:
1. Pass all required args at call sites
2. Or modify `spawn_father` to derive missing args from `db_cfg`

---

### DGR-47: start_owner_wizard Callback Crash 🔴 CRITICAL
**File**: `src/handlers/guidance_owner.py:34`
**Problem**: `update.message` is None on CallbackQuery
**Fix**: Use `update.effective_message` instead of `update.message`

---

### DGR-44: TypeError Not Caught in bot_publisher.py 🟡
**File**: `src/services/bot_publisher.py:106`
**Problem**: `except OrchestratorError` doesn't catch `TypeError` from wrong args
**Fix**: Add `TypeError` to except clause

---

### DGR-45: Father Self-Registration 🟡
**File**: `src/bot/father.py` - `_on_startup` method
**Problem**: Father never registers itself in `father_registry`
**Fix**: Add `_register_self` method and call in `_on_startup`

---

## 📋 IMPLEMENTATION ORDER

### Phase 1: Critical Runtime Bugs (Must Fix First)
1. **DGR-43**: Fix boolean params in `bot_publisher.py:132`
2. **DGR-47**: Fix `start_owner_wizard` callback crash
3. **DGR-44**: Fix `spawn_father` call signatures (3 locations)
4. **DGR-44**: Add `TypeError` to exception handling

### Phase 2: Stability Improvements
5. **DGR-45**: Father self-registration at startup
6. **DGR-48**: Fix docs (run command)
6. **DGR-49**: Fix docs run command

---

## 📋 DETAILED IMPLEMENTATION STEPS

### Step 1: DGR-43 - Fix Boolean Parameters (bot_publisher.py)
**File**: `src/services/bot_publisher.py`
**Line**: ~132
**Change**: Replace positional boolean literals with named boolean parameters

### Step 2: DGR-47 - Fix start_owner_wizard Callback
**File**: `src/handlers/guidance_owner.py`
**Change**: Use `update.effective_message` instead of `update.message`

### Step 3: DGR-44 - Fix spawn_father Calls (3 locations)
**Files**: 
- `src/services/bot_publisher.py:106`
- `src/godfather/orchestrator/lifecycle.py:71`
- `src/godfather/orchestrator/lifecycle.py:130`

### Step 4: Add TypeError Handling
**File**: `src/services/bot_publisher.py:106`
**Change**: `except (OrchestratorError, TypeError):`

### Step 5: Father Self-Registration
**File**: `src/bot/father.py`
**Add**: `_register_self` method + call in `_on_startup`

### Step 6: Run Tests & Verify
```bash
pytest tests/unit/test_bot_child_main.py -v --no-cov -k "schedule_time or guidance or import_pattern"
pytest tests/unit/test_lifecycle.py tests/unit/test_migration.py -v
```

### Step 6: Deploy Migration
```bash
alembic upgrade head
# Verify indexes
psql -c "SELECT indexname FROM pg_indexes WHERE schemaname='father' AND indexname LIKE 'ix_f_experiments%';"
```

---

## 📋 TESTING CHECKLIST

- [ ] DGR-43: Boolean params work on PostgreSQL
- [ ] DGR-44: spawn_father calls work correctly (3 locations)
- [ ] DGR-47: start_owner_wizard works for both message and callback
- [ ] DGR-44: TypeError caught and handled gracefully
- [ ] DGR-45: Father registers itself on startup
- [ ] All Phase 1 tests pass (8/8)
- [ ] All Phase 2 tests pass (124 core + 14 contract/chaos)
- [ ] Migration `a61f2fa09481` applies cleanly
- [ ] Indexes created and query performance verified

---

## 🚀 DEPLOYMENT ORDER

1. **Fix critical bugs** (Steps 1-5 above)
2. **Run full test suite** - ensure 124+ tests pass
3. **Deploy to staging** with `alembic upgrade head`
3. **Verify indexes** created with `CONCURRENTLY`
4. **Monitor** for 24h

---

## 📝 NOTES
- All 6 Phase 2 feature flags already enabled in config
- Migration `a61f2fa09481` ready (uses CONCURRENTLY for PG)
- Phase 1 tasks 1, 3, 4 complete - only Task 2 (guidance) was blocked by circular import, now fixed
- 10 pre-existing test failures unrelated to our changes
