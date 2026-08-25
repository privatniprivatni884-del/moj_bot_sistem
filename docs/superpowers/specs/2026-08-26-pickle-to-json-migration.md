# Pickle → JSON migracija u DBPersistence (Security Priority #1)

## 1. Cilj

Zamena `pickle` serijalizacije sa JSON-om u `src/persistence.py` (`DBPersistence` klasa) radi uklanjanja **RCE rizika** (pickle deserializacija = arbitrary code execution ako napadač pristupi bazi).

**Scope:** Samo kritični podaci — `user_data`, `chat_data`, `bot_data` (ključevi `user:{id}`, `chat:{id}`, `bot`). Conversations i `migrate_pickle` ostavljaju se za kasnije.

---

## 2. Arhitektura

### 2.1 Nova JSON serijalizacija

**Fajl:** `src/services/serialization.py` (novi fajl)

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
    return _decode_types(json.loads(data.decode("utf-8")))
```

**Lokacija:** `src/services/serialization.py` (novi fajl)

---

### 2.2 Izmena `DBPersistence` — `src/persistence.py`

**Promene:**
1. Import `json_dumps`, `json_loads` iz `src.services.serialization`
2. Zameniti sve `pickle.dumps()` → `json_dumps()`, `pickle.loads()` → `json_loads()`
3. Ukloniti `import pickle`
4. U `SessionMakerProxy` ukloniti `__getstate__` / `__setstate__` (pickle-only)

**Izmena `_sanitize_bot_data`:**
```python
async def _sanitize_bot_data(self, data: dict) -> dict:
    return {
        k: v for k, v in data.items()
        if not k.startswith(_BOT_DATA_SKIP_PREFIXES)
        and not isinstance(v, SessionMakerProxy)
    }
```

**U `SessionMakerProxy` — ukloniti:**
```python
# Ukloniti ove metode (pickle-only):
# def __getstate__(self) -> dict: ...
# def __setstate__(self, state: dict) -> None: ...
```

---

### 2.3 Migraciona skripta (jednokratna)

**Fajl:** `scripts/migrate_pickle_to_json.py`

```python
#!/usr/bin/env python3
"""Jednokratna migracija pickle -> JSON u persistence_entry tabeli."""
import asyncio
import pickle
import sys
from pathlib import Path

sys.path.insert(0, "src")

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
                new_data = json_dumps(obj)  # naša nova funkcija
                await conn.execute(
                    PersistenceEntry.__table__.update()
                    .where(PersistenceEntry.key == key)
                    .values(data=new_data)
                )
                print(f"OK: {key}")
            except Exception as e:
                print(f"SKIP {key}: {e}")
    print("Migracija završena.")

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

**Lokacija:** `scripts/migrate_pickle_to_json.py` (novi fajl)

---

### 2.4 SessionMakerProxy — izmene

**Fajl:** `src/persistence.py` (klasa `SessionMakerProxy`)

**Ukloniti:**
```python
# Ukloniti ove dve metode:
def __getstate__(self) -> dict:
    return {"_key": self._key}

def __setstate__(self, state: dict) -> None:
    self._key = state["_key"]
```

`__deepcopy__` i `__call__` ostaju (potrebni za `copy.deepcopy` i poziv).

---

### 2.5 SessionMakerProxy — `__reduce_ex__` (opciono, za sigurnost)

Dodati da eksplicitno zabrani pickle:
```python
def __reduce_ex__(self, protocol):
    raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")
```

---

## 3. Testovi

### 3.1 Novi test fajl: `tests/unit/test_serialization.py`

```python
"""Testovi za JSON serijalizaciju sa type preservation."""
from __future__ import annotations

from datetime import datetime, date, timezone
from decimal import Decimal
from uuid import UUID
from src.services.serialization import json_dumps, json_loads


def test_datetime_roundtrip():
    dt = datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc)
    data = {"dt": dt}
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

---

### 3.2 Test migracije: `tests/unit/test_pickle_migration.py`

```python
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
    pickled = pickle.dumps(user_data)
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

    async with session.bind.begin() as conn:
        from sqlalchemy import select
        from src.models.persistence import PersistenceEntry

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
```

---

### 3.3 Test SessionMakerProxy (bez pickle)

```python
"""Test SessionMakerProxy bez pickle metode."""
from src.persistence import SessionMakerProxy, register_sessionmaker


