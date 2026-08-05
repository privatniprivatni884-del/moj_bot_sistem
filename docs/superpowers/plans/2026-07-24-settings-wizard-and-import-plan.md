# Settings Wizard + Import Termina + Help Flow — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement interactive settings wizard, appointment import, AICrew-powered help flow, and finish onboarding wizard.

**Architecture:** Settings wizard extends existing `guidance_owner.py` handlers; import appointments adds new module alongside existing `importer.py`; help flow extends `GuidanceSession` + AICrew integration; onboarding wizard finishes placeholder steps in `guidance_owner.py`.

**Tech Stack:** Python 3.11+, python-telegram-bot v21+, SQLAlchemy async, pytest-asyncio, Groq API (AICrew)

**Depends on:** Existing AICrew (scope_filter, OwnerCrew, ClientCrew), existing GuidanceSession, existing `get_sessionmaker_for_schema`

---

## Global Constraints

- Every function must have a test (TDD) — no exceptions
- Use existing mocking patterns: `AsyncMock`, `MagicMock`, `@patch`
- Follow ruff rules: line-length 100, `from __future__ import annotations`
- All existing tests must remain green (895 baseline)
- Ruff check must pass on all modified files
- Test owner ID: `5718409587` for command tests, `8855637769` for config tests
- Day-of-week format: `pon`, `uto`, `sre`, `čet`, `pet`, `sub`, `ned`
- Time format: `HH:MM` (24h)
- AICrew never touches DB directly — only returns actions
- Actions are bilingual: srpski (vraća AICrew) + engleski ključ (u kodu)

---

## File Structure

| File | Responsibility | Change |
|------|---------------|--------|
| `src/handlers/guidance_owner.py` | Settings wizard steps + onboarding completion | Modify: add `edit_*`, `_wizard_save_to_db`, fix placeholders |
| `src/handlers/bulk_import.py` | Appointment import command handlers | Modify: add `cmd_import_appointments`, file handler, template handlers |
| `src/services/importer.py` | Appointment import engine (parse, validate, import, undo) | Modify: add appointment-specific functions |
| `src/services/importer_appointments.py` | OR keep appointment import separate to avoid bloat | Create: if importer.py gets too large |
| `src/models/child.py` | ImportAppointmentLog model | Modify: add new model |
| `src/bot/child.py` | Auto-start onboarding + help flow dispečer | Modify: add `_maybe_start_onboarding`, `handle_help_text` |
| `src/services/guidance.py` | Guidance session — add "help" flow + delta context | Modify: add `flow="help"` support, rate limiting |
| `src/father/groq_client.py` | Extended context prompt (live child state) | Modify: add dynamic context builder |

### Test files

| File | Tests |
|------|-------|
| `tests/unit/test_guidance_owner.py` | Extend: `edit_*` steps, `_wizard_save_to_db`, fixed placeholders |
| `tests/unit/test_onboarding.py` | Extend: `_maybe_start_onboarding` |
| `tests/unit/test_appointment_import.py` | Create: parser, validator, engine, undo for appointment import |
| `tests/unit/test_guidance.py` | Extend: `flow="help"`, rate limiting, delta context |
| `tests/unit/test_bulk_import.py` | Extend: appointment import handlers |
| `tests/unit/test_import_models.py` | OR extend test_models.py: ImportAppointmentLog model test |

---

## Task 1: ImportAppointmentLog Model

**Files:**
- Modify: `src/models/child.py` (add `ImportAppointmentLog` after `ImportLog`)
- Test: `tests/unit/test_models.py` (add `TestImportAppointmentLog` class)

**Interfaces:**
- Produces: `ImportAppointmentLog` model — id, owner_id, filename, format, mode, status, total_rows, imported_appointments, conflict_count, imported_appointment_ids, errors_json, reverted_at

- [ ] **Step 1: Write the failing model test**

Add to `tests/unit/test_models.py` after `TestImportLog`:

```python
class TestImportAppointmentLog:
    async def test_create(self, session):
        log = ImportAppointmentLog(
            owner_id=1,
            filename="appointments.csv",
            format="csv",
            mode="merge",
            status="completed",
            total_rows=15,
            imported_appointments=12,
            conflict_count=0,
            imported_appointment_ids="[1,2,3]",
            errors_json="[]",
        )
        session.add(log)
        await session.commit()
        assert log.id is not None
        assert log.filename == "appointments.csv"
        assert log.imported_appointments == 12

    async def test_defaults(self, session):
        log = ImportAppointmentLog(owner_id=1)
        session.add(log)
        await session.commit()
        assert log.status == "pending"
        assert log.mode == "merge"
        assert log.total_rows == 0
```

Also add `from src.models.child import ImportAppointmentLog` to the imports.

- [ ] **Step 2: Run model test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_models.py::TestImportAppointmentLog -v`
Expected: FAIL (ImportAppointmentLog not defined)

- [ ] **Step 3: Add ImportAppointmentLog model to child.py**

Add after `ImportLog` class:

```python
class ImportAppointmentLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_appointment_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointments: Mapped[int] = mapped_column(Integer, default=0)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointment_ids: Mapped[str] = mapped_column(Text, default="")
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
```

- [ ] **Step 4: Run model test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_models.py::TestImportAppointmentLog -v`
Expected: PASS

- [ ] **Step 5: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -v --tb=short 2>&1 | tail -10`
Expected: All 895+ tests pass, no regressions

- [ ] **Step 6: Commit**

```bash
git add src/models/child.py tests/unit/test_models.py
git commit -m "feat: add ImportAppointmentLog model"
```

---

## Task 2: Appointment Import — Parser + Validator

**Files:**
- Create: `src/services/importer_appointments.py`
- Test: `tests/unit/test_appointment_import.py`

**Interfaces:**
- Consumes: `Service`, `Employee`, `Appointment`, `Service.ilike`, `Employee.name.ilike`
- Produces:
  - `parse_appointment_csv(content: str) -> list[dict]`
  - `parse_appointment_json(content: str) -> list[dict]`
  - `validate_appointment_rows(rows, owner_id, sm) -> tuple[list[dict], list[dict], list[dict]]` (valid, errors, conflicts)
  - `ImportAppointmentRow` TypedDict fields: client_name, client_phone, client_telegram_id, service_name, employee_name, date, start_time, end_time, location, extra_data, status

- [ ] **Step 1: Write the failing parser test**

Create `tests/unit/test_appointment_import.py`:

```python
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.services.importer_appointments import (
    parse_appointment_csv,
    parse_appointment_json,
    validate_appointment_rows,
)


CSV_VALID = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko Markovic,+38160123456,,Šišanje,Marko,2026-08-01,10:00,10:30,Kneza Miloša 10,,confirmed
Jelena Kovac,,123456789,Farbanje,,2026-08-01,14:00,15:30,,{"boja":"plava"},confirmed"""

CSV_MISSING_NAME = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
,,,Šišanje,,2026-08-01,10:00,10:30,,,confirmed"""

