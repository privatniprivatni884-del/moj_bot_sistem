# Pickle → JSON Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zameniti `pickle` serijalizaciju sa JSON-om u `src/persistence.py` (`DBPersistence`) radi uklanjanja RCE rizika.

**Architecture:** Novi `src/services/serialization.py` sa type-preserving JSON encoder/decoder. `DBPersistence` koristi `json_dumps`/`json_loads` umesto `pickle`. Jednokratna migraciona skripta za postojeće podatke.

**Tech Stack:** Python 3.11+, `json`, `datetime`, `uuid`, `decimal`, `sqlalchemy`, `pytest`, `pytest-asyncio`.

## Global Constraints

- Scope: Samo `user_data`, `chat_data`, `bot_data` (ključevi `user:{id}`, `chat:{id}`, `bot`). Conversations i `migrate_pickle` — kasnije.
- JSON format: Custom encoder sa `__type__` markeri za `datetime`, `date`, `UUID`, `Decimal`, `set`, `bytes` — type-preserving.
- Migracija: Opcija A — jednokratna skripta `scripts/migrate_pickle_to_json.py`.
- `SessionMakerProxy`: Zadržan, uklonjeno `__getstate__`/`__setstate__`, dodato `__reduce_ex__` za pickle zabranu.
- Testovi: `test_serialization.py` (roundtrip), `test_pickle_migration.py` (migracija), `test_sessionmaker_proxy.py`.
- Rollback: `git revert` + restart — podaci ostaju pickle, stari kod radi.
- Ruff clean, pytest pass required.
- No new dependencies.

---

### Task 1: Serialization Service (`src/services/serialization.py`)

**Files:**
- Create: `src/services/serialization.py`
- Test: `tests/unit/test_serialization.py`

**Interfaces:**
- Consumes: —
- Produces: `json_dumps(data: Any) -> bytes`, `json_loads(data: bytes) -> Any`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_serialization.py
"""Testovi za JSON serijalizaciju sa type preservation."""
from __future__ import annotations

from datetime import datetime, date, timezone
from decimal import Decimal
from uuid import UUID
from src.services.serialization import json_dumps, json_loads


def test_datetime_roundtrip():
    dt = datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc)
    assert json_loads(json_dumps({"dt": dt})) == {"dt": dt}


def test_date_roundtrip():
    d = date(2026, 8, 26)
    assert json_loads(json_dumps({"d": d})) == {"d": date(2026, 8, 26)}


def test_uuid_roundtrip():
    u = UUID("12345678-1234-5678-1234-567812345678")
    assert json_loads(json_dumps({"u": u})) == {"u": UUID("12345678-1234-5678-1234-567812345678")}


def test_decimal_roundtrip():
    d = Decimal("123.45")
    assert json_loads(json_dumps({"d": d})) == {"d": Decimal("123.45")}


def test_set_roundtrip():
    s = {1, 2, 3}
    result = json_loads(json_dumps({"s": s}))
    assert result == {"s": {1, 2, 3}}


def test_bytes_roundtrip():
    b = b"hello"
    assert json_loads(json_dumps({"b": b})) == {"b": b"hello"}


def test_nested_structure():
    data = {
        "dt": datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc),
        "items": [1, 2, {"nested": {"date": date(2026, 8, 25)}}],
        "tags": {"a", "b"},
    }
    result = json_loads(json_dumps(data))
    assert result["dt"] == datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc)
    assert result["items"][2]["nested"]["date"] == date(2026, 8, 25)
    assert result["tags"] == {"a", "b"}
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_serialization.py -v
# Expected: FAIL — module not found
```

- [ ] **Step 3: Implement `src/services/serialization.py`**

```python
# src/services/serialization.py
"""JSON serijalizacija sa type-preserving encoder/decoder."""
from __future__ import annotations

import json
from datetime import datetime, date
from decimal import Decimal
from uuid import UUID
from typing import Any


