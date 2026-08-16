# Popravka vremenski-zavisnih testova (time bomb) — schedule_override/overrides

> **Za agentske radnike:** REQUIRED SUB-SKILL: koristi superpowers:executing-plans (ili subagent-driven-development) za implementaciju. Koraci koriste `- [ ]` checkboxe.

**Goal:** Popraviti 4 trenutno crvena testa (test_schedule_override.py, test_schedule_overrides.py) i sprečiti celu klasu budućih "time bomb" padova koji koriste fiksne datume.

**Architecture:** Handleri rade `from datetime import date` i koriste `date.today()`. Umesto menjanja svih fiksnih datuma u testovima (krhko, 44 pojavljivanja), zamrzavamo vreme: patch-ujemo `date.today` u modulima handlera na fiksni referentni datum. Time fiksni datumi u testovima ostaju validni bez obzira na stvarni datum. Koristi se postojeći `unittest.mock.patch` (bez novih zavisnosti poput freezegun).

**Opseg (ciljani, svesno odluka):** Popravljaju se SAMO `test_schedule_override.py` i `test_schedule_overrides.py` — jedini fajlovi čiji testovi STVARNO pogađaju `date.today()` granu na testiranom putu i trenutno padaju. Analiza je pokazala da calendar/appointment_calendar/edit/promotion takođe imaju fiksne datume i `date.today()` grane, ali njihovi testovi prolaze jer mock-uju slote/working hours (grana se ne pogađa). Globalni freeze (patch svih 16+ modula) bi rizikovao da pokvari 157+ prolazećih testova — **ne radimo ga**.

**Tech Stack:** Python 3.12, pytest, unittest.mock.

## Global Constraints

- Bez komentara u kodu.
- Fajlovi `src/*.py` ≤ 400 linija (ne diramo src — samo testove).
- `ruff check src/ tests/` čisto pre commit-a.
- Ceo suite zelen: `python -m pytest -q`; pokrivenost ≥ 90% (ne sme pasti).
- Korisnički vidljive poruke: srpski.
- **Ne diramo test_calendar/test_appointment_calendar/test_edit/test_promotion** — oni trenutno prolaze; njihovi fiksni datumi su latentni, ali su van opsega (ciljani pristup).

## Zabeleženi latentni time-bombovi (van opsega, buduća tema)

Analiza je utvrdila sledeće fajlove sa fiksnim datumima + `date.today()` granama koji TRENUTNO prolaze (handleri ne pogađaju granu na testiranom putu jer testovi mock-uju slote/working hours), ali će postati problem ako se testiranje promeni:

- `tests/unit/test_calendar.py` — koristi 2026-08-15/16/17; `src/handlers/calendar.py` ima `date.today()` na 82, 161, 222
- `tests/unit/test_appointment_calendar.py` — 2026-08-10/15/16; `src/handlers/appointment_calendar.py:32`
- `tests/unit/test_edit.py` — 2026-08-05; `src/handlers/edit/{change,select,client}.py` imaju `date.today()`
- `tests/unit/test_promotion.py` — 2026-08-01..15; `src/handlers/promotion.py:33`
- `tests/unit/test_schedule_override.py` i `test_schedule_overrides.py` — SVI 2030-* datumi (16+7 pojavljivanja) su budući time-bomb za ~4 godine, rešavaju se zajedno sa ovim planom jer se freeze primenjuje na ceo fajl

Ako se u budućnosti radi na tim handlerima/testovima, primeniti isti `frozen_date` pattern.

---

### Task 1: Zamrznuti vreme u test_schedule_override.py

**Files:**
- Modify: `tests/unit/test_schedule_override.py`

**Interfaces:**
- Consumes: — (samostalno)
- Produces: `TODAY = date(2026, 8, 1)` konstanta + `patch("src.handlers.schedule_override.date")` i `patch("src.handlers.schedule_period.date")` fixture koja vraća klasu sa fiksnim `today()`.

**Pristup:** Definisati fixture `frozen_date` (autouse na module level preko conftest ili u svakoj test klasi) koja patch-uje `date.today` u modulima handlera da vrati `date(2026, 8, 1)`. Referentni datum `2026-08-01` je PRE svih "budućih" test datuma (2026-08-15, 2026-08-17, 2030-*) i POSLE svih "prošlih" (2020-01-01, 2026-08-15 pre... ne — 2026-08-15 je posle 2026-08-01, pa ostaje "budući" ✓; 2020-01-01 je pre → ostaje "prošli" ✓).

- [ ] **Step 1: Napiši failing test (verifikacija root cause-a)**

```python
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestFrozenDate:
    def test_frozen_today_is_2026_08_01(self):
        from src.handlers import schedule_override

        with patch("src.handlers.schedule_override.date") as mock_date:
            mock_date.today.return_value = date(2026, 8, 1)
            assert schedule_override.date.today() == date(2026, 8, 1)
```

Run: `python -m pytest tests/unit/test_schedule_override.py::TestFrozenDate -p no:cacheprovider --no-cov -q`
Expected: PASS (verifikuje da patch radi).

- [ ] **Step 2: Implementiraj frozen_date fixture**

U `tests/unit/test_schedule_override.py` dodaj modul-nivo helper + fixture (na kraj fajla ili odmah posle importa), koristeći `monkeypatch` pattern kao u `tests/unit/conftest.py:29-38`:

```python
TODAY = date(2026, 8, 1)


class _FrozenDate(date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture
def frozen_date(monkeypatch):
    from src.handlers import schedule_override

    monkeypatch.setattr(schedule_override, "date", _FrozenDate)
```

Napomena: `datetime.date` je immutable — NE može `monkeypatch.setattr(date, "today", ...)` (TypeError). Zato patch-ujemo `schedule_override.date` celom klasom `_FrozenDate` (podklasa `date` sa overridovanim `today` classmethod). `monkeypatch` automatski vraća original posle testa. Referentni datum `2026-08-01` je pre svih "budućih" test datuma (2026-08-15, 2026-08-17, 2030-*) i posle svih "prošlih" (2020-01-01, 2020-08-15).

- [ ] **Step 3: Primeni fixture na sve test klase**

Dodaj parametar `frozen_date` u `def setup(self)` fixture svake test klase koja poziva handlere (TestNonWorkingDay, TestNonWorkingPeriod, TestNonWorkingPeriodBranching, TestWorkingDay, TestCalendarPick/… sve klase u fajlu koje koriste datume). Najjednostavnije: `@pytest.fixture(autouse=True)` na svakoj klasi koja ima `setup`, pozivajući `frozen_date`:

```python
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        ...
```

- [ ] **Step 4: Pokreni ceo test fajl**

Run: `python -m pytest tests/unit/test_schedule_override.py -p no:cacheprovider --no-cov -q`
Expected: PASS (svi testovi u fajlu, uključujući ranije crvene test_creates_override, test_updates_existing_override, test_creates_working_day).

- [ ] **Step 5: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_schedule_override.py && git commit -m "test: zamrznuto vreme u test_schedule_override (fiksira time-bomb datume)"
```

---

### Task 2: Zamrznuti vreme u test_schedule_overrides.py

**Files:**
- Modify: `tests/unit/test_schedule_overrides.py`

**Interfaces:**
- Consumes: — (samostalno; isti pattern kao Task 1)
- Produces: isti `TODAY`/`frozen_date` pattern za `src.handlers.schedule_overrides` i `src.handlers.schedule_period`.

- [ ] **Step 1: Implementiraj frozen_date fixture**

U `tests/unit/test_schedule_overrides.py` dodaj (isti pattern kao Task 1):

```python
TODAY = date(2026, 8, 1)


@pytest.fixture
def frozen_date(monkeypatch):
    from src.handlers import schedule_overrides

    monkeypatch.setattr(schedule_overrides.date, "today", staticmethod(lambda: TODAY))
```

Napomena: patch-uje se samo `src.handlers.schedule_overrides` (date.today na 46, 94).

- [ ] **Step 2: Primeni fixture na sve test klase**

Isto kao Task 1 Step 3: `@pytest.fixture(autouse=True)` na svakoj klasi sa `setup`.

- [ ] **Step 3: Pokreni ceo test fajl**

Run: `python -m pytest tests/unit/test_schedule_overrides.py -p no:cacheprovider --no-cov -q`
Expected: PASS (uključujući ranije crveni test_modifies_day).

- [ ] **Step 4: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_schedule_overrides.py && git commit -m "test: zamrznuto vreme u test_schedule_overrides (fiksira time-bomb datume)"
```

---

### Task 3: Finalna verifikacija

**Files:**
- Modify: nijedan

- [ ] **Step 1: Ceo suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q`
Expected: **0 failed** (svi testovi PASS, pokrivenost ≥ 90%).

- [ ] **Step 2: Ruff**

Run: `ruff check src/ tests/`
Expected: no output (čisto).

- [ ] **Step 3: Završni commit ako je potrebno**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add -A && git commit -m "chore: finalna verifikacija time-bomb fix-a"
```

---

## Self-Review

**1. Spec coverage:** Task 1 (schedule_override.py — 3 crvena testa), Task 2 (schedule_overrides.py — 1 crveni test), Task 3 (verifikacija). Ciljani opseg — svesno ne diramo calendar/edit/promotion (prolaze, mock-uju slote). ✓

**2. Placeholder scan:** nema TBD; svaki korak ima konkretan kod/komandu. ✓

**3. Type consistency:** `TODAY = date(2026, 8, 1)` i `frozen_date` fixture identično definisani u Task 1 i 2; referentni datum konzistentan (pre budućih, posle prošlih test datuma). Patch targeti: Task 1 → `src.handlers.schedule_override`, Task 2 → `src.handlers.schedule_overrides` (oba imaju `date.today()` granu, potvrđeno). ✓

**4. Implementerov zadatak:** u `def setup(self)` fixture svake test klase dodati parametar `frozen_date` (npr. `def setup(self, frozen_date):`). Klase bez `setup` ali sa direktnim pozivima handlera — dodati fixture parametar na test metodu. Ako se neka test klasa ne tiče datuma, može se preskočiti, ali proveriti da ceo fajl prolazi.

**Napomena:** referentni datum `2026-08-01` je izabran jer je (a) posle svih "prošlih" test datuma (2020-*, 2020-08-15), i (b) pre svih "budućih" (2026-08-15, 2026-08-17, 2030-*) — pa i prošle i buduće grane testova ostaju ispravne.
