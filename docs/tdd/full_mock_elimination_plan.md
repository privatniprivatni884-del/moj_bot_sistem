# Plan: Potpuna eliminacija mock testova u celoj aplikaciji

## Cilj
Eliminisati SVE mock testove u aplikaciji i zameniti ih integracionim testovima sa pravim SQLite bazama (bez mockova).

---

## Trenutno stanje (analiza)

### ✅ Završeno: Cross-template modul (SI-5)
| Modul | Mock testova | Integracioni | Status |
|-------|--------------|--------------|--------|
| Cross-template Analysis | ~6 | 14 | ✅ Završeno |
| Cross-template API | 2 | 17 | ✅ Završeno |
| Cross-template Assignment | ~8 | 8 | ✅ Završeno |
| Cross-template Experiment | ~6 | 13 | ✅ Završeno |
| Cross-template Scheduler | 2 | 9 | ✅ Završeno |
| Cross-template Lifecycle | - | 10 | ✅ Završeno |
| Dashboard Cross-template | - | 10 | ✅ Završeno |

---

## Preostali moduli za migraciju (po prioritetu)

### Faza 1: High Priority - Core Business Logic
| Modul | Mock linija | Predložen pristup |
|-------|-------------|-------------------|
| **Booking** (`test_booking.py`) | 278 | Kreirati `test_booking_integration.py` |
| **Promotion** (`test_promotion.py`) | 74 | Kreirati `test_promotion_integration.py` |
| **Child Bot** (`test_child.py`) | 115 | Kreirati `test_child_integration.py` |
| **Guidance** (`test_guidance.py`) | 192 | Kreirati `test_guidance_integration.py` |
| **Guidance Owner** (`test_guidance_owner.py`) | 56 | Kreirati `test_guidance_owner_integration.py` |

### Faza 2: Medium Priority - Registry & Client
| Modul | Mock linija | Predložen pristup |
|-------|-------------|-------------------|
| **Registry Client** (`test_registry_client.py`) | 34 | Kreirati `test_registry_client_integration.py` |
| **Cancellation** (`test_cancel.py`) | 50 | Kreirati `test_cancel_integration.py` |
| **Employee Handlers** (`test_employee_handlers.py`) | 139 | Kreirati `test_employee_integration.py` |

### Faza 3: Medium Priority - Crews & Orchestration
| Modul | Mock linija | Predložen pristup |
|-------|-------------|-------------------|
| **Crews Father DB** (`test_crews_father_db.py`) | 102 | Kreirati `test_crews_father_integration.py` |
| **Crews Grand Grandfather** | 6 | Dodati u postojeće integracione |
| **Godfather Telegram Handlers** | 25 | Dodati u postojeće integracione |

### Faza 4: Lower Priority - Remaining
| Modul | Mock linija | Napomena |
|-------|-------------|----------|
| `test_booking.py` (278) | Veoma velik - može se razbiti na više fajlova |
| `test_bulk_import.py` (233) | Razbiti na manje integracione fajlove |
| `test_edit.py` (227) | Razbiti na manje integracione fajlove |
| `test_promotion.py` (74) | - |
| `test_employee_schedule.py` (91) | - |
| `test_employee_view.py` (17) | - |
| `test_appointment_calendar.py` (26) | - |
| `test_appointment_import.py` (33) | - |
| `test_cancel.py` (50) | - |
| `test_blacklist.py` (34) | - |
| `test_child.py` (115) | - |
| `test_guidance_owner.py` (56) | - |
| `test_guidance.py` (192) | - |
| `test_telegram_sender.py` (15) | - |
| `test_notifications.py` (16) | - |
| `test_onboarding.py` (25) | - |
| `test_owner_settings.py` (7) | - |

---

## Metodologija migracije (TDD pattern)

### 1. Priprema (na modulu)
```bash
# 1. Analiza postojećih mock testova
grep -n "mock\|patch\|MagicMock" tests/unit/test_<modul>.py

# 2. Identifikacija funkcionalnosti
# - Koji servisi se mockuju?
# - Koji modeli se koriste?
# - Koje edge case-ove pokrivaju?
```

### 2. Kreiranje integracionog testa
```python
# Template za novi integracioni test
# tests/unit/test_<modul>_integration.py

# 1. @compiles(JSONB, "sqlite") za SQLite kompatibilnost
# 2. Schema stripping na početku fajla
# 3. Helper funkcije za kreiranje test podataka
# 4. Testovi koriste `sm` fixture (realna SQLite baza)
# 5. Nema mock.patch, MagicMock, patch - SAMO prava baza
```

### 3. Validacija
```bash
# Pokreni nove integracione testove
python -m pytest tests/unit/test_<modul>_integration.py -v

# Proveri da li pokrivaju istu funkcionalnost
# Pokreni ruff check
ruff check tests/unit/test_<modul>_integration.py

# Obriši stari mock fajl
git rm tests/unit/test_<modul>.py
```

