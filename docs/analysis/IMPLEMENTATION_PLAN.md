# Detailed Implementation Plan for Critical Fixes
**moj_bot_sistem** - Priority Fixes with Detailed Implementation Plans

---

## 📋 OVERVIEW

This document provides detailed implementation plans for the 5 critical priority tasks identified in the code review. Each task includes root cause analysis, step-by-step implementation plan, code examples, and verification steps.

---

## 🔴 PRIORITY 1: Fix Circular Import (guidance/startup)

### **Root Cause Analysis**
```
src/handlers/guidance.py          → imports from src.bot.child.startup
src/bot/child/__init__.py         → imports from src.handlers.guidance  
src/bot/child/startup.py          → imports from src.handlers.guidance
```
**Cycle:** `guidance.py` → `startup.py` → `__init__.py` → `guidance.py`

### **Implementation Plan**

#### Step 1: Create Shared Module for Common Dependencies
**File:** `src/bot/child/shared.py` (NEW FILE)
```python
"""Shared dependencies to break circular imports."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.bot.child.startup import _on_startup
    from src.handlers.guidance import guidance_text_handler, _guidance_guard
    from src.handlers.fallback import fallback_handler
```

#### Step 2: Refactor `guidance.py` - Remove Direct Imports
**File:** `src/handlers/guidance.py`

**BEFORE (lines 1-30):**
```python
from src.bot.child.startup import _on_startup
from src.handlers.guidance_employee_view import (
    show_employee_appointments,
    ...
)
```

**AFTER:**
```python
from __future__ import annotations

import logging
import os

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.bot.child.ui_labels import close_markup
from src.config import load_config
from src.father.groq_client import DEFAULT_GROQ_MODEL
# REMOVED: from src.handlers.guidance_employee_view import ...
from src.models.child import (
    Employee,
    EmployeeSchedule,
    Owner,
    Service,
)
from src.models.child import BotQuestion  # ADD if needed
from src.services.guidance import is_guidance_active, resolve_role

# LAZY IMPORTS - only imported when actually used
def _get_guidance_employee_view():
    from src.handlers.guidance_employee_view import (
        show_employee_appointments,
        show_employee_profile,
        show_employee_schedule,
        show_employee_services,
    )
    return (
        show_employee_appointments,
        show_employee_profile,
        show_employee_schedule,
        show_employee_services,
    )
```

#### Step 3: Update `src/bot/child/__init__.py` - Lazy Imports
```python
# src/bot/child/__init__.py
from __future__ import annotations

import asyncio  # noqa: F401 — used by startup.py via _child.asyncio
import logging

from src.bot.child.client_views import (  # noqa: F401
    show_client_info,
    show_my_appointments_view,
    show_services,
)
from src.bot.child.handlers import (  # noqa: F401
    MENU_HANDLERS,
    SCOPE_KEY,
    _get_scope,
    _maybe_start_onboarding,
    _store_scope,
    handle_owner_submenu_callback,
    health,
    on_menu_text,
    on_start_wizard_click,
    show_owner_appointments,
    start,
)
# lazy import avoided circular; main/build_app imported on-demand if needed  # noqa: F401
from src.bot.child.startup import _REMINDER_TASKS, _on_shutdown, _on_startup  # noqa: F401
from src.config import load_config  # noqa: F401
from src.database import get_sessionmaker  # noqa: F401
from src.father.validation import is_valid_bot_id
from src.models.father import FATHER_SCHEMA, Base, BotRegistry
from src.services.backup import _schema_name, backup_schema
from src.services.bot_publisher import create_bot, publish_profile
from src.services.data_clone import copy_operational
import src.services.clone_plan as clone_plan
from src.services.data_clone import copy_operational

logger = logging.getLogger(__name__)


def _father_scoped(cfg: DatabaseConfig) -> DatabaseConfig:
    return cfg.model_copy(update={"db_schema": FATHER_SCHEMA})


# Lazy import for guidance functions to avoid circular imports
_guidance_exports = {
    "show_employee_appointments",
    "show_employee_profile",
    "show_employee_schedule",
    "show_employee_services",
}

def __getattr__(name: str):
    if name in _guidance_exports:
        from src.handlers.guidance_employee_view import (
            show_employee_appointments,
            show_employee_profile,
            show_employee_schedule,
            show_employee_services,
        )
        globals()[name] = locals()[name]
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
```