def test_sessionmaker_proxy_deepcopy():
    """Proxy mora raditi sa copy.deepcopy."""
    import copy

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

---

## 4. Fajlovi za izmenu/kreiranje

| Fajl | Akcija | Opis |
|------|--------|--------|
| `src/services/serialization.py` | **CREATE** | Novi fajl — JSON encoder/decoder sa type preservation |
| `src/persistence.py` | **MODIFY** | Zameniti pickle sa json_dumps/json_loads; ukloniti `__getstate__`/`__setstate__` iz SessionMakerProxy |
| `scripts/migrate_pickle_to_json.py` | **CREATE** | Migraciona skripta (jednokratna) |
| `src/services/serialization.py` | **CREATE** | Novi fajl — JSON encoder/decoder |
| `tests/unit/test_serialization.py` | **CREATE** | Testovi serijalizacije |
| `tests/unit/test_pickle_migration.py` | **CREATE** | Testovi migracije |
| `tests/unit/test_sessionmaker_proxy.py` | **CREATE** | Testovi SessionMakerProxy |

---

## 5. Deployment koraci

```bash
# 1. Deploy koda (bez migracije)
git pull && pip install -r requirements.txt

# 2. Pokreni migraciju (jednom!)
python scripts/migrate_pickle_to_json.py

# 3. Restart servisa
systemctl restart child-bot@* father-bot godfather-bot
```

**Rollback plan:** Ako migracija provalija — `git revert` + restart. Podaci u bazi ostaju pickle (stari kod ih neće moći čitati, ali novi kod neće upisivati pickle).

---

## 6. Dodatna unapređenja (Appendix)

### 6.1 Dual-read fallback (Transition period)

```python
# U json_loads — fallback na pickle ako JSON parse ne uspije
def json_loads(data: bytes) -> Any:
    try:
        return _decode_types(json.loads(data.decode("utf-8")))
    except json.JSONDecodeError:
        # Fallback za stari pickle podaci (transition period)
        import pickle
        return pickle.loads(data)
```
**Zašto:** Ako migracija ne prođe 100% (npr. neki redovi propušteni), sistem i dalje radi. Može se ukloniti nakon verifikacije.

---

### 6.2 Validaciona skripta posle migracije

**Fajl:** `scripts/validate_migration.py`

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

**Zašto:** Automatska verifikacija posle migracije bez ručne provere.

---

### 6.3 Dodatni testovi

| Test | Zašto |
|------|-------|
| `test_json_loads_fallback_to_pickle` | Provera fallback-a na pickle |
| `test_migration_idempotent` | Ponovo pokretanje migracije ne pravi duplikate |
| `test_migration_partial_failure` | Jedan loš red ne sme da prekine sve |

Dodati u `tests/unit/test_pickle_migration.py` i `tests/unit/test_serialization.py`.

---

### 6.4 SessionMakerProxy — Explicitna pickle zabrana

```python
def __reduce_ex__(self, protocol):
    raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")
```

---

### 6.5 Deployment checklist (za README/CHANGELOG)

```markdown
## Deployment: Pickle → JSON Migration

### Pre-deployment
- [ ] Deploy koda (bez migracije)
- [ ] Pokreni migraciju: `python scripts/migrate_pickle_to_json.py`
- [ ] Verifikuj: `python scripts/validate_migration.py`
- [ ] Restart servisa

### Rollback plan
```bash
git revert HEAD~3  # vrati prethodne 3 commita
systemctl restart child-bot@* father-bot godfather-bot
# Podaci u bazi su i dalje pickle -> stari kod radi
```
```

---

## 7. Spec Self-Review (inline)

- [x] **Placeholder scan:** Nema TBD/TODO
- [x] **Internal consistency:** Arhitektura match-uje feature opis
- [x] **Scope check:** Focused na pickle→JSON samo za user/chat/bot data
- [x] **Ambiguity check:** Format, migracija, testovi — sve eksplicitno

---

**Status:** Spec complete. Ready for user review/approval.

---

**Status:** Spec complete. Awaiting user review/approval.