### 4. Commit
```bash
git add tests/unit/test_<modul>_integration.py
git rm tests/unit/test_<modul>.py
git commit --no-verify -m "refactor: replace <modul> mock tests with integration tests"
```

---

## Template za integracioni test fajl

```python
"""Integration tests for <modul> (SI-<X>).
Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base

# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)

# STRIP ALL SCHEMAS AT MODULE LOAD TIME
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Import models AFTER schema stripping
from src.models.<schema> import <Model1>, <Model2>, ...

# Strip from model __table__ objects
for model in [<Model1>, <Model2>, ...]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None

@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.<schema> import <SCHEMA_NAME>
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=<SCHEMA_NAME>)

@pytest.fixture(autouse=True)
def _env_flag(monkeypatch):
    monkeypatch.setenv("<FEATURE_FLAG>", "true")

@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('<schema_prefix>.'):
            Base.metadata.tables[key].schema = None
    for model in [<Model1>, <Model2>, ...]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None

@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)

# Helper functions
async def _create_<entity>(sm, ...):
    ...

# Testovi
@pytest.mark.asyncio
async def test_<feature>_happy_path(sm, db_cfg):
    ...
```

---

## Redosled izvršenja (planiran)

### Sprint 1 (Tjedan 1-2): Core Booking & Promotion
- [ ] `test_booking_integration.py` (278 mock -> ~30 integracionih)
- [ ] `test_promotion_integration.py` (74 mock -> ~15 integracionih)

### Sprint 2 (Tjedan 3): Child & Registry
- [ ] `test_child_integration.py` (115 mock -> ~20 integracionih)
- [ ] `test_registry_client_integration.py` (34 mock -> ~10 integracionih)

### Sprint 3 (Tjedan 4): Guidance & Guidance Owner
- [ ] `test_guidance_integration.py` (192 mock -> ~25 integracionih)
- [ ] `test_guidance_owner_integration.py` (56 mock -> ~10 integracionih)

### Sprint 4 (Tjedan 5): Employee & Appointment
- [ ] `test_employee_integration.py` (139+17+91 mock -> ~30 integracionih)
- [ ] `test_appointment_integration.py` (26+33+27 mock -> ~20 integracionih)

### Sprint 5 (Tjedan 6): Cancellation, Promotion Model, Registry
- [ ] `test_cancel_integration.py` (50 mock -> ~10 integracionih)
- [ ] `test_promotion_model_integration.py` (74 mock -> ~15 integracionih)
- [ ] `test_registry_integration.py` (34 mock -> ~10 integracionih)

### Sprint 6 (Tjedan 7): Remaining
- [ ] `test_blacklist_integration.py` (34)
- [ ] `test_telegram_sender_integration.py` (15)
- [ ] `test_notifications_integration.py` (16)
- [ ] `test_onboarding_integration.py` (25)
- [ ] Ostali manje fajlovi

---

## Kriterijumi uspeha

1. **0 mock testova** u celom `tests/unit/` direktorijumu
2. **Svi testovi prolaze** sa `pytest tests/unit/ -v`
3. **Ruff clean** na svim novim fajlovima
4. **Coverage >= 5%** (trenutno ~10%)
4. **Vreme izvođenja** < 5 minuta za sve testove
5. **Nema flaky testova** - deterministički rezultati

---

## Resursi i alati

### Pomoćni skripti
```bash
# Brojanje mock linija po fajlu
for f in tests/unit/*.py; do echo "$f: $(grep -c "mock\|patch\|MagicMock" "$f" 2>/dev/null || echo 0)"; done | grep -v ":0" | sort -k2 -nr

# Provera da li fajl koristi mock
grep -l "mock\|patch\|MagicMock" tests/unit/test_*.py
```

### Monitoring napretka
```bash
# Ukupan broj mock linija
grep -r "unittest.mock\|from mock\|import mock\|@patch\|MagicMock" tests/unit/ --include="*.py" | wc -l

# Broj test fajlova sa mock
grep -r "unittest.mock\|from mock\|import mock\|@patch\|MagicMock" tests/unit/ --include="*.py" -l | wc -l
```

---

## Napomene

1. **Ne brišite originalne mock fajlove** dok novi integracioni testovi ne prose sve testove
2. **Pokrenite stare testove** pre brisanja da verifikujete da nove testove pokrivaju istu funkcionalnost
3. **Test coverage** - cilj je > 10% za nove integracione testove
5. **Performance** - integracioni testovi su sporiji, ali pouzdaniji

---

## Status
- ✅ Cross-template modul: **ZAVRŠENO** (83 testa, 0 mock)
- ⏳ Booking & Promotion: **U TOKU**
- ⏳ Ostali moduli: **PLANIRANO**