---

## 2️⃣ PARAMETERIZE ALL SQL QUERIES (4h, Critical)

### **Files to Fix:**

| File | Lines | Changes |
|------|-------|---------|
| `src/services/bot_publisher.py` | ~132, ~170 | 2 INSERTs + 1 ALTER TABLE |
| `src/bot/father.py` | ~150 | ALTER TABLE with f-string |
| `src/services/bot_publisher.py` | ~170 | ALTER TABLE with f-string |
| `src/services/migration.py` | ~80 | Raw SQL with f-strings |

### **Pattern for Parameterization:**

**BEFORE (VULNERABLE):**
```python
await session.execute(
    text(
        f'INSERT INTO "{father_schema}".bot_registry '
        "(bot_id, token_encrypted, owner_telegram_id, template, "
        "status, is_active, cross_learning_enabled, privacy_kb_propagation, "
        "privacy_schedule_mining, privacy_missing_service, cross_template_enabled, father_id) "
        "VALUES (:a, :cl, :pk, :ps, :pm, :ct, :fid)"
    ),
    {
        "b": bot_id,
        "t": encrypted,
        "o": owner_id,
        "tp": template,
        "fid": father_id,
        "a": True,      # ❌ Positional boolean
        "cl": True,
        "pk": True,
        "ps": True,
        "pm": True,
        "ct": False,
    },
)
```

**AFTER - PROPER PARAMETERIZATION:**
```python
await session.execute(
    text("""
        INSERT INTO "father".bot_registry (
            bot_id, token_encrypted, owner_telegram_id, template,
            status, is_active, cross_learning_enabled, privacy_kb_propagation,
            privacy_schedule_mining, privacy_missing_service, 
            cross_template_enabled, father_id
        ) VALUES (
            :bot_id, :token_encrypted, :owner_telegram_id, :template,
            'active', :is_active, :cross_learning_enabled, 
            :privacy_kb_propagation, :privacy_schedule_mining,
            :privacy_missing_service, :cross_template_enabled, :father_id
        )
    """),
    {
        "bot_id": bot_id,
        "token_encrypted": encrypted,
        "owner_telegram_id": owner_id,
        "template": template,
        "is_active": True,
        "cross_learning_enabled": True,
        "privacy_kb_propagation": True,
        "privacy_schedule_mining": True,
        "privacy_missing_service": True,
        "cross_template_enabled": False,
        "father_id": father_id,
    },
)
```

### **Files to Fix (Priority Order):**

| File | Lines | Changes |
|------|-------|---------|
| `src/services/bot_publisher.py` | ~132, ~170 | 2 INSERTs + 1 ALTER TABLE |
| `src/bot/father.py` | ~150 | ALTER TABLE with f-string |
| `src/services/bot_publisher.py` | ~170 | ALTER TABLE with f-string |
| `src/services/migration.py` | ~80 | Raw SQL with f-strings |

---

## 3️⃣ BOOLEAN BINDING FOR POSTGRESQL (2h, Critical)

### **Problem**
PostgreSQL requires proper boolean binding (`true`/`false`), not Python `True`/`False` as integers.

### **Current Issue (bot_publisher.py:132):**
```python
{
    "a": True,      # ❌ Becomes 1 in PG
    "cl": True,
    "pk": True,
    "ps": True,
    "pm": True,
    "ct": False,    # ❌ Becomes 0 in PG
}
```