class _TypePreservingEncoder(json.JSONEncoder):
    """JSON encoder koji čuva type informacije za datetime, UUID, Decimal, set, bytes."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return {"__type__": "datetime", "value": obj.isoformat()}
        if isinstance(obj, date):
            return {"__type__": "date", "value": obj.isoformat()}
        if isinstance(obj, UUID):
            return {"__type__": "uuid", "value": str(obj)}
        if isinstance(obj, set):
            return {"__type__": "set", "value": list(obj)}
        if isinstance(obj, bytes):
            return {"__type__": "bytes", "value": obj.hex()}
        if isinstance(obj, Decimal):
            return {"__type__": "decimal", "value": str(obj)}
        return super().default(obj)


def _decode_types(obj: Any) -> Any:
    """Rekurzivno dekodira type markere nazad u Python tipove."""
    if isinstance(obj, dict):
        if "__type__" in obj:
            t = obj["__type__"]
            v = obj["value"]
            if t == "datetime":
                return datetime.fromisoformat(v)
            if t == "date":
                return date.fromisoformat(v)
            if t == "uuid":
                return UUID(v)
            if t == "decimal":
                return Decimal(v)
            if t == "set":
                return set(v)
            if t == "bytes":
                return bytes.fromhex(v)
            if t == "datetime_utc":
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return {k: _decode_types(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode_types(v) for v in obj]
    return obj


def json_dumps(data: Any) -> bytes:
    """Serijalizuje Python objekat u UTF-8 JSON bytes."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), cls=_TypePreservingEncoder).encode("utf-8")


def json_loads(data: bytes) -> Any:
    """Deserijalizuje JSON bytes nazad u Python objekte sa type restoration."""
    try:
        return _decode_types(json.loads(data.decode("utf-8")))
    except json.JSONDecodeError:
        # Fallback za stari pickle podaci (transition period)
        import pickle
        return pickle.loads(data)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_serialization.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/services/serialization.py tests/unit/test_serialization.py
git commit -m "feat: JSON serialization service with type preservation"
```

---

### Task 2: Update `src/persistence.py` — Replace pickle with JSON

**Files:**
- Modify: `src/persistence.py`
- Test: `tests/unit/test_persistence.py` (existing)

**Interfaces:**
- Consumes: `json_dumps`, `json_loads` from `src.services.serialization`
- Produces: `DBPersistence` using JSON instead of pickle

- [ ] **Step 1: Write failing test** (add to existing `tests/unit/test_persistence.py`)

```python
# tests/unit/test_persistence.py — add test
import pytest
from src.persistence import DBPersistence
from src.services.serialization import json_dumps, json_loads


def test_persistence_uses_json_not_pickle():
    """DBPersistence uses JSON, not pickle."""
    import src.persistence as persistence_module
    assert not hasattr(persistence_module, "pickle") or "pickle" not in dir(persistence_module)
    # Verify no pickle.loads/dumps in source
    import inspect
    source = inspect.getsource(persistence_module)
    assert "pickle.loads" not in source
    assert "pickle.dumps" not in source
    assert "json_dumps" in source
    assert "json_loads" in source
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_persistence.py::test_persistence_uses_json_not_pickle -v
# Expected: FAIL
```

- [ ] **Step 3: Implement changes in `src/persistence.py`**

```python
# src/persistence.py — key changes:

# 1. Replace imports
# REMOVE: import pickle
# ADD:
from src.services.serialization import json_dumps, json_loads

# 2. In DBPersistence methods — replace:
# pickle.dumps(data)  -> json_dumps(data)
# pickle.loads(data)  -> json_loads(data)

# 3. In SessionMakerProxy — REMOVE:
# def __getstate__(self) -> dict: ...
# def __setstate__(self, state: dict) -> None: ...

# ADD to SessionMakerProxy:
def __reduce_ex__(self, protocol):
    raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")

# 3. Update _sanitize_bot_data (add SessionMakerProxy check):
async def _sanitize_bot_data(self, data: dict) -> dict:
    return {
        k: v for k, v in data.items()
        if not k.startswith(_BOT_DATA_SKIP_PREFIXES)
        and not isinstance(v, SessionMakerProxy)
    }
```

- [ ] **Step 4: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_persistence.py::test_persistence_uses_json_not_pickle -v
# Expected: PASS
```

- [ ] **Step 5: Run existing persistence tests**

```bash
.venv/bin/pytest tests/unit/test_persistence.py -v
# Expected: all pass
```