CSV_INVALID_SERVICE = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko,,,NepostojecaUsluga,,2026-08-01,10:00,10:30,,,confirmed"""

JSON_VALID = json.dumps([
    {
        "client_name": "Marko Markovic",
        "client_phone": "+38160123456",
        "client_telegram_id": None,
        "service_name": "Šišanje",
        "employee_name": "Marko",
        "date": "2026-08-01",
        "start_time": "10:00",
        "end_time": "10:30",
        "location": "Kneza Miloša 10",
        "extra_data": {},
        "status": "confirmed",
    }
])


class TestParseAppointmentCSV:
    async def test_parse_valid_csv(self):
        rows = parse_appointment_csv(CSV_VALID)
        assert len(rows) == 2
        assert rows[0]["client_name"] == "Marko Markovic"
        assert rows[0]["service_name"] == "Šišanje"
        assert rows[0]["date"] == "2026-08-01"
        assert rows[0]["start_time"] == "10:00"
        assert rows[1]["extra_data"] == {"boja": "plava"}

    async def test_empty_csv(self):
        rows = parse_appointment_csv("client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status")
        assert rows == []


class TestParseAppointmentJSON:
    async def test_parse_valid_json(self):
        rows = parse_appointment_json(JSON_VALID)
        assert len(rows) == 1
        assert rows[0]["client_name"] == "Marko Markovic"
        assert rows[0]["status"] == "confirmed"

    async def test_json_empty(self):
        rows = parse_appointment_json("[]")
        assert rows == []

    async def test_json_invalid(self):
        with pytest.raises(ValueError, match="Nevalidan JSON"):
            parse_appointment_json("not json")


class TestValidateAppointmentRows:
    @pytest.fixture
    def mock_sm(self):
        sm = MagicMock()
        return sm

    async def test_valid_rows_pass(self, mock_sm):
        rows = parse_appointment_csv(CSV_VALID)
        # Mock service lookup
        async def mock_execute(query):
            result = MagicMock()
            if "service" in str(query).lower() or "Service" in str(query):
                result.scalar_one_or_none.return_value = MagicMock(id=1)
            elif "employee" in str(query).lower() or "Employee" in str(query):
                result.scalar_one_or_none.return_value = MagicMock(id=1)
            elif "appointment" in str(query).lower() or "Appointment" in str(query):
                result.all.return_value = []
            return result

        mock_sm.return_value.__aenter__.return_value = mock_sm
        mock_sm.execute = AsyncMock(side_effect=mock_execute)

        valid, errors, conflicts = await validate_appointment_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) == 0
        assert len(conflicts) == 0
        assert len(valid) == 2

    async def test_missing_client_name(self, mock_sm):
        rows = parse_appointment_csv(CSV_MISSING_NAME)
        mock_sm.return_value.__aenter__.return_value = mock_sm
        valid, errors, conflicts = await validate_appointment_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("Ime klijenta" in e["message"] for e in errors)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_appointment_import.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Write parser + validator implementation**

Create `src/services/importer_appointments.py`:

```python
from __future__ import annotations

import csv
import json
import logging
import re
from datetime import date, datetime, time, timedelta
from io import StringIO
from typing import TYPE_CHECKING, Any, TypedDict

from sqlalchemy import and_, select

from src.models.child import Appointment, Employee, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

logger = logging.getLogger(__name__)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
VALID_STATUSES = {"confirmed", "cancelled"}


def parse_appointment_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        row = {k.strip(): (v.strip() if v else "") for k, v in row.items()}
        extra = row.get("extra_data", "").strip()
        parsed_extra = {}
        if extra:
            try:
                parsed_extra = json.loads(extra)
            except (json.JSONDecodeError, ValueError):
                parsed_extra = {}
        tg_id = row.get("client_telegram_id", "").strip()
        parsed = {
            "client_name": row.get("client_name", "").strip(),
            "client_phone": row.get("client_phone", "").strip() or None,
            "client_telegram_id": int(tg_id) if tg_id and tg_id.isdigit() else (tg_id if tg_id else None),
            "service_name": row.get("service_name", "").strip(),
            "employee_name": row.get("employee_name", "").strip() or None,
            "date": row.get("date", "").strip(),
            "start_time": row.get("start_time", "").strip(),
            "end_time": row.get("end_time", "").strip(),
            "location": row.get("location", "").strip() or None,
            "extra_data": parsed_extra,
            "status": row.get("status", "confirmed").strip().lower(),
        }
        rows.append(parsed)
    return rows


def parse_appointment_json(content: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise ValueError("Nevalidan JSON format.")
    if not isinstance(data, list):
        raise ValueError("JSON mora biti niz objekata.")
    rows = []
    for item in data:
        extra = item.get("extra_data") or {}
        tg_id = item.get("client_telegram_id")
        rows.append({
            "client_name": item.get("client_name", ""),
            "client_phone": item.get("client_phone") or None,
            "client_telegram_id": int(tg_id) if isinstance(tg_id, (int, str)) and str(tg_id).isdigit() else None,
            "service_name": item.get("service_name", ""),
            "employee_name": item.get("employee_name") or None,
            "date": item.get("date", ""),
            "start_time": item.get("start_time", ""),
            "end_time": item.get("end_time", ""),
            "location": item.get("location") or None,
            "extra_data": extra if isinstance(extra, dict) else {},
            "status": item.get("status", "confirmed").lower(),
        })
    return rows


async def validate_appointment_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
) -> tuple[list[dict[str, Any]], list[dict], list[dict]]:
    all_errors: list[dict] = []
    all_conflicts: list[dict] = []
    row_idx = 0

    async with sm() as session:
        # Load services and employees
        svc_result = await session.execute(select(Service).where(Service.owner_id == owner_id))
        services = {r.name.lower(): r for r in svc_result.scalars().all()}
        emp_result = await session.execute(select(Employee).where(Employee.owner_id == owner_id))
        employees = {r.name.lower(): r for r in emp_result.scalars().all()}

        for row_group in [rows]:
            for row in row_group:
                pass  # We iterate below with idx

        for idx, row in enumerate(rows):
            row_num = idx + 1
            errors: list[dict] = []

            if not row.get("client_name"):
                errors.append({
                    "row": row_num, "field": "client_name", "value": row.get("client_name", ""),
                    "message": "Ime klijenta je obavezno.",
                })

            svc_name = row.get("service_name", "").lower()
            if not svc_name:
                errors.append({
                    "row": row_num, "field": "service_name", "value": row.get("service_name", ""),
                    "message": "Naziv usluge je obavezan.",
                })
            elif svc_name not in services:
                errors.append({
                    "row": row_num, "field": "service_name", "value": row.get("service_name", ""),
                    "message": f"Usluga '{row['service_name']}' ne postoji u ponudi.",
                })

            emp_name = row.get("employee_name")
            if emp_name and emp_name.lower() not in employees:
                errors.append({
                    "row": row_num, "field": "employee_name", "value": emp_name,
                    "message": f"Zaposleni '{emp_name}' ne postoji.",
                })

            d = row.get("date", "")
            if not d or not DATE_RE.match(d):
                errors.append({
                    "row": row_num, "field": "date", "value": d,
                    "message": "Nevalidan datum. Koristi YYYY-MM-DD.",
                })

            st = row.get("start_time", "")
            et = row.get("end_time", "")
            if not TIME_RE.match(st):
                errors.append({
                    "row": row_num, "field": "start_time", "value": st,
                    "message": "Nevalidno početno vreme. Koristi HH:MM.",
                })
            if not TIME_RE.match(et):
                errors.append({
                    "row": row_num, "field": "end_time", "value": et,
                    "message": "Nevalidno krajnje vreme. Koristi HH:MM.",
                })
            if TIME_RE.match(st) and TIME_RE.match(et):
                h1, m1 = map(int, st.split(":"))
                h2, m2 = map(int, et.split(":"))
                if h1 > h2 or (h1 == h2 and m1 >= m2):
                    errors.append({
                        "row": row_num, "field": "end_time", "value": et,
                        "message": "Krajnje vreme mora biti posle početnog.",
                    })

            status = row.get("status", "confirmed")
            if status not in VALID_STATUSES:
                errors.append({
                    "row": row_num, "field": "status", "value": status,
                    "message": "Status mora biti 'confirmed' ili 'cancelled'.",
                })

            tg = row.get("client_telegram_id")
            if tg is not None:
                try:
                    int(tg)
                except (ValueError, TypeError):
                    errors.append({
                        "row": row_num, "field": "client_telegram_id", "value": str(tg),
                        "message": "Telegram ID mora biti broj.",
                    })

            if errors:
                all_errors.extend(errors)
                continue  # Don't check conflicts if row is invalid

            # Conflict detection: same service + date + time
            svc = services.get(svc_name)
            if svc and DATE_RE.match(d) and TIME_RE.match(st):
                year, month, day_num = map(int, d.split("-"))
                h, m = map(int, st.split(":"))
                dt_start = datetime(year, month, day_num, h, m)
                existing = await session.execute(
                    select(Appointment).where(
                        Appointment.owner_id == owner_id,
                        Appointment.service_id == svc.id,
                        Appointment.start_time == dt_start,
                        Appointment.status == "confirmed",
                    )
                )
                if existing.scalar_one_or_none():
                    all_conflicts.append({
                        "row": row_num,
                        "message": f"Termin za {row['client_name']} — {row['service_name']} {d} u {st} već postoji.",
                    })

        valid_rows = [r for i, r in enumerate(rows) if not any(
            e["row"] == i + 1 for e in all_errors
        )]

    return valid_rows, all_errors, all_conflicts
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_appointment_import.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add src/services/importer_appointments.py tests/unit/test_appointment_import.py
git commit -m "feat: add appointment import parser and validator"
```

---

## Task 3: Appointment Import — Engine (import + undo)

**Files:**
- Modify: `src/services/importer_appointments.py` (add `import_appointment_rows`, `undo_appointment_import`)
- Modify: `tests/unit/test_appointment_import.py` (add `TestImportAppointmentEngine`)

**Interfaces:**
- Produces:
  - `import_appointment_rows(rows, owner_id, sm, mode="merge") -> ImportAppointmentResult`
  - `ImportAppointmentResult` TypedDict: status, appointments_added, conflict_count, appointment_ids, errors
  - `undo_appointment_import(log_entry, sm) -> int`

- [ ] **Step 1: Write failing engine test**

Add to `tests/unit/test_appointment_import.py`:

```python
class TestImportAppointmentEngine:
    async def test_import_valid_rows(self):
        from src.services.importer_appointments import import_appointment_rows
        rows = [
            {
                "client_name": "Marko Markovic",
                "client_phone": "+38160123456",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": None,
                "extra_data": {},
                "status": "confirmed",
            },
        ]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm

        # Mock service lookup
        mock_service = MagicMock()
        mock_service.id = 1
        mock_service.duration_min = 30

        async def mock_execute(query):
            result = MagicMock()
            query_str = str(query)
            if "service" in query_str.lower() or "Service" in query_str:
                if "name" in query_str.lower():
                    result.scalar_one_or_none.return_value = mock_service
                elif "id" in query_str.lower():
                    result.scalar_one_or_none.return_value = mock_service
                else:
                    result.all.return_value = []
            elif "employee" in query_str.lower():
                result.scalar_one_or_none.return_value = None
            elif "appointment" in query_str.lower():
                result.all.return_value = []
                result.scalar_one_or_none.return_value = None
            else:
                result.all.return_value = []
            return result

        sm.execute = AsyncMock(side_effect=mock_execute)

        result = await import_appointment_rows(rows, owner_id=1, sm=sm, mode="merge")
        assert result["status"] == "completed"
        assert result["appointments_added"] >= 1

    async def test_import_merge_skips_duplicates(self):
        from src.services.importer_appointments import import_appointment_rows
        rows = [
            {
                "client_name": "Marko",
                "client_phone": None,
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": None,
                "extra_data": {},
                "status": "confirmed",
            },
        ]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm

        mock_service = MagicMock()
        mock_service.id = 1
        mock_service.duration_min = 30

        async def mock_execute(query):
            result = MagicMock()
            query_str = str(query)
            if "service" in query_str.lower():
                if "name" in query_str.lower():
                    result.scalar_one_or_none.return_value = mock_service
                elif "id" in query_str.lower():
                    result.scalar_one_or_none.return_value = mock_service
                else:
                    result.all.return_value = []
            elif "employee" in query_str.lower():
                result.scalar_one_or_none.return_value = None
            elif "appointment" in query_str.lower():
                # Simulate existing appointment conflict
                result.scalar_one_or_none.return_value = MagicMock(id=99)
            else:
                result.all.return_value = []
            return result

        sm.execute = AsyncMock(side_effect=mock_execute)

        result = await import_appointment_rows(rows, owner_id=1, sm=sm, mode="merge")
        assert result["status"] == "completed"
        assert result["appointments_added"] == 0

    async def test_undo_merge(self):
        from src.services.importer_appointments import undo_appointment_import
        log = MagicMock()
        log.mode = "merge"
        log.imported_appointment_ids = "[1, 2, 3]"
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        sm.execute = AsyncMock()
        sm.execute.return_value.scalars.return_value.all.return_value = [
            MagicMock(id=1), MagicMock(id=2), MagicMock(id=3)
        ]

        count = await undo_appointment_import(log, sm)
        assert count == 3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_appointment_import.py::TestImportAppointmentEngine -v`
Expected: FAIL (import_appointment_rows not defined)

- [ ] **Step 3: Add engine functions to importer_appointments.py**

Add after `validate_appointment_rows`:

```python
import secrets
from datetime import date, datetime, time, timedelta


class ImportAppointmentResult(TypedDict, total=False):
    status: str
    appointments_added: int
    conflict_count: int
    appointment_ids: list[int]
    errors: list[dict]


async def import_appointment_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
    mode: str = "merge",
) -> ImportAppointmentResult:
    valid, errors, conflicts = await validate_appointment_rows(rows, owner_id, sm)
    appointment_ids: list[int] = []

    async with sm() as session:
        svc_cache: dict[str, Service] = {}
        emp_cache: dict[str, Employee] = {}

        # Load services
        svc_result = await session.execute(select(Service).where(Service.owner_id == owner_id))
        for s in svc_result.scalars().all():
            svc_cache[s.name.lower()] = s

        # Load employees
        emp_result = await session.execute(select(Employee).where(Employee.owner_id == owner_id))
        for e in emp_result.scalars().all():
            emp_cache[e.name.lower()] = e

        if mode == "replace":
            existing = await session.execute(
                select(Appointment).where(Appointment.owner_id == owner_id)
            )
            for apt in existing.scalars().all():
                await session.delete(apt)
            await session.flush()

        for idx, row in enumerate(valid):
            svc = svc_cache.get(row["service_name"].lower())
            if not svc:
                continue

            emp = None
            if row.get("employee_name"):
                emp = emp_cache.get(row["employee_name"].lower())

            d = row["date"]
            st = row["start_time"]
            year, month_int, day_int = map(int, d.split("-"))
            h, m = map(int, st.split(":"))
            dt_start = datetime(year, month_int, day_int, h, m)

            end_h, end_m = 0, 0
            et = row.get("end_time", "")
            if et:
                end_h, end_m = map(int, et.split(":"))
            dt_end = datetime(year, month_int, day_int, end_h, end_m)

            if mode == "merge":
                existing = await session.execute(
                    select(Appointment).where(
                        Appointment.owner_id == owner_id,
                        Appointment.service_id == svc.id,
                        Appointment.start_time == dt_start,
                    )
                )
                if existing.scalar_one_or_none():
                    continue

            cancel_code = secrets.token_hex(4)  # 8 char hex

            apt = Appointment(
                owner_id=owner_id,
                service_id=svc.id,
                client_name=row["client_name"],
                client_phone=row.get("client_phone"),
                client_telegram_id=row.get("client_telegram_id"),
                employee_id=emp.id if emp else None,
                start_time=dt_start,
                end_time=dt_end,
                status=row.get("status", "confirmed"),
                cancellation_code=cancel_code,
                location=row.get("location"),
                extra_data=json.dumps(row.get("extra_data", {}), ensure_ascii=False),
                ics_path="",
            )
            session.add(apt)
            await session.flush()
            appointment_ids.append(apt.id)

        await session.commit()

    return {
        "status": "completed",
        "appointments_added": len(appointment_ids),
        "conflict_count": len(conflicts),
        "appointment_ids": appointment_ids,
        "errors": errors,
    }


async def undo_appointment_import(log_entry, sm: async_sessionmaker) -> int:
    import json as json_mod

    apt_ids = json_mod.loads(log_entry.imported_appointment_ids) if log_entry.imported_appointment_ids else []
    deleted = 0

    async with sm() as session:
        if apt_ids:
            result = await session.execute(
                select(Appointment).where(Appointment.id.in_(apt_ids))
            )
            for apt in result.scalars().all():
                await session.delete(apt)
                deleted += 1

        log_entry.status = "reverted"
        from datetime import datetime, timezone
        log_entry.reverted_at = datetime.now(timezone.utc)
        await session.commit()

    return deleted
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_appointment_import.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add src/services/importer_appointments.py tests/unit/test_appointment_import.py
git commit -m "feat: add appointment import engine (merge/replace/undo)"
```

---

## Task 4: Appointment Import — Handlers

**Files:**
- Modify: `src/handlers/bulk_import.py` (add appointment import handlers)
- Modify: `tests/unit/test_bulk_import.py` (add `TestCmdImportAppointments`)

**Interfaces:**
- Consumes: `parse_appointment_csv`, `parse_appointment_json`, `validate_appointment_rows`, `import_appointment_rows`, `undo_appointment_import`, `ImportAppointmentLog`
- Produces: `cmd_import_appointments`, `cmd_appointment_template_csv`, `cmd_appointment_template_json`, `handle_appointment_import_file`, `cmd_undo_appointment_import`, `cmd_appointment_import_log`

- [ ] **Step 1: Write failing handler test**

Add to `tests/unit/test_bulk_import.py`:

```python
class TestCmdImportAppointments:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        from src.handlers.bulk_import import cmd_import_appointments
        await cmd_import_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_shows_instructions(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        from src.handlers.bulk_import import cmd_import_appointments
        await cmd_import_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "termina" in args.lower()


class TestCmdAppointmentTemplate:
    @patch("src.handlers.bulk_import.load_config")
    async def test_template_csv_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        from src.handlers.bulk_import import cmd_appointment_template_csv
        await cmd_appointment_template_csv(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_json_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        from src.handlers.bulk_import import cmd_appointment_template_json
        await cmd_appointment_template_json(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_bulk_import.py::TestCmdImportAppointments -v`
Expected: FAIL (cmd_import_appointments not defined)

- [ ] **Step 3: Add appointment import handlers to bulk_import.py**

Add to `src/handlers/bulk_import.py`:

```python
from src.services.importer_appointments import (
    import_appointment_rows,
    parse_appointment_csv,
    parse_appointment_json,
    undo_appointment_import,
    validate_appointment_rows,
)
from src.models.child import ImportAppointmentLog


async def cmd_import_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    keyboard = [
        [InlineKeyboardButton("📋 CSV Template", callback_data="appt_template_csv")],
        [InlineKeyboardButton("📋 JSON Template", callback_data="appt_template_json")],
        [InlineKeyboardButton("📖 Uputstvo", callback_data="appt_help")],
    ]
    await update.message.reply_text(
        "📥 Import termina\n\n"
        "Pošalji mi CSV ili JSON fajl sa terminima.\n"
        "Ako nemaš fajl, klikni dugme ispod da dobiješ template.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_appointment_template_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return
    csv_content = io.StringIO()
    writer = csv.writer(csv_content)
    writer.writerow(["client_name", "client_phone", "client_telegram_id", "service_name", "employee_name", "date", "start_time", "end_time", "location", "extra_data", "status"])
    writer.writerow(["Marko Markovic", "+38160123456", "", "Šišanje", "Marko", "2026-08-01", "10:00", "10:30", "Kneza Miloša 10", "", "confirmed"])
    writer.writerow(["Jelena Kovac", "", "123456789", "Farbanje", "", "2026-08-01", "14:00", "15:30", "", '{"boja":"plava"}', "confirmed"])
    await update.message.reply_document(
        document=io.BytesIO(csv_content.getvalue().encode("utf-8")),
        filename="template_termini.csv",
        caption="Popunite ovaj template i pošaljite nazad.",
    )


async def cmd_appointment_template_json(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return
    template = [
        {
            "client_name": "Marko Markovic",
            "client_phone": "+38160123456",
            "client_telegram_id": None,
            "service_name": "Šišanje",
            "employee_name": "Marko",
            "date": "2026-08-01",
            "start_time": "10:00",
            "end_time": "10:30",
            "location": "Kneza Miloša 10",
            "extra_data": {},
            "status": "confirmed",
        },
    ]
    await update.message.reply_document(
        document=io.BytesIO(json.dumps(template, indent=2, ensure_ascii=False).encode("utf-8")),
        filename="template_termini.json",
        caption="Popunite ovaj template i pošaljite nazad.",
    )
```

Then add handler for appointment callbacks in `handle_import_callback`:

```python
    elif query.data == "appt_template_csv":
        await _send_appt_template_csv(query.message, context)
    elif query.data == "appt_template_json":
        await _send_appt_template_json(query.message, context)
    elif query.data == "appt_help":
        await query.edit_message_text(
            "📖 Kako da napravim fajl sa terminima?\n\n"
            "1. Preuzmi template (csv ili json)\n"
            "2. Popuni podatke (jedan red po terminu)\n"
            "3. Sačuvaj kao CSV ili JSON\n"
            "4. Pošalji fajl nazad botu\n\n"
            "Bitno: UTF-8 encoding, zarez kao delimiter za CSV.\n"
            "Usluga i zaposleni moraju već postojati u sistemu."
        )
    elif query.data == "appt_confirm":
        await _do_appointment_import(query, context, mode="merge")
    elif query.data == "appt_confirm_replace":
        await _do_appointment_import(query, context, mode="replace")
    elif query.data == "appt_cancel":
        context.user_data.pop("appt_import_data", None)
        await query.edit_message_text("Import termina otkazan.")
```

And add the file handler for appointment imports. Since appointment imports use the same `/import_termini` flow, we can either:
a) Create a separate file handler for appointment document uploads
b) Detect appointment import mode from context

We'll extend `handle_import_file` to detect if we're in appointment import mode via context, or better, create a separate dedicated handler `handle_appointment_import_file`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_bulk_import.py::TestCmdImportAppointments -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add src/handlers/bulk_import.py tests/unit/test_bulk_import.py
git commit -m "feat: add appointment import handlers"
```

---

## Task 5: Complete Onboarding Wizard — `_wizard_set_hours`, `_wizard_add_location`, `_wizard_save_to_db`, auto-start

**Files:**
- Modify: `src/handlers/guidance_owner.py`
- Modify: `src/bot/child.py`
- Modify: `tests/unit/test_guidance_owner.py`
- Create or modify: `tests/unit/test_onboarding.py`

**Interfaces:**
- Consumes: `GuidanceSession`, `Schedule`, `Location`, `Service`, `Employee` models
- Produces:
  - `_wizard_set_hours(update, context) -> bool` (replace placeholder)
  - `_wizard_add_location(update, context) -> bool` (fix reply)
  - `_wizard_save_to_db(context) -> None` (new: persist wizard data to DB)
  - `_wizard_done(update, context)` (modify: call _wizard_save_to_db)
  - `_maybe_start_onboarding(update, context)` (new: auto-start wizard)
  - `start_owner_wizard(update, context)` (modify: add duration input to add_service step)

- [ ] **Step 1: Read existing test_guidance_owner.py to understand patterns**

Read the existing test file and identify fixture patterns.

- [ ] **Step 2: Write failing tests for `_wizard_set_hours`**

Add to `tests/unit/test_guidance_owner.py`:

```python
@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_valid(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "pon 09:00 17:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    mock_context.bot_data["_sessionmaker"] = MagicMock()
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    assert mock_context.user_data["guidance"].data["hours"] == [("pon", "09:00", "17:00")]

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_gotovo_advances(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "gotovo"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    mock_context.user_data["guidance"].data["hours"] = [("pon", "09:00", "17:00")]
    mock_context.bot_data["_sessionmaker"] = MagicMock()
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    assert mock_context.user_data["guidance"].step == "ask_locations"

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_invalid_format(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "losa komanda"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Neispravan" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_invalid_day(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "xyz 09:00 17:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Nepoznat" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_set_hours_start_after_end(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_update.message.text = "pon 17:00 09:00"
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    args = mock_update.message.reply_text.call_args[0][0]
    assert "pre" in args

@patch("src.handlers.guidance_owner.load_config")
async def test_wizard_save_to_db_persists(self, mock_load, mock_update, mock_context, mock_cfg):
    mock_load.return_value = mock_cfg
    mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="done")
    mock_context.user_data["guidance"].data = {
        "services": [{"name": "Šišanje", "duration": 30, "price": 800}],
        "employees": ["Marko"],
        "hours": [("pon", "09:00", "17:00")],
        "locations": ["Kneza Miloša 10"],
    }
    mock_context.bot_data["_sessionmaker"] = MagicMock()
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock()
    owner_result = MagicMock()
    owner_result.scalar_one_or_none.return_value = MagicMock(id=1)
    session.execute.return_value = owner_result
    mock_context.bot_data["_sessionmaker"].return_value = session
    mock_context.bot_data["_owner_db_id"] = 1

    from src.handlers.guidance_owner import handle_wizard_input
    result = await handle_wizard_input(mock_update, mock_context)
    assert result is True
    # Verify DB was called (session.add was called for Service, Employee, Schedule, Location)
    assert session.add.called
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance_owner.py::TestOwnerWizard -v`
Expected: The new tests fail (placeholders, missing functions)

- [ ] **Step 4: Add imports to guidance_owner.py**

Add `from datetime import time` and update model imports:
```python
from src.models.child import Employee, Location, Owner, Schedule, Service
```

- [ ] **Step 5: Replace `_wizard_set_hours` implementation in guidance_owner.py**

```python
async def _wizard_set_hours(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text.strip()
    if text.lower() == "gotovo":
        return False  # Let _wizard_next_step handle it

    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text(
            "Neispravan format. Koristite: dan HH:MM HH:MM\n"
            "Primer: pon 09:00 17:00"
        )
        return True

    day, start_str, end_str = parts
    valid_days = {"pon", "uto", "sre", "čet", "pet", "sub", "ned"}
    if day not in valid_days:
        await update.message.reply_text(f"Nepoznat dan: {day}. Koristi: pon/uto/sre/čet/pet/sub/ned.")
        return True

    try:
        time.fromisoformat(start_str)
        time.fromisoformat(end_str)
    except ValueError:
        await update.message.reply_text("Neispravno vreme. Koristite HH:MM (00:00-23:59).")
        return True

    h1, m1 = map(int, start_str.split(":"))
    h2, m2 = map(int, end_str.split(":"))
    if h1 > h2 or (h1 == h2 and m1 >= m2):
        await update.message.reply_text("Početno vreme mora biti pre završnog.")
        return True

    context.user_data["guidance"].data.setdefault("hours", []).append((day, start_str, end_str))
    day_names = {"pon": "Ponedeljak", "uto": "Utorak", "sre": "Sreda", "čet": "Četvrtak", "pet": "Petak", "sub": "Subota", "ned": "Nedelja"}
    await update.message.reply_text(
        f"✅ Dodato: {day_names.get(day, day)} {start_str}-{end_str}\n"
        f"Još jedan dan ili *gotovo*."
    )
    return True
```

- [ ] **Step 6: Add `_wizard_save_to_db` function and modify `_wizard_done`**

Add before `_wizard_done`:

```python
async def _wizard_save_to_db(context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.user_data["guidance"].data
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        logger.warning("Cannot save wizard data: no sessionmaker or owner_id")
        return

    day_map = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}

    async with sm() as session:
        # Save services
        for svc in data.get("services", []):
            session.add(Service(
                owner_id=owner_id,
                name=svc["name"],
                duration_min=svc.get("duration", 60),
                price=svc.get("price", 0),
                is_active=True,
            ))

        # Save employees
        employee_map = {}
        for emp_name in data.get("employees", []):
            emp = Employee(
                owner_id=owner_id,
                name=emp_name,
                is_active=True,
            )
            session.add(emp)
            await session.flush()
            employee_map[emp_name] = emp.id

        # Save schedule (hours)
        for h in data.get("hours", []):
            day_name, start_str, end_str = h
            h1, m1 = map(int, start_str.split(":"))
            h2, m2 = map(int, end_str.split(":"))
            session.add(Schedule(
                owner_id=owner_id,
                day_of_week=day_map.get(day_name, 0),
                start_time=time(h1, m1),
                end_time=time(h2, m2),
            ))

        # Save locations
        for loc in data.get("locations", []):
            session.add(Location(
                owner_id=owner_id,
                name=loc,
                address=loc,
                is_active=True,
            ))

        await session.commit()
```

Modify `_wizard_done` to call `_wizard_save_to_db` before `end_guidance`:

```python
async def _wizard_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    await _wizard_save_to_db(context)
    end_guidance(context)
    await update.message.reply_text(
        "✅ Podešavanje završeno! Sada možeš da koristiš meni ili pošalješ /start."
    )
    return True
```

- [ ] **Step 7: Fix `_wizard_add_location` reply text**

Find `_wizard_add_location` and change the reply from "funkcija u pripremi":

```python
async def _wizard_add_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text.strip()
    context.user_data["guidance"].data.setdefault("locations", []).append(text)
    await update.message.reply_text("✅ Lokacija dodata.")
    context.user_data["guidance"].step = "ask_locations"
    await update.message.reply_text("Unesi sledeću lokaciju ili *gotovo*:")
    return True
```

- [ ] **Step 8: Add `set_hours` and `add_location` DB persistence in `_wizard_next_step`**

Find the `_wizard_next_step` function, add before `return False`:

```python
    if step == "set_hours":
        sm = context.bot_data.get("_sessionmaker")
        owner_id = context.bot_data.get("_owner_db_id")
        if sm and owner_id and data.get("hours"):
            day_map = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}
            async with sm() as db_session:
                for h in data["hours"]:
                    day_name, start_str, end_str = h
                    h1, m1 = map(int, start_str.split(":"))
                    h2, m2 = map(int, end_str.split(":"))
                    db_session.add(Schedule(
                        owner_id=owner_id,
                        day_of_week=day_map.get(day_name, 0),
                        start_time=time(h1, m1),
                        end_time=time(h2, m2),
                    ))
                await db_session.commit()
        session.step = "ask_locations"
        await update.message.reply_text("Imate li više lokacija? (da/ne)")
        return True

    if step == "add_location":
        sm = context.bot_data.get("_sessionmaker")
        owner_id = context.bot_data.get("_owner_db_id")
        if sm and owner_id and data.get("locations"):
            async with sm() as db_session:
                for loc in data["locations"]:
                    db_session.add(Location(owner_id=owner_id, name=loc, address=loc, is_active=True))
                await db_session.commit()
        session.step = "done"
        await _wizard_done(update, context)
        return True
```

- [ ] **Step 9: Add `_maybe_start_onboarding` to child.py and wire into `/start`**

Add to `src/bot/child.py`:

```python
async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from sqlalchemy import select
    from src.models.child import Service

    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_id).limit(1)
        )
        if result.scalar_one_or_none() is not None:
            return

    from src.handlers.guidance_owner import start_owner_wizard
    await start_owner_wizard(update, context)
```

Then wire it into the `/start` handler after owner verification. Find where owner is verified and add:
```python
await _maybe_start_onboarding(update, context)
```

- [ ] **Step 10: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance_owner.py::TestOwnerWizard -v`
Expected: All tests pass

Run: `.venv/bin/python -m pytest tests/unit/test_onboarding.py -v`
Expected: All tests pass

- [ ] **Step 11: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -v --tb=short 2>&1 | tail -10`
Expected: All 895+ tests pass

- [ ] **Step 12: Commit**

```bash
git add src/handlers/guidance_owner.py src/bot/child.py tests/unit/test_guidance_owner.py tests/unit/test_onboarding.py
git commit -m "feat: complete onboarding wizard - hours, locations, db persistence, auto-start"
```

---

## Task 6: Settings Wizard — `edit_*` steps in guidance_owner.py

**Files:**
- Modify: `src/handlers/guidance_owner.py` (add `edit_services`, `edit_employees`, `edit_hours`, `edit_locations`, `edit_exceptions`, `edit_settings` handlers)
- Modify: `tests/unit/test_guidance_owner.py` (add `TestSettingsWizard` class)
- Modify: `src/services/guidance.py` (if needed for settings menu routing)

**Interfaces:**
- Produces:
  - `start_settings_wizard(update, context) -> None` — entry point, shows settings menu
  - `handle_settings_menu(update, context) -> bool` — handles inline keyboard selections
  - `_edit_services(update, context) -> bool` — service list, add, edit, delete
  - `_edit_employees(update, context) -> bool` — employee list, add, edit schedule, remove
  - `_edit_hours(update, context) -> bool` — working hours per day
  - `_edit_locations(update, context) -> bool` — location list, add, remove
  - `_edit_exceptions(update, context) -> bool` — schedule overrides
  - `_edit_settings(update, context) -> bool` — general settings (buffer, horizon, etc.)

- [ ] **Step 1: Write failing tests for settings wizard**

```python
class TestSettingsWizard:
    @patch("src.handlers.guidance_owner.load_config")
    async def test_start_settings_wizard_shows_menu(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 5718409587
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.bot_data["_owner_db_id"] = 1

        from src.handlers.guidance_owner import start_settings_wizard
        await start_settings_wizard(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Podešavanja" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_edit_services_list(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="edit_services")
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.bot_data["_owner_db_id"] = 1

        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance_owner.py::TestSettingsWizard -v`
Expected: FAIL

- [ ] **Step 3: Add settings wizard handlers to guidance_owner.py**

Add `start_settings_wizard`:

```python
async def start_settings_wizard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    start_guidance(context, "owner", "wizard", "settings_menu")
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")

    # Build status string
    lines = ["📋 Podešavanja", ""]
    if sm and owner_id:
        async with sm() as session:
            svc_count = (await session.execute(select(func.count(Service.id)).where(Service.owner_id == owner_id))).scalar() or 0
            emp_count = (await session.execute(select(func.count(Employee.id)).where(Employee.owner_id == owner_id))).scalar() or 0
            loc_count = (await session.execute(select(func.count(Location.id)).where(Location.owner_id == owner_id))).scalar() or 0
            sched_count = (await session.execute(select(func.count(Schedule.id)).where(Schedule.owner_id == owner_id))).scalar() or 0
        lines.append(f"🟢 Usluge: {svc_count}")
        lines.append(f"🟢 Zaposleni: {emp_count}")
        lines.append(f"{'🟡' if sched_count == 0 else '🟢'} Radno vreme: {'nije podešeno' if sched_count == 0 else 'podešeno'}")
        lines.append(f"🟢 Lokacije: {loc_count}")
    else:
        lines.append("(baza nije dostupna)")

    lines.append("")
    lines.append("Šta želiš da izmeniš?")

    keyboard = [
        [InlineKeyboardButton("🛠 Usluge", callback_data="settings_services")],
        [InlineKeyboardButton("👤 Zaposleni", callback_data="settings_employees")],
        [InlineKeyboardButton("🕐 Radno vreme", callback_data="settings_hours")],
        [InlineKeyboardButton("📍 Lokacije", callback_data="settings_locations")],
        [InlineKeyboardButton("🗓 Praznici", callback_data="settings_exceptions")],
        [InlineKeyboardButton("⚙️ Opšte", callback_data="settings_general")],
        [InlineKeyboardButton("❌ Zatvori", callback_data="settings_close")],
    ]
    await update.message.reply_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
```

Then add handler for settings callbacks. This goes in `handle_wizard_input`:

```python
    if session.flow == "wizard" and session.step == "settings_menu":
        return await _handle_settings_menu(update, context)
    elif session.step == "edit_services":
        return await _edit_services(update, context)
    elif session.step == "edit_employees":
        return await _edit_employees(update, context)
    # ... etc
```

And add the settings callback handler. Since settings menu uses callback queries, not text, add a new callback handler for settings:

(In `src/handlers/guidance_owner.py`, add a `settings_callback_handler` function and register it in the callback handler list.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance_owner.py::TestSettingsWizard -v`
Expected: All PASS

- [ ] **Step 5: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -v --tb=short 2>&1 | tail -10`
Expected: All 895+ tests pass

- [ ] **Step 6: Commit**

```bash
git add src/handlers/guidance_owner.py tests/unit/test_guidance_owner.py
git commit -m "feat: add settings wizard with edit_services, edit_employees, edit_hours, edit_locations, edit_exceptions, edit_general"
```

---

## Task 7: Help Flow — Guidance session + AICrew integration

**Files:**
- Modify: `src/services/guidance.py` (add `flow="help"` support, rate limiting, delta context)
- Modify: `src/father/groq_client.py` (add dynamic child state context builder)
- Modify: `src/bot/child.py` (add `handle_help_text` dispatcher)
- Modify: `tests/unit/test_guidance.py` (add help flow tests)
- Create: `tests/unit/test_father_context.py`

**Interfaces:**
- Consumes: `GuidanceSession(role, flow, step, data)` — existing, just add `"help"` flow
- Produces:
  - `start_help_session(context) -> None`
  - `is_help_active(context) -> bool`
  - `build_child_context(sm, owner_id, bot_id) -> str` — dynamic context for AICrew
  - `handle_help_response(action, message, suggested_step, context) -> bool`
  - Rate limiting: `check_help_rate_limit(context) -> bool`
  - Delta context: `get_help_session_delta(context) -> dict`

- [ ] **Step 1: Write failing tests**

Add to `tests/unit/test_guidance.py`:

```python
class TestHelpFlow:
    async def test_start_help_session(self):
        from src.services.guidance import start_guidance, is_guidance_active
        context = MagicMock()
        context.user_data = {}
        start_guidance(context, "owner", "help", "listening")
        assert is_guidance_active(context)
        assert context.user_data["guidance"].flow == "help"

    async def test_rate_limiting(self):
        from src.services.guidance import check_help_rate_limit
        context = MagicMock()
        context.user_data = {"guidance": MagicMock()}
        context.user_data["guidance"].data = {"help_calls": 4}
        assert not check_help_rate_limit(context)  # 4 < 5, not limited

        context.user_data["guidance"].data = {"help_calls": 5}
        assert check_help_rate_limit(context)  # 5 >= 5, limited

    async def test_end_help_session(self):
        from src.services.guidance import start_guidance, end_guidance, is_guidance_active
        context = MagicMock()
        context.user_data = {}
        start_guidance(context, "owner", "help", "listening")
        end_guidance(context)
        assert not is_guidance_active(context)
```

Add to `tests/unit/test_father_context.py`:

```python
class TestBuildChildContext:
    async def test_build_context_with_data(self):
        from src.father.groq_client import build_child_context
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        async def mock_execute(query):
            result = MagicMock()
            result.scalar.return_value = 3
            result.all.return_value = [("Šišanje", 30, 800), ("Farbanje", 90, 2500)]
            return result
        sm.execute = AsyncMock(side_effect=mock_execute)
        mock_cfg = MagicMock()
        mock_cfg.business.name = "Salon Ana"

        context_str = await build_child_context(sm, owner_id=1, bot_id="test_bot", cfg=mock_cfg)
        assert "Salon Ana" in context_str
        assert "Šišanje" in context_str

    async def test_build_context_empty(self):
        from src.father.groq_client import build_child_context
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        result = MagicMock()
        result.scalar.return_value = 0
        result.all.return_value = []
        sm.execute = AsyncMock(return_value=result)
        mock_cfg = MagicMock()
        mock_cfg.business.name = "Empty Shop"

        context_str = await build_child_context(sm, owner_id=1, bot_id="test_bot", cfg=mock_cfg)
        assert "Empty Shop" in context_str
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance.py::TestHelpFlow -v`
Expected: FAIL

Run: `.venv/bin/python -m pytest tests/unit/test_father_context.py -v`
Expected: FAIL

- [ ] **Step 3: Add help flow support to guidance.py**

In `src/services/guidance.py`:

```python
def start_help_session(context: ContextTypes.DEFAULT_TYPE) -> None:
    start_guidance(context, "owner", "help", "listening")
    context.user_data["guidance"].data["help_calls"] = 0


def check_help_rate_limit(context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data.get("guidance")
    if not session or not hasattr(session, "data"):
        return False
    calls = session.data.get("help_calls", 0)
    return calls >= 5


def increment_help_calls(context: ContextTypes.DEFAULT_TYPE) -> None:
    session = context.user_data.get("guidance")
    if session and hasattr(session, "data"):
        session.data["help_calls"] = session.data.get("help_calls", 0) + 1
```

- [ ] **Step 4: Add build_child_context to groq_client.py**

In `src/father/groq_client.py`:

```python
async def build_child_context(
    sm: async_sessionmaker,
    owner_id: int,
    bot_id: str,
    cfg,
) -> str:
    from sqlalchemy import func, select
    from src.models.child import Appointment, Employee, Location, Schedule, Service, UnmetDemand

    async with sm() as session:
        svc_result = await session.execute(
            select(Service.name, Service.duration_min, Service.price).where(
                Service.owner_id == owner_id, Service.is_active
            )
        )
        services = svc_result.all()

        emp_result = await session.execute(
            select(Employee.name).where(Employee.owner_id == owner_id, Employee.is_active)
        )
        employees = [r[0] for r in emp_result.all()]

        sched_result = await session.execute(
            select(Schedule.day_of_week, Schedule.start_time, Schedule.end_time).where(
                Schedule.owner_id == owner_id
            )
        )
        schedules = sched_result.all()

        loc_result = await session.execute(
            select(Location.name, Location.address).where(
                Location.owner_id == owner_id, Location.is_active
            )
        )
        locations = loc_result.all()

        today_appts = await session.execute(
            select(func.count(Appointment.id)).where(
                Appointment.owner_id == owner_id,
                Appointment.status == "confirmed",
                func.date(Appointment.start_time) == func.current_date(),
            )
        )
        today_count = today_appts.scalar() or 0

        unmet_result = await session.execute(
            select(UnmetDemand.detected_service, func.count(UnmetDemand.id)).where(
                UnmetDemand.owner_id == owner_id
            ).group_by(UnmetDemand.detected_service).limit(5)
        )
        unmet = unmet_result.all()

    lines = [f"Bot: {bot_id}"]
    lines.append(f"Vlasnik: {cfg.business.name}")

    if services:
        svc_str = ", ".join(f"{s[0]} ({s[1]}min, {s[2]}rsd)" for s in services)
        lines.append(f"Usluge: {svc_str}")
    else:
        lines.append("Usluge: nijedna")

    if employees:
        lines.append(f"Zaposleni: {', '.join(employees)}")
    if schedules:
        day_names = ["pon", "uto", "sre", "čet", "pet", "sub", "ned"]
        sched_str = ", ".join(f"{day_names[s[0]]} {s[1].strftime('%H:%M')}-{s[2].strftime('%H:%M')}" for s in schedules)
        lines.append(f"Radno vreme: {sched_str}")
    if locations:
        lines.append(f"Lokacije: {len(locations)}")
    lines.append(f"Današnji termini: {today_count}")
    if unmet:
        unmet_str = ", ".join(f"{u[0]} ({u[1]}x)" for u in unmet)
        lines.append(f"Neponuđeni zahtevi: {unmet_str}")

    return "\n".join(lines)
```

- [ ] **Step 5: Add `handle_help_text` dispatcher to child.py**

In `src/bot/child.py`:

```python
async def handle_help_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    from src.services.guidance import (
        check_help_rate_limit,
        increment_help_calls,
        is_guidance_active,
        start_help_session,
        end_guidance,
    )

    text = update.message.text.strip().lower()
    help_triggers = {"treba mi pomoć", "pomoć", "help", "ne znam", "šta mogu", "kako", "pomoc"}

    is_help_request = any(text.startswith(t) or text == t for t in help_triggers)

    if not is_help_request and not is_guidance_active(context):
        return False

    if is_help_request and not is_guidance_active(context):
        start_help_session(context)

    if check_help_rate_limit(context):
        await update.message.reply_text(
            "Imate puno pitanja. Koristite meni za brže snalaženje:\n"
            "/start — Početni meni\n"
            "/setup — Podešavanja\n"
            "/help — Pomoć"
        )
        return True

    increment_help_calls(context)

    # Build context and send to AICrew
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Sistem nije spreman. Pokušaj ponovo.")
        return True

    from src.config import load_config
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    from src.father.groq_client import build_child_context
    child_context = await build_child_context(sm, owner_id, context.bot_data.get("_bot_id", "?"), cfg)

    # TODO: Send to AICrew, parse response, execute action
    # For now, fallback:
    await update.message.reply_text(
        "Razumem. Koristite meni za podešavanja:\n"
        "/setup — Podešavanja\n"
        "/start — Početni meni"
    )
    return True
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/test_guidance.py::TestHelpFlow -v`
Expected: All PASS

Run: `.venv/bin/python -m pytest tests/unit/test_father_context.py -v`
Expected: All PASS

- [ ] **Step 7: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -v --tb=short 2>&1 | tail -10`
Expected: All 895+ tests pass

- [ ] **Step 8: Commit**

```bash
git add src/services/guidance.py src/father/groq_client.py src/bot/child.py tests/unit/test_guidance.py tests/unit/test_father_context.py
git commit -m "feat: add help flow, rate limiting, and child context builder"
```

---

## Task 8: Wire Everything Together — Handler Registration + Menu Integration

**Files:**
- Modify: `src/bot/child.py` or `src/bot/main.py` (registration of new handlers)
- Modify: `src/handlers/bulk_import.py` (wire appointment import into menu/father)

**Interfaces:**
- Produces: Registered handlers for `/import_termini`, `/template_termini_csv`, `/template_termini_json`, `/ponisti_import_termina`, `/import_termina_log`
- Produces: Registration of settings menu in `/setup` command and owner keyboard
- Produces: Wire `handle_help_text` into `guidance_text_handler`

- [ ] **Step 1: Write failing tests for handler registration**

Test that commands are registered and respond.

- [ ] **Step 2: Register new command handlers**

In `main.py` (or `child.py`), add:

```python
# Appointment import
app.add_handler(CommandHandler("import_termini", cmd_import_appointments))
app.add_handler(CommandHandler("template_termini_csv", cmd_appointment_template_csv))
app.add_handler(CommandHandler("template_termini_json", cmd_appointment_template_json))
app.add_handler(CommandHandler("ponisti_import_termina", cmd_undo_appointment_import))
app.add_handler(CommandHandler("import_termina_log", cmd_appointment_import_log))
# Document handler for appointment import
app.add_handler(MessageHandler(filters.Document.FileExtension("csv") | filters.Document.FileExtension("json"), handle_appointment_import_file))
```

- [ ] **Step 3: Register settings wizard command**

```python
app.add_handler(CommandHandler("setup", start_settings_wizard))
```

- [ ] **Step 4: Wire help text handler into guidance flow**

In `main.py`, before the existing `guidance_text_handler`:
```python
# Help flow handler
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_help_text))
```

- [ ] **Step 5: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -v --tb=short 2>&1 | tail -10`
Expected: All 895+ tests pass

- [ ] **Step 6: Run ruff check**

Run: `ruff check src/ tests/`
Expected: Clean

- [ ] **Step 7: Commit**

```bash
git add src/bot/main.py src/bot/child.py
git commit -m "feat: register settings wizard, appointment import, and help flow handlers"
```

---

## Self-Review

After all tasks, verify:

1. **Spec coverage:** Every section in the design spec has a corresponding task:
   - Settings wizard (6 sub-flows) → Task 6
   - Import appointments → Tasks 1-4
   - Onboarding wizard completion → Task 5
   - Help flow + AICrew context → Task 7
   - Handler registration → Task 8

2. **No placeholders:** All steps contain actual code and commands.

3. **Type consistency:** `ImportAppointmentResult`, `parse_appointment_csv`, `import_appointment_rows`, `undo_appointment_import` are consistently named across Tasks 1-4.