### Fix Pattern - Use Explicit Boolean Binding:
```python
# Option 1: Use SQLAlchemy true/false
from sqlalchemy import true, false

{
    "a": true(),
    "cl": true(),
    "pk": true(),
    "ps": true(),
    "pm": true(),
    "ct": false(),
}

# OR Option 2: Explicit casting in SQL
text("""
    INSERT INTO ... VALUES (
        :val1, :val2, :val3, :val4, :val5, :val6, :val7
    )
"""),
{
    "a": True,
    "cl": True,
    # ... but in SQL: CAST(:a AS BOOLEAN)
}
```

### **Files to Fix:**
| File | Lines | Issue |
|------|-------|-------|
| `src/services/bot_publisher.py` | ~132, ~170 | Boolean params |
| `src/bot/father.py` | ~150 | ALTER TABLE with boolean |
| `src/services/migration.py` | ~80 | Migration script |

---

## 4️⃣ CIRCULAR IMPORT FIX - DETAILED STEPS (2h)

### Step-by-Step Implementation

#### Phase 1: Create Shared Module (15 min)
```bash
# Create new file
cat > src/bot/child/shared.py << 'EOF'
"""Shared dependencies to break circular imports."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.bot.child.startup import _on_startup
    from src.handlers.guidance import guidance_text_handler, _guidance_guard
    from src.handlers.fallback import fallback_handler
EOF
```

#### Step 2: Refactor `guidance.py` (30 min)
1. Remove direct imports from `src.bot.child.startup`
2. Replace with `TYPE_CHECKING` imports
3. Create `_get_guidance_employee_view()` lazy loader

#### Step 3: Update `src/bot/child/__init__.py` (10 min)
```python
# Add at end of file
_guidance_exports = {
    "show_employee_appointments",
    "show_employee_profile",
    "show_employee_schedule",
    "show_employee_services",
}

def __getattr__(name: str):
    if name in _guidance_exports:
        from src.handlers.guidance_employee_view import (
            show_employee_appointments,
            show_employee_profile,
            show_employee_schedule,
            show_employee_services,
        )
        globals()[name] = locals()[name]
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
```

#### Step 3: Update `guidance.py` imports (15 min)
```python
# Remove: from src.bot.child.startup import _on_startup
# Add:
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from src.bot.child.startup import _on_startup

def _get_guidance_employee_view():
    from src.handlers.guidance_employee_view import (
        show_employee_appointments,
        show_employee_profile,
        show_employee_schedule,
        show_employee_services,
    )
    return (
        show_employee_appointments,
        show_employee_profile,
        show_employee_schedule,
        show_employee_services,
    )
```

#### Step 5: Verification Test (5 min)
```bash
python -c "
import sys
sys.path.insert(0, 'src')
from src.handlers.guidance import guidance_text_handler
from src.bot.child.startup import _on_startup
from src.bot.child import build_app
print('✅ Circular import resolved')
"
```

---

## 5️⃣ SCHEMA DRIFT DETECTION (4h - High Priority)

### Implementation Plan

#### 1. Create Drift Detection Script
**File:** `scripts/check_schema_drift.py`
```python
#!/usr/bin/env python3
"""Schema drift detection for CI/CD pipeline."""
import asyncio
import sys
from pathlib import Path

async def check_schema_drift():
    """Compare alembic head with actual database schema."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy.ext.asyncio import create_async_engine
    from src.config import load_config
    
    cfg = load_config("config")
    engine = create_async_engine(cfg.database.url)
    
    async with engine.connect() as conn:
        context = MigrationContext.configure(conn)
        script = ScriptDirectory.from_config(Config("alembic.ini"))
        
        heads = set(script.get_heads())
        current = set(context.get_current_heads())
        
        if heads != current:
            print(f"⚠️ DRIFT DETECTED: heads={heads}, current={current}")
            return False
        print("✅ No schema drift detected")
        return True

if __name__ == "__main__":
    result = asyncio.run(check_schema_drift())
    sys.exit(0 if result else 1)
```

#### Add to CI/CD (`.github/workflows/ci.yml`):
```yaml
- name: Check Schema Drift
  run: python scripts/check_schema_drift.py
```