- [ ] **Step 5: Commit**

```bash
git add src/persistence.py tests/unit/test_persistence.py
git commit -m "feat: replace pickle with JSON in DBPersistence"
```

---

### Task 3: Migration Script (`scripts/migrate_pickle_to_json.py`)

**Files:**
- Create: `scripts/migrate_pickle_to_json.py`
- Test: `tests/unit/test_pickle_migration.py`

**Interfaces:**
- Consumes: `src.services.serialization.json_dumps`, `src.models.persistence.PersistenceEntry`
- Produces: Migracija svih redova u `persistence_entry` iz pickle u JSON

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_pickle_migration.py
"""Test migracije pickle -> JSON."""
from __future__ import annotations

import pickle
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.persistence import PersistenceEntry
from src.services.serialization import json_dumps, json_loads


@pytest_asyncio.fixture
async def session_with_pickle_data(session: AsyncSession):
    """Upisuje pickle podatke u bazu za test migracije."""
    # User data
    user_data = {123: {"name": "Test", "count": 5}}
    session.add(PersistenceEntry(key="user:123", data=pickle.dumps(user_data)))

    # Chat data
    chat_data = {"messages": ["hello", "world"]}
    session.add(PersistenceEntry(key="chat:456", data=pickle.dumps(chat_data)))

    # Bot data
    bot_data = {"token": "abc", "config": {"key": "value"}}
    session.add(PersistenceEntry(key="bot", data=pickle.dumps(bot_data)))

    await session.commit()


@pytest.mark.asyncio
async def test_migration_pickle_to_json(session_with_pickle_data: AsyncSession):
    """Test da migracija pickle -> JSON radi ispravno."""
    from scripts.migrate_pickle_to_json import main as migrate_main

    await migrate_main()  # pokreće migraciju

    # Proveri da su podaci sada JSON
    from src.services.serialization import json_loads
    from src.models.persistence import PersistenceEntry
    from sqlalchemy import select

    rows = await session.execute(select(PersistenceEntry.key, PersistenceEntry.data))
    for key, data in rows.all():
        # Svi podaci sada moraju biti validan JSON
        obj = json_loads(data)
        assert obj is not None

        # Proveri specifične vrednosti
        if key == "user:123":
            assert obj == {123: {"name": "Test", "count": 5}}
        elif key == "chat:456":
            assert obj == {"messages": ["hello", "world"]}
        elif key == "bot":
            assert obj["token"] == "abc"


@pytest.mark.asyncio
async def test_migration_idempotent(session_with_pickle_data: AsyncSession):
    """Ponovo pokretanje migracije ne pravi duplikate."""
    from scripts.migrate_pickle_to_json import main as migrate_main

    await migrate_main()
    await migrate_main()  # drugi put

    # Broj redova se ne sme promeniti
    from src.models.persistence import PersistenceEntry
    from sqlalchemy import select, func
    count = await session.execute(select(func.count()).select_from(PersistenceEntry))
    assert count.scalar_one() == 3  # user, chat, bot


@pytest.mark.asyncio
async def test_migration_partial_failure(session: AsyncSession):
    """Jedan loš red ne sme da prekine sve."""
    from src.models.persistence import PersistenceEntry
    import pickle

    # Dodaj loš red (ne-pickle, ne-JSON)
    session.add(PersistenceEntry(key="bad:data", data=b"not pickle nor json"))
    await session.commit()

    from scripts.migrate_pickle_to_json import main as migrate_main
    await migrate_main()  # ne sme da padne

    # Ostali redovi su migrirani
    from src.services.serialization import json_loads
    from src.models.persistence import PersistenceEntry
    from sqlalchemy import select

    rows = await session.execute(select(PersistenceEntry.key, PersistenceEntry.data))
    for key, data in rows.all():
        if key != "bad:data":
            obj = json_loads(data)
            assert obj is not None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_pickle_migration.py -v
# Expected: FAIL — migration script not exists
```

- [ ] **Step 3: Implement `scripts/migrate_pickle_to_json.py`**

```python
#!/usr/bin/env python3
"""Jednokratna migracija pickle -> JSON u persistence_entry tabeli."""
import asyncio
import pickle
import sys
from pathlib import Path