---

## 📋 IMPLEMENTATION CHECKLIST

### Week 1 - Critical Fixes
- [ ] **Day 1**: Fix circular import (guidance/startup) - 2h
- [ ] Parameterize all SQL queries (4h)
- [ ] Fix boolean binding for PG (2h)
- [ ] Fix circular import in guidance (2h)
- [ ] Test all fixes

### Week 2 - Schema & Config
- [ ] Add schema drift detection to CI/CD (4h)
- [ ] Extract config to env vars (4h)
- [ ] Fix boolean binding for PG (2h)
- [ ] Add father self-registration (2h)

### Week 3-4
- [ ] Add integration tests with real PostgreSQL
- [ ] Refactor large files (>400 lines)
- [ ] Add schema drift detection to CI/CD
- [ ] Load testing with 100+ bots

---

## 📋 VERIFICATION CHECKLIST

### Pre-Deployment Checklist
- [ ] Fix circular import (guidance/startup)
- [ ] Parameterize all SQL queries
- [ ] Fix boolean binding for PG
- [ ] Fix circular import in guidance
- [ ] Add schema drift detection to CI/CD
- [ ] All tests pass (124/134 core, 14 contract/chaos)
- [ ] Ruff clean on modified files

### Post-Deployment Verification
- [ ] Run `alembic upgrade head` on staging
- [ ] Verify indexes in `psql`
- [ ] Test query performance with `EXPLAIN ANALYZE`
- [ ] Monitor logs for 24h

---

## 📁 FILES TO MODIFY - QUICK REFERENCE

| File | Changes Needed |
|------|----------------|
| `src/handlers/guidance.py` | Remove circular imports, add lazy loading |
| `src/bot/child/startup.py` | Remove circular import |
| `src/bot/child/__init__.py` | Add `__getattr__` for lazy loading |
| `src/services/bot_publisher.py` | Parameterize SQL, fix boolean binding |
| `src/bot/father.py` | Fix ALTER TABLE with f-strings |
| `src/services/bot_publisher.py` | Parameterize SQL, fix boolean binding |
| `src/services/migration.py` | Fix raw SQL with f-strings |
| `src/config/__init__.py` | Fix feature flag propagation |
| `src/bot/child/__init__.py` | Add `__getattr__` for lazy loading |
| `src/handlers/guidance.py` | Remove circular imports, lazy load |
| `src/config/__init__.py` | Fix feature flag propagation |
| `src/godfather/orchestrator/lifecycle.py` | Fix spawn_father calls |

---

## 🚀 EXECUTION ORDER

```
Week 1:
  Day 1: Fix circular import (guidance/startup) - 2h
  Day 2: Parameterize all SQL queries (4h)
  Day 3: Fix boolean binding for PG (2h)
  Day 4: Fix circular import in guidance (2h)
  Day 5: Test all fixes

Week 2:
  - Add schema drift detection to CI/CD (4h)
  - Extract config to env vars (4h)
  - Fix boolean binding for PG (2h)
  - Add father self-registration (2h)

Week 3-4:
  - Add integration tests with real PostgreSQL
  - Refactor large files (>400 lines)
  - Implement schema drift detection
  - Add request validation middleware
```

---

## 📋 VERIFICATION CHECKLIST

### Pre-Deployment
- [ ] Fix circular import (guidance/startup)
- [ ] Parameterize all SQL queries
- [ ] Fix boolean binding for PostgreSQL
- [ ] Fix circular import in guidance
- [ ] Add schema drift detection to CI/CD
- [ ] All tests pass (124/134 core, 14 contract/chaos)
- [ ] Ruff clean on modified files

### Post-Deployment
- [ ] Run `alembic upgrade head` on staging
- [ ] Verify indexes created in `psql`
- [ ] Test query performance with `EXPLAIN ANALYZE`
- [ ] Monitor logs for 24h
- [ ] Update runbook with correct commands

---

*Implementation Plan v1.0 - Ready for execution*