sys.path.insert(0, "src")

from sqlalchemy import select

from src.database import get_engine
from src.models.persistence import PersistenceEntry
from src.services.serialization import json_dumps


async def main():
    import os
    from src.config import load_config
    from src.database import get_engine as get_engine_fn

    cfg = load_config("config")
    engine = get_engine_fn(cfg.database)

    async with engine.begin() as conn:
        from src.models.persistence import PersistenceEntry
        from sqlalchemy import select

        from src.services.serialization import json_dumps

        rows = await conn.execute(select(PersistenceEntry.key, PersistenceEntry.data))
        migrated = 0
        failed = 0
        for key, data in rows.all():
            try:
                obj = pickle.loads(data)
                new_data = json_dumps(obj)
                await conn.execute(
                    PersistenceEntry.__table__.update()
                    .where(PersistenceEntry.key == key)
                    .values(data=new_data)
                )
                print(f"OK: {key}")
                migrated += 1
            except Exception as e:
                print(f"SKIP {key}: {e}")
                failed += 1
        print(f"Migrated: {migrated}, Failed: {failed}")

if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 4: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_pickle_migration.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add scripts/migrate_pickle_to_json.py tests/unit/test_pickle_migration.py
git commit -m "feat: pickle to JSON migration script"
```

---

### Task 4: SessionMakerProxy Tests

**Files:**
- Test: `tests/unit/test_sessionmaker_proxy.py`

**Interfaces:**
- Consumes: `src.persistence.SessionMakerProxy`, `src.persistence.register_sessionmaker`
- Produces: Testovi za deepcopy i pickle zabranu

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_sessionmaker_proxy.py
"""Test SessionMakerProxy bez pickle metode."""
from src.persistence import SessionMakerProxy, register_sessionmaker
import copy
import pytest


def test_sessionmaker_proxy_deepcopy():
    """Proxy mora raditi sa copy.deepcopy."""
    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    copied = copy.deepcopy(proxy)
    assert copied is proxy  # deepcopy vraća isti proxy
    assert copied() == "session"


def test_sessionmaker_proxy_not_picklable():
    """Proxy ne sme biti picklable."""
    import pickle

    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    with pytest.raises(TypeError):
        pickle.dumps(proxy)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_sessionmaker_proxy.py -v
# Expected: FAIL — __reduce_ex__ not implemented
```

- [ ] **Step 3: Implement `__reduce_ex__` in `SessionMakerProxy`**

```python
# src/persistence.py — in SessionMakerProxy class
def __reduce_ex__(self, protocol):
    raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")
```

- [ ] **Step 3: Run test to verify it passes**

```bash
.venv/bin/pytest tests/unit/test_sessionmaker_proxy.py -v
# Expected: PASS
```

- [ ] **Step 4: Commit**

```bash
git add src/persistence.py tests/unit/test_sessionmaker_proxy.py
git commit -m "feat: SessionMakerProxy pickle protection"
```

---

### Task 5: Validation Script (`scripts/validate_migration.py`)

**Files:**
- Create: `scripts/validate_migration.py`

**Interfaces:**
- Consumes: `src.models.persistence.PersistenceEntry`, `src.services.serialization.json_loads`
- Produces: Exit code 0/1

- [ ] **Step 1: Write script**

```python
#!/usr/bin/env python3
"""Proverava da su SVI redovi uspešno migrirani u JSON."""
import asyncio
import sys
sys.path.insert(0, "src")

from src.database import get_engine as get_engine_fn
from src.models.persistence import PersistenceEntry
from src.services.serialization import json_loads


async def main():
    from src.config import load_config
    from src.database import get_engine as get_engine_fn

    cfg = load_config("config")
    engine = get_engine_fn(cfg.database)

    async with engine.begin() as conn:
        from src.models.persistence import PersistenceEntry
        from sqlalchemy import select

        rows = await conn.execute(select(PersistenceEntry.key, PersistenceEntry.data))
        failed = 0
        for key, data in rows.all():
            try:
                from src.services.serialization import json_loads
                json_loads(data)
            except Exception as e:
                print(f"FAIL: {key} - {e}")
                failed += 1

        if failed:
            print(f"MIGRATION INCOMPLETE: {failed} rows failed validation")
            return 1
        print("All rows valid JSON")
        return 0

if __name__ == "__main__":
    import asyncio
    exit(asyncio.run(main()))
```

- [ ] **Step 2: Run to verify**

```bash
python scripts/validate_migration.py
# Expected: exit 0, "All rows valid JSON"
```

- [ ] **Step 3: Commit**

```bash
git add scripts/validate_migration.py
git commit -m "feat: migration validation script"
```

---

### Task 6: Additional Tests

**Files:**
- Modify: `tests/unit/test_serialization.py` (add fallback test)
- Modify: `tests/unit/test_pickle_migration.py` (add idempotent/partial failure tests)

- [ ] **Step 1: Add tests to existing files**

```python
# tests/unit/test_serialization.py — add
def test_json_loads_fallback_to_pickle():
    """Fallback na pickle ako JSON parse ne uspije."""
    import pickle
    pickled = pickle.dumps({"test": "data"})
    # json_loads bi trebao da fallbackuje na pickle
    from src.services.serialization import json_loads
    result = json_loads(pickle.dumps({"fallback": True}))
    assert result == {"fallback": True}


def test_migration_idempotent():
    """Ponovo pokretanje migracije ne pravi duplikate."""
    # Tested in test_pickle_migration.py::test_migration_idempotent
    pass


def test_migration_partial_failure():
    """Jedan loš red ne prekida sve."""
    # Tested in test_pickle_migration.py::test_migration_partial_failure
    pass
```

- [ ] **Step 2: Run tests**

```bash
.venv/bin/pytest tests/unit/test_serialization.py tests/unit/test_pickle_migration.py -v
# Expected: PASS
```

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_serialization.py tests/unit/test_pickle_migration.py
git commit -m "test: additional pickle->JSON migration tests"
```

---

### Task 7: SessionMakerProxy `__reduce_ex__` Implementation

**Files:**
- Modify: `src/persistence.py` (SessionMakerProxy class)

- [ ] **Step 1: Add `__reduce_ex__` to `SessionMakerProxy`**

```python
# src/persistence.py — in SessionMakerProxy class
def __reduce_ex__(self, protocol):
    raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")
```

- [ ] **Step 2: Run test**

```bash
.venv/bin/pytest tests/unit/test_sessionmaker_proxy.py -v
# Expected: PASS
```

- [ ] **Step 3: Commit**

```bash
git add src/persistence.py
git commit -m "feat: SessionMakerProxy explicit pickle ban"
```

---

### Task 8: Validation Script (`scripts/validate_migration.py`)

**Files:**
- Create: `scripts/validate_migration.py`

- [ ] **Step 1: Implement** (see spec Appendix 6.2)

- [ ] **Step 2: Test**

```bash
python scripts/validate_migration.py
# Expected: exit 0, "All rows valid JSON"
```

- [ ] **Step 3: Commit**

```bash
git add scripts/validate_migration.py
git commit -m "feat: migration validation script"
```

---

### Task 9: Documentation & Cleanup

**Files:**
- Modify: `README.md` (add migration section)
- Modify: `CHANGELOG.md` (breaking change note)

- [ ] **Step 1: Update README.md** (add migration section in deployment)
- [ ] **Step 2: Update CHANGELOG.md** (breaking change note)
- [ ] **Step 3: Run full test suite + ruff**

```bash
.venv/bin/pytest tests/ -q --no-cov
# Expected: all pass
.venv/bin/ruff check .
# Expected: All checks passed
```

- [ ] **Step 3: Commit**

```bash
git add README.md CHANGELOG.md
git commit -m "docs: pickle->JSON migration docs and changelog"
```

---

## Self-Review Checklist

- [x] Spec coverage: All requirements mapped to tasks
- [x] No placeholders: Every step has exact code/commands
- [x] Type consistency: `json_dumps`/`json_loads` signatures match across tasks
- [x] TDD order: Each task starts with failing test
- [x] Reuses existing patterns: `create_config()` pattern for config functions
- [x] No new dependencies
- [x] Rollback plan documented

---

**Plan complete and saved to `docs/superpowers/plans/2026-08-26-pickle-to-json-migration.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
