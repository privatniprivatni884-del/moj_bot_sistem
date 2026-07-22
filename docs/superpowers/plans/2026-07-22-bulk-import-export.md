# Bulk Import / Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement CSV/JSON bulk import of employees + schedule + services, export, template download, import log, and undo.

**Architecture:** `src/services/importer.py` handles parsing/validation/import logic; `src/handlers/bulk_import.py` contains all Telegram command handlers + file handler; `src/models/child.py` gets `ImportLog` model.

**Tech Stack:** Python, python-telegram-bot v20+, SQLAlchemy async, CSV stdlib, json stdlib

## Global Constraints

- All tests must pass before moving to next task
- ruff check must pass on all modified files
- Existing tests must remain green (323 tests baseline)
- Owner-only commands guard via `_get_owner_id(context)`
- Test owner ID in tests: `5718409587` for command tests, `8855637769` for config tests

---

### Task 1: ImportLog Model

**Files:**
- Modify: `src/models/child.py` (add `ImportLog` class)
- Test: `tests/unit/test_models.py` (add `TestImportLog` class)

**Interfaces:**
- Produces: `ImportLog` model with fields: owner_id, filename, format, mode, strict_mode, status, total_rows, imported_employees, imported_schedules, imported_services, imported_employee_ids, imported_schedule_ids, error_count, errors_json, reverted_at

- [ ] **Step 1: Write the failing model test**

Add to `tests/unit/test_models.py` after existing blacklist test:

```python
class TestImportLog:
    async def test_create(self, session):
        log = ImportLog(
            owner_id=1,
            filename="employees.csv",
            format="csv",
            mode="merge",
            strict_mode=True,
            status="completed",
            total_rows=5,
            imported_employees=3,
            imported_schedules=12,
            imported_services=4,
            imported_employee_ids='[1,2,3]',
            imported_schedule_ids='[10,11,12]',
            error_count=0,
            errors_json='[]',
        )
        session.add(log)
        await session.commit()
        assert log.id is not None
        assert log.filename == "employees.csv"
```

Also add `from src.models.child import ImportLog` to the imports.

- [ ] **Step 2: Run model test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_models.py::TestImportLog -v`
Expected: FAIL (ImportLog not defined)

- [ ] **Step 3: Add ImportLog model to child.py**

Add after `Blacklist` class:

```python
class ImportLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")
    strict_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_employees: Mapped[int] = mapped_column(Integer, default=0)
    imported_schedules: Mapped[int] = mapped_column(Integer, default=0)
    imported_services: Mapped[int] = mapped_column(Integer, default=0)
    imported_employee_ids: Mapped[str] = mapped_column(Text, default="")
    imported_schedule_ids: Mapped[str] = mapped_column(Text, default="")
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
```

Also add `ImportLog` to the module's `__init__.py` if needed (check if existing models are exported there). Usually not needed — tests import directly.

- [ ] **Step 4: Run model test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_models.py::TestImportLog -v`
Expected: PASS

- [ ] **Step 5: Commit**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_models.py src/models/child.py && git commit -m "feat: add ImportLog model for bulk import tracking"`

---

### Task 2: Importer Service — Parser + Validator

**Files:**
- Create: `src/services/importer.py`
- Test: `tests/unit/test_importer.py`

**Interfaces:**
- Consumes: `ImportLog` model, `Employee`, `EmployeeSchedule`, `EmployeeService`, `Service` models
- Produces:
  - `parse_csv(content: str) -> list[dict]` — parsira CSV string u listu dict-ova
  - `parse_json(content: str) -> list[dict]` — parsira JSON string u listu dict-ova
  - `ImportRow` (TypedDict) — `name`, `telegram_id` (int|None), `phone`, `schedule` (list), `services` (list)
  - `ImportError` (TypedDict) — `row`, `field`, `value`, `message`, `hint`
  - `validate_rows(rows: list[dict], owner_id: int, sm) -> tuple[list[dict], list[ImportError]]` — validira sve redove, vraća (validni, greške)

- [ ] **Step 1: Write the failing parser test**

```python
# tests/unit/test_importer.py
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from src.services.importer import (
    ImportError,
    parse_csv,
    parse_json,
    validate_rows,
)


CSV_VALID = """name,telegram_id,phone,day,start_time,end_time,services
Marko,,,0,09:00,17:00,šišanje
Marko,,,1,09:00,17:00,šišanje
Jelena,123456789,,2,10:00,18:00,šišanje,farbanje"""

CSV_MISSING_NAME = """name,telegram_id,phone,day,start_time,end_time,services
,,,0,09:00,17:00,šišanje"""

CSV_INVALID_DAY = """name,telegram_id,phone,day,start_time,end_time,services
Marko,,,7,09:00,17:00,šišanje"""

CSV_INVALID_TIME = """name,telegram_id,phone,day,start_time,end_time,services
Marko,,,0,25:00,17:00,šišanje"""

CSV_END_BEFORE_START = """name,telegram_id,phone,day,start_time,end_time,services
Marko,,,0,17:00,09:00,šišanje"""

CSV_INVALID_TG_ID = """name,telegram_id,phone,day,start_time,end_time,services
Marko,abc,,0,09:00,17:00,šišanje"""

JSON_VALID = json.dumps([
    {
        "name": "Marko",
        "telegram_id": None,
        "phone": "",
        "services": ["šišanje"],
        "schedule": [
            {"day": 0, "start_time": "09:00", "end_time": "17:00"},
            {"day": 1, "start_time": "09:00", "end_time": "17:00"},
        ],
    },
    {
        "name": "Jelena",
        "telegram_id": 123456789,
        "phone": "",
        "services": ["šišanje", "farbanje"],
        "schedule": [
            {"day": 2, "start_time": "10:00", "end_time": "18:00"},
        ],
    },
])

JSON_MISSING_NAME = json.dumps([
    {
        "name": "",
        "telegram_id": None,
        "services": [],
        "schedule": [],
    }
])


class TestParseCSV:
    async def test_parse_valid_csv(self):
        rows = parse_csv(CSV_VALID)
        assert len(rows) == 3
        assert rows[0]["name"] == "Marko"
        assert rows[0]["day"] == 0
        assert rows[0]["start_time"] == "09:00"
        assert rows[0]["services"] == ["šišanje"]
        assert rows[1]["name"] == "Marko"
        assert rows[1]["day"] == 1

    async def test_parse_csv_empty_content(self):
        rows = parse_csv("name,telegram_id,phone,day,start_time,end_time,services")
        assert rows == []


class TestParseJSON:
    async def test_parse_valid_json(self):
        rows = parse_json(JSON_VALID)
        assert len(rows) == 2
        assert rows[0]["name"] == "Marko"
        assert rows[1]["name"] == "Jelena"
        assert rows[0]["schedule"][0]["day"] == 0

    async def test_parse_json_empty(self):
        rows = parse_json("[]")
        assert rows == []

    async def test_parse_json_invalid(self):
        with pytest.raises(ValueError, match="Nevalidan JSON format"):
            parse_json("not json")


class TestValidateRows:
    @pytest.fixture
    def mock_sm(self):
        sm = MagicMock()
        return sm

    async def test_valid_rows_pass(self, mock_sm):
        rows = parse_csv(CSV_VALID)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) == 0
        assert len(valid) == 3

    async def test_missing_name(self, mock_sm):
        rows = parse_csv(CSV_MISSING_NAME)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("Ime je obavezno" in e["message"] for e in errors)

    async def test_invalid_day(self, mock_sm):
        rows = parse_csv(CSV_INVALID_DAY)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("Dan mora biti" in e["message"] for e in errors)

    async def test_invalid_time(self, mock_sm):
        rows = parse_csv(CSV_INVALID_TIME)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("HH:MM" in e["message"] for e in errors)

    async def test_end_before_start(self, mock_sm):
        rows = parse_csv(CSV_END_BEFORE_START)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("posle" in e["message"] for e in errors)

    async def test_invalid_telegram_id(self, mock_sm):
        rows = parse_csv(CSV_INVALID_TG_ID)
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("broj" in e["message"] for e in errors)

    async def test_unknown_service(self, mock_sm):
        rows = [{
            "name": "Test",
            "telegram_id": None,
            "phone": "",
            "services": ["nepostojeca_usluga"],
            "schedule": [{"day": 0, "start_time": "09:00", "end_time": "17:00"}],
        }]
        valid, errors = await validate_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("ne postoji" in e["message"] for e in errors)
```

- [ ] **Step 2: Run parser test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_importer.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Write importer service implementation**

Create `src/services/importer.py`:

```python
from __future__ import annotations

import csv
import json
import logging
import re
from datetime import time
from io import StringIO
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from src.models.child import Employee, EmployeeSchedule, EmployeeService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

logger = logging.getLogger(__name__)

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        row = {k.strip(): v.strip() if v else "" for k, v in row.items()}
        day_str = row.get("day", "").strip()
        services_str = row.get("services", "").strip()
        parsed = {
            "name": row.get("name", "").strip(),
            "telegram_id": row.get("telegram_id", "").strip() or None,
            "phone": row.get("phone", "").strip(),
            "day": int(day_str) if day_str.isdigit() else day_str,
            "start_time": row.get("start_time", "").strip(),
            "end_time": row.get("end_time", "").strip(),
            "services": [s.strip() for s in services_str.split(",") if s.strip()] if services_str else [],
        }
        rows.append(parsed)
    return rows


def parse_json(content: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise ValueError("Nevalidan JSON format.")
    if not isinstance(data, list):
        raise ValueError("JSON mora biti niz objekata.")
    rows = []
    for item in data:
        services = item.get("services") or []
        schedule = item.get("schedule") or []
        if not schedule:
            rows.append({
                "name": item.get("name", ""),
                "telegram_id": item.get("telegram_id"),
                "phone": item.get("phone", ""),
                "day": None,
                "start_time": None,
                "end_time": None,
                "services": services if isinstance(services, list) else [],
            })
        else:
            for sched in schedule:
                rows.append({
                    "name": item.get("name", ""),
                    "telegram_id": item.get("telegram_id"),
                    "phone": item.get("phone", ""),
                    "day": sched.get("day"),
                    "start_time": sched.get("start_time"),
                    "end_time": sched.get("end_time"),
                    "services": services if isinstance(services, list) else [],
                })
    return rows


def _validate_time(val: str, field: str, row_idx: int) -> list[dict]:
    errors = []
    if not val:
        errors.append({
            "row": row_idx, "field": field, "value": val,
            "message": f"Vreme je obavezno.",
            "hint": "Unesi HH:MM format (npr. 09:00)",
        })
    elif not TIME_RE.match(val):
        errors.append({
            "row": row_idx, "field": field, "value": val,
            "message": f"Format vremena mora biti HH:MM (00:00-23:59).",
            "hint": "Primer: 09:00 ili 17:30",
        })
    return errors


async def validate_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
) -> tuple[list[dict[str, Any]], list[dict]]:
    all_errors: list[dict] = []

    async with sm() as session:
        result = await session.execute(
            select(Service.name).where(
                Service.owner_id == owner_id, Service.is_active
            )
        )
        known_services = {row[0].lower() for row in result.all()}

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[dict] = []

        if not row.get("name"):
            errors.append({
                "row": row_num, "field": "name", "value": row.get("name", ""),
                "message": "Ime je obavezno.",
                "hint": "Unesi ime zaposlenog.",
            })

        tg = row.get("telegram_id")
        if tg is not None:
            try:
                tg_str = str(tg)
                if tg_str and not tg_str.lstrip("-").isdigit():
                    errors.append({
                        "row": row_num, "field": "telegram_id", "value": str(tg),
                        "message": "Telegram ID mora biti broj.",
                        "hint": "Unesi brojčani ID (vidi u Telegram-u).",
                    })
            except (ValueError, TypeError):
                errors.append({
                    "row": row_num, "field": "telegram_id", "value": str(tg),
                    "message": "Telegram ID mora biti broj.",
                    "hint": "Unesi brojčani ID.",
                })

        day = row.get("day")
        if day is not None:
            try:
                day_int = int(day)
                if day_int < 0 or day_int > 6:
                    errors.append({
                        "row": row_num, "field": "day", "value": str(day),
                        "message": "Dan mora biti broj 0-6 (0=ponedeljak, 6=nedelja).",
                        "hint": "Koristi broj: 0=pon, 1=uto, 2=sre, 3=čet, 4=pet, 5=sub, 6=ned",
                    })
            except (ValueError, TypeError):
                errors.append({
                    "row": row_num, "field": "day", "value": str(day),
                    "message": "Dan mora biti broj.",
                    "hint": "Koristi broj 0-6.",
                })

        errors.extend(_validate_time(row.get("start_time", ""), "start_time", row_num))
        errors.extend(_validate_time(row.get("end_time", ""), "end_time", row_num))

        st = row.get("start_time", "")
        et = row.get("end_time", "")
        if st and et and TIME_RE.match(st) and TIME_RE.match(et):
            h1, m1 = map(int, st.split(":"))
            h2, m2 = map(int, et.split(":"))
            if h1 > h2 or (h1 == h2 and m1 >= m2):
                errors.append({
                    "row": row_num, "field": "end_time", "value": et,
                    "message": "Krajnje vreme mora biti posle početnog.",
                    "hint": f"start={st}, end={et} — zameni vrednosti.",
                })

        svc_list = row.get("services", [])
        if svc_list and known_services:
            for svc in svc_list:
                if svc.lower() not in known_services:
                    errors.append({
                        "row": row_num, "field": "services", "value": svc,
                        "message": f"Usluga '{svc}' ne postoji u ponudi.",
                        "hint": "Proveri ponudu: /start → 📋 Usluge",
                    })

        if errors:
            all_errors.extend(errors)

    valid_rows = [r for i, r in enumerate(rows) if not any(
        e["row"] == i + 1 for e in all_errors
    )]

    return valid_rows, all_errors
```

- [ ] **Step 4: Run parser test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_importer.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_importer.py src/services/importer.py && git commit -m "feat: add import parser and validator service"`

---

### Task 3: Importer Service — Import Engine (Merge, Replace, Strict, Lenient)

**Files:**
- Modify: `src/services/importer.py` (add `import_rows`, `undo_import`, `export_employees`)
- Modify: `tests/unit/test_importer.py` (add `TestImportEngine` class)

**Interfaces:**
- Produces:
  - `import_rows(rows, owner_id, sm, mode="merge", strict=True, sessionmaker) -> ImportResult`
  - `ImportResult` TypedDict: `{"status", "employees_added", "schedules_added", "employee_ids", "schedule_ids", "errors"}`
  - `undo_import(log_entry, sm) -> int` — vraća broj vraćenih zaposlenih
  - `export_employees(owner_id, sm, format="csv") -> str` — vraća string content

- [ ] **Step 1: Write the failing import engine test**

Add to `tests/unit/test_importer.py`:

```python
class TestImportEngine:
    async def test_import_valid_rows(self):
        from src.services.importer import import_rows
        rows = [
            {
                "name": "NoviRadnik", "telegram_id": None, "phone": "",
                "day": 0, "start_time": "09:00", "end_time": "17:00",
                "services": [],
            },
        ]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        sm.execute = AsyncMock()
        sm.execute.return_value.scalar_one_or_none.return_value = None
        sm.execute.return_value.scalars.return_value.all.return_value = []
        sm.execute.return_value.all.return_value = []

        result = await import_rows(rows, owner_id=1, sm=sm, mode="merge", strict=True)
        assert result["status"] == "completed"

    async def test_import_lenient_skips_bad_rows(self):
        from src.services.importer import import_rows
        rows = [
            {"name": "Dobar", "telegram_id": None, "phone": "",
             "day": 0, "start_time": "09:00", "end_time": "17:00", "services": []},
            {"name": "", "telegram_id": None, "phone": "",
             "day": 0, "start_time": "09:00", "end_time": "17:00", "services": []},
        ]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        sm.execute = AsyncMock()
        sm.execute.return_value.scalar_one_or_none.return_value = None
        sm.execute.return_value.scalars.return_value.all.return_value = []
        sm.execute.return_value.all.return_value = []

        result = await import_rows(rows, owner_id=1, sm=sm, mode="merge", strict=False)
        assert result["status"] == "completed"

    async def test_import_strict_aborts_on_any_error(self):
        from src.services.importer import import_rows
        rows = [
            {"name": "Dobar", "telegram_id": None, "phone": "",
             "day": 0, "start_time": "09:00", "end_time": "17:00", "services": []},
            {"name": "", "telegram_id": None, "phone": "",
             "day": 0, "start_time": "09:00", "end_time": "17:00", "services": []},
        ]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        sm.execute = AsyncMock()
        sm.execute.return_value.scalar_one_or_none.return_value = None
        sm.execute.return_value.scalars.return_value.all.return_value = []
        sm.execute.return_value.all.return_value = []

        result = await import_rows(rows, owner_id=1, sm=sm, mode="merge", strict=True)
        assert result["status"] == "aborted"

    async def test_undo_merge(self):
        from src.services.importer import undo_import
        log = MagicMock()
        log.mode = "merge"
        log.imported_employee_ids = "[1, 2]"
        log.imported_schedule_ids = "[10, 11, 12]"
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = sm
        sm.execute = AsyncMock()
        sm.execute.return_value.scalars.return_value.all.return_value = [MagicMock(), MagicMock()]

        count = await undo_import(log, sm)
        assert count == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_importer.py::TestImportEngine -v`
Expected: FAIL (import_rows not defined)

- [ ] **Step 3: Add import engine functions to importer.py**

Add to `src/services/importer.py`:

```python
from typing import Any, TypedDict
from src.models.child import Employee, EmployeeSchedule, EmployeeService, Service


class ImportResult(TypedDict, total=False):
    status: str
    employees_added: int
    schedules_added: int
    services_added: int
    employee_ids: list[int]
    schedule_ids: list[int]
    errors: list[dict]


def _group_rows(rows: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        name = row["name"]
        if name not in grouped:
            grouped[name] = []
        grouped[name].append(row)
    return grouped


async def import_rows(
    rows: list[dict[str, Any]],
    owner_id: int,
    sm: async_sessionmaker,
    mode: str = "merge",
    strict: bool = True,
) -> ImportResult:
    valid, errors = await validate_rows(rows, owner_id, sm)

    if strict and errors:
        return {"status": "aborted", "errors": errors, "employees_added": 0, "schedules_added": 0, "employee_ids": [], "schedule_ids": []}

    grouped = _group_rows(valid if not strict else rows)
    employee_ids: list[int] = []
    schedule_ids: list[int] = []

    async with sm() as session:
        if mode == "replace":
            existing = await session.execute(
                select(Employee).where(Employee.owner_id == owner_id, Employee.is_active)
            )
            for emp in existing.scalars().all():
                emp.is_active = False

        for name, name_rows in grouped.items():
            first = name_rows[0]
            tg_id = first.get("telegram_id")
            phone = first.get("phone", "")

            if mode == "merge" and tg_id:
                dup = await session.execute(
                    select(Employee).where(
                        Employee.owner_id == owner_id,
                        Employee.telegram_id == tg_id,
                        Employee.is_active,
                    )
                )
                if dup.scalar_one_or_none():
                    continue

            emp = Employee(
                owner_id=owner_id,
                name=name,
                telegram_id=int(tg_id) if tg_id else None,
                phone=phone,
                is_active=True,
            )
            session.add(emp)
            await session.flush()
            employee_ids.append(emp.id)

            svc_list = first.get("services", [])
            for svc_name in svc_list:
                svc_result = await session.execute(
                    select(Service).where(
                        Service.owner_id == owner_id,
                        Service.name.ilike(svc_name),
                        Service.is_active,
                    )
                )
                svc = svc_result.scalar_one_or_none()
                if svc:
                    es = EmployeeService(employee_id=emp.id, service_id=svc.id)
                    session.add(es)

            for r in name_rows:
                day = r.get("day")
                st = r.get("start_time")
                et = r.get("end_time")
                if day is not None and st and et:
                    h1, m1 = map(int, st.split(":"))
                    h2, m2 = map(int, et.split(":"))
                    entry = EmployeeSchedule(
                        employee_id=emp.id,
                        day_of_week=int(day),
                        start_time=time(h1, m1),
                        end_time=time(h2, m2),
                    )
                    session.add(entry)
                    await session.flush()
                    schedule_ids.append(entry.id)

        await session.commit()

    return {
        "status": "completed",
        "employees_added": len(employee_ids),
        "schedules_added": len(schedule_ids),
        "services_added": 0,
        "employee_ids": employee_ids,
        "schedule_ids": schedule_ids,
        "errors": errors if not strict else [],
    }


async def undo_import(log_entry, sm: async_sessionmaker) -> int:
    import json

    emp_ids = json.loads(log_entry.imported_employee_ids) if log_entry.imported_employee_ids else []
    sched_ids = json.loads(log_entry.imported_schedule_ids) if log_entry.imported_schedule_ids else []
    restored = 0

    async with sm() as session:
        if log_entry.mode == "merge":
            if emp_ids:
                result = await session.execute(
                    select(Employee).where(Employee.id.in_(emp_ids))
                )
                for emp in result.scalars().all():
                    await session.delete(emp)
                    restored += 1
            if sched_ids:
                result = await session.execute(
                    select(EmployeeSchedule).where(EmployeeSchedule.id.in_(sched_ids))
                )
                for sched in result.scalars().all():
                    await session.delete(sched)
        elif log_entry.mode == "replace":
            if emp_ids:
                result = await session.execute(
                    select(Employee).where(Employee.id.in_(emp_ids))
                )
                for emp in result.scalars().all():
                    emp.is_active = True
                    restored += 1

        log_entry.status = "reverted"
        from datetime import datetime, timezone
        log_entry.reverted_at = datetime.now(timezone.utc)
        await session.commit()

    return restored
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_importer.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/services/importer.py tests/unit/test_importer.py && git commit -m "feat: add import engine (merge/replace/strict/lenient/undo)"`

---

### Task 4: Import & Export & Template & Undo & Log Handlers

**Files:**
- Create: `src/handlers/bulk_import.py`
- Test: `tests/unit/test_bulk_import.py`

**Interfaces:**
- Consumes: `import_rows`, `undo_import`, `parse_csv`, `parse_json`, `validate_rows`, `ImportLog`
- Produces: Handlers for `/import`, `/export`, `/template_csv`, `/template_json`, `/ponisti_import`, `/import_log`, plus file handler for document upload

- [ ] **Step 1: Write the failing handler test**

Write `tests/unit/test_bulk_import.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Document, Message, Update, User
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler

from src.handlers.bulk_import import (
    cmd_export,
    cmd_import,
    cmd_import_log,
    cmd_template_csv,
    cmd_template_json,
    cmd_undo_import,
    handle_import_file,
)


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 5718409587
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": MagicMock()}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 5718409587
    return cfg


class TestCmdImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_shows_instructions(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Import" in args


class TestCmdExport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_exports_csv(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["csv"]
        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()


class TestCmdTemplate:
    @patch("src.handlers.bulk_import.load_config")
    async def test_template_csv_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_template_csv(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_json_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_template_json(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()


class TestHandleImportFile:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_no_document(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.document = None
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_called_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "dokument" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_wrong_format(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        doc = MagicMock(spec=Document)
        doc.mime_type = "application/pdf"
        doc.file_name = "data.pdf"
        mock_update.message.document = doc
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_called_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "CSV" in args or "JSON" in args


class TestCmdImportLog:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestCmdUndoImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bulk_import.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Write handler implementation**

Create `src/handlers/bulk_import.py`:

```python
from __future__ import annotations

import csv
import io
import json
import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import Employee, EmployeeSchedule, EmployeeService, ImportLog, Owner, Service
from src.services.importer import import_rows, parse_csv, parse_json, undo_import, validate_rows

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    return load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


def _format_errors(errors: list[dict]) -> str:
    if not errors:
        return ""
    lines = ["⚠️ Pronađene greške:", ""]
    for e in errors:
        hint = f"\n   💡 {e['hint']}" if e.get("hint") else ""
        lines.append(f"Red {e['row']}: \"{e['field']}\" = \"{e['value']}\" — {e['message']}{hint}")
    return "\n".join(lines)


async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    keyboard = [
        [InlineKeyboardButton("📋 CSV Template", callback_data="import_template_csv")],
        [InlineKeyboardButton("📋 JSON Template", callback_data="import_template_json")],
        [InlineKeyboardButton("📖 Uputstvo", callback_data="import_help")],
    ]
    await update.message.reply_text(
        "📥 Import zaposlenih i rasporeda\n\n"
        "Pošalji mi CSV ili JSON fajl sa podacima.\n"
        "Ako nemaš fajl, klikni dugme ispod da dobiješ template.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_import_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if query.data == "import_template_csv":
        await _send_template_csv(query.message, context)
    elif query.data == "import_template_json":
        await _send_template_json(query.message, context)
    elif query.data == "import_help":
        await query.edit_message_text(
            "📖 Kako da napravim fajl?\n\n"
            "1. Otvorite template u Excel-u ili editoru\n"
            "2. Popunite podatke (jedan red po danu po zaposlenom)\n"
            "3. Sačuvajte kao CSV ili JSON\n"
            "4. Pošaljite fajl nazad botu\n\n"
            "Bitno: UTF-8 encoding, zarez kao delimiter za CSV."
        )
    elif query.data == "import_confirm":
        await _do_import(query, context, mode="merge", strict=True)
    elif query.data == "import_confirm_lenient":
        await _do_import(query, context, mode="merge", strict=False)
    elif query.data == "import_confirm_replace":
        await _do_import(query, context, mode="replace", strict=True)
    elif query.data == "import_cancel":
        context.user_data.pop("import_data", None)
        await query.edit_message_text("Import otkazan.")


async def _send_template_csv(message, context) -> None:
    csv_content = io.StringIO()
    writer = csv.writer(csv_content)
    writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
    writer.writerow(["Marko", "", "", "0", "09:00", "17:00", "šišanje"])
    writer.writerow(["Marko", "", "", "1", "09:00", "17:00", "šišanje,farbanje"])
    writer.writerow(["Jelena", "123456789", "", "2", "10:00", "18:00", "šišanje"])
    await message.reply_document(
        document=io.BytesIO(csv_content.getvalue().encode("utf-8")),
        filename="template_import.csv",
        caption="Popunite ovaj template i pošaljite nazad.",
    )


async def _send_template_json(message, context) -> None:
    template = [
        {
            "name": "Marko",
            "telegram_id": None,
            "phone": "",
            "services": ["šišanje", "farbanje"],
            "schedule": [
                {"day": 0, "start_time": "09:00", "end_time": "17:00"},
                {"day": 1, "start_time": "09:00", "end_time": "17:00"},
            ],
        },
        {
            "name": "Jelena",
            "telegram_id": 123456789,
            "phone": "",
            "services": ["šišanje"],
            "schedule": [
                {"day": 2, "start_time": "10:00", "end_time": "18:00"},
            ],
        },
    ]
    await message.reply_document(
        document=io.BytesIO(json.dumps(template, indent=2, ensure_ascii=False).encode("utf-8")),
        filename="template_import.json",
        caption="Popunite ovaj template i pošaljite nazad.",
    )


async def _do_import(query, context, mode: str, strict: bool) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return

    data = context.user_data.get("import_data")
    if not data:
        await query.edit_message_text("Nema podataka za import.")
        return

    rows = data["rows"]
    owner_id = data["owner_id"]
    filename = data["filename"]
    fmt = data["format"]

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    result = await import_rows(rows, owner_id, sm, mode=mode, strict=strict)

    async with sm() as session:
        log = ImportLog(
            owner_id=owner_id,
            filename=filename,
            format=fmt,
            mode=mode,
            strict_mode=strict,
            status=result["status"],
            total_rows=len(rows),
            imported_employees=result.get("employees_added", 0),
            imported_schedules=result.get("schedules_added", 0),
            imported_employee_ids=json.dumps(result.get("employee_ids", [])),
            imported_schedule_ids=json.dumps(result.get("schedule_ids", [])),
            error_count=len(result.get("errors", [])),
            errors_json=json.dumps(result.get("errors", []), ensure_ascii=False),
        )
        session.add(log)
        await session.commit()

    if result["status"] == "aborted":
        err_text = _format_errors(result.get("errors", []))
        await query.edit_message_text(
            f"❌ Import nije uspeo.\n\n{err_text}" if err_text else "❌ Import nije uspeo."
        )
    else:
        skipped = result.get("errors", [])
        skip_count = len([e for e in skipped if "preskočen" in e.get("message", "")])
        msg = (
            f"✅ Import uspešan!\n\n"
            f"• Zaposlenih dodato: {result['employees_added']}\n"
            f"• Radnih dana: {result['schedules_added']}\n"
            f"• Način: {'Merge' if mode == 'merge' else 'Replace'}\n"
        )
        if skip_count:
            msg += f"• Preskočeno redova: {skip_count}"
        await query.edit_message_text(msg)

    context.user_data.pop("import_data", None)


async def handle_import_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        return

    doc = update.message.document
    if not doc:
        await update.message.reply_text("Pošalji dokument (CSV ili JSON fajl).")
        return

    file_name = doc.file_name or ""
    is_csv = file_name.lower().endswith(".csv")
    is_json = file_name.lower().endswith(".json")

    if not is_csv and not is_json:
        await update.message.reply_text(
            "Podržani formati: CSV (.csv) i JSON (.json).\n"
            "Pošalji fajl sa odgovarajućim formatom ili klikni /template_csv /template_json."
        )
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    try:
        file = await doc.get_file()
        content_bytes = await file.download_as_bytearray()
        content = content_bytes.decode("utf-8")
    except Exception as e:
        logger.error("Failed to download import file: %s", e)
        await update.message.reply_text("Greška pri preuzimanju fajla. Pokušaj ponovo.")
        return

    try:
        if is_csv:
            rows = parse_csv(content)
        else:
            rows = parse_json(content)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    if not rows:
        await update.message.reply_text("Fajl je prazan ili nema validnih redova.")
        return

    valid, errors = await validate_rows(rows, owner_id, sm)

    if errors:
        err_text = _format_errors(errors)
        await update.message.reply_text(
            f"⚠️ Pronađeno {len(errors)} greške/a.\n\n{err_text}\n\n"
            f"Popravi greške i pošalji fajl ponovo."
        )
        return

    emp_names = sorted(set(r["name"] for r in valid))
    total_days = sum(1 for r in valid if r.get("day") is not None)
    total_svc = sum(len(r.get("services", [])) for r in valid)

    context.user_data["import_data"] = {
        "rows": valid,
        "owner_id": owner_id,
        "filename": file_name,
        "format": "csv" if is_csv else "json",
    }

    keyboard = [
        [InlineKeyboardButton("✅ Merge (dodaj)", callback_data="import_confirm")],
        [InlineKeyboardButton("🔄 Replace (zameni)", callback_data="import_confirm_replace")],
        [InlineKeyboardButton("⚠️ Merge + Lenient", callback_data="import_confirm_lenient")],
        [InlineKeyboardButton("❌ Otkaži", callback_data="import_cancel")],
    ]
    await update.message.reply_text(
        f"✅ Validacija prošla!\n\n"
        f"• Zaposlenih: {len(emp_names)}\n"
        f"• Radnih dana: {total_days}\n"
        f"• Veza sa uslugama: {total_svc}\n\n"
        f"Odaberi način importa:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_template_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return
    await _send_template_csv(update.message, context)


async def cmd_template_json(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return
    await _send_template_json(update.message, context)


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    fmt = "csv"
    if context.args and context.args[0].lower() in ("json", "csv"):
        fmt = context.args[0].lower()

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        employees = await session.execute(
            select(Employee).where(Employee.owner_id == owner_id, Employee.is_active)
        )
        emps = employees.scalars().all()

        if not emps:
            await update.message.reply_text("Nema zaposlenih za export.")
            return

        all_rows = []
        for emp in emps:
            sched = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp.id)
            )
            schedules = sched.scalars().all()

            svc_result = await session.execute(
                select(Service.name).join(EmployeeService).where(
                    EmployeeService.employee_id == emp.id
                )
            )
            svc_names = [row[0] for row in svc_result.all()]

            if not schedules:
                all_rows.append({
                    "name": emp.name,
                    "telegram_id": emp.telegram_id,
                    "phone": emp.phone,
                    "day": "",
                    "start_time": "",
                    "end_time": "",
                    "services": svc_names,
                })
            else:
                for s in schedules:
                    all_rows.append({
                        "name": emp.name,
                        "telegram_id": emp.telegram_id,
                        "phone": emp.phone,
                        "day": s.day_of_week,
                        "start_time": s.start_time.strftime("%H:%M"),
                        "end_time": s.end_time.strftime("%H:%M"),
                        "services": svc_names,
                    })

    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
        for r in all_rows:
            tg = str(r["telegram_id"]) if r["telegram_id"] else ""
            svc = ",".join(r["services"])
            writer.writerow([r["name"], tg, r["phone"], r["day"], r["start_time"], r["end_time"], svc])
        content = output.getvalue().encode("utf-8")
        fname = "export_employees.csv"
    else:
        grouped: dict[str, dict] = {}
        for r in all_rows:
            name = r["name"]
            if name not in grouped:
                grouped[name] = {
                    "name": name,
                    "telegram_id": r["telegram_id"],
                    "phone": r["phone"],
                    "services": r["services"],
                    "schedule": [],
                }
            if r["day"] != "":
                grouped[name]["schedule"].append({
                    "day": r["day"],
                    "start_time": r["start_time"],
                    "end_time": r["end_time"],
                })
        content = json.dumps(list(grouped.values()), indent=2, ensure_ascii=False).encode("utf-8")
        fname = "export_employees.json"

    await update.message.reply_document(
        document=io.BytesIO(content),
        filename=fname,
        caption=f"Exportovanih zaposlenih: {len(all_rows)}",
    )


async def cmd_import_log(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ImportLog)
            .where(ImportLog.owner_id == owner_id)
            .order_by(ImportLog.id.desc())
            .limit(10)
        )
        logs = result.scalars().all()

    if not logs:
        await update.message.reply_text("Nema istorije importa.")
        return

    lines = ["📋 Istorija importa:", ""]
    for log in logs:
        status_icon = "✅" if log.status == "completed" else "❌" if log.status == "failed" else "↩️" if log.status == "reverted" else "⏳"
        lines.append(
            f"{status_icon} #{log.id} — {log.filename} ({log.format.upper()})\n"
            f"   {log.imported_employees} zaposlenih, {log.imported_schedules} radnih dana\n"
            f"   {log.mode.title()}, {'Strict' if log.strict_mode else 'Lenient'}\n"
            f"   {log.created_at.strftime('%d.%m.%Y %H:%M')}"
        )
    await update.message.reply_text("\n".join(lines))


async def cmd_undo_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    if not context.args:
        await update.message.reply_text("Koristi: /ponisti_import <id_importa>")
        return

    try:
        log_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ImportLog).where(
                ImportLog.id == log_id,
                ImportLog.owner_id == owner_id,
            )
        )
        log = result.scalar_one_or_none()

    if not log:
        await update.message.reply_text(f"Import #{log_id} nije pronađen.")
        return

    if log.status == "reverted":
        await update.message.reply_text(f"Import #{log_id} je već poništen.")
        return

    count = await undo_import(log, sm)
    await update.message.reply_text(
        f"✅ Import #{log_id} poništen.\n"
        f"Vraćeno {count} zaposlenih."
    )


import_handler = CommandHandler("import", cmd_import)
import_callback_handler = CallbackQueryHandler(handle_import_callback, pattern=r"^import_")
import_file_handler = MessageHandler(filters.Document.ALL, handle_import_file)
export_handler = CommandHandler("export", cmd_export)
template_csv_handler = CommandHandler("template_csv", cmd_template_csv)
template_json_handler = CommandHandler("template_json", cmd_template_json)
import_log_handler = CommandHandler("import_log", cmd_import_log)
undo_import_handler = CommandHandler("ponisti_import", cmd_undo_import)
```

- [ ] **Step 4: Run handler test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_bulk_import.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_bulk_import.py src/handlers/bulk_import.py && git commit -m "feat: add bulk import/export/template/undo/log handlers"`

---

### Task 5: Register all handlers in child.py

**Files:**
- Modify: `src/bot/child.py` (import + register all handlers)

- [ ] **Step 1: Add imports**

```python
from src.handlers.bulk_import import (
    export_handler,
    import_callback_handler,
    import_file_handler,
    import_handler,
    import_log_handler,
    template_csv_handler,
    template_json_handler,
    undo_import_handler,
)
```

- [ ] **Step 2: Register handlers in build_app() after existing handlers**

```python
    app.add_handler(import_handler)
    app.add_handler(import_callback_handler)
    app.add_handler(import_file_handler)
    app.add_handler(export_handler)
    app.add_handler(template_csv_handler)
    app.add_handler(template_json_handler)
    app.add_handler(import_log_handler)
    app.add_handler(undo_import_handler)
```

Place these before the catch-all `unmet_demand_handler` to ensure the file handler intercepts documents before the text handler.

- [ ] **Step 3: Run full test suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/ -v`
Expected: All PASS (baseline 323 + new tests)

- [ ] **Step 4: Run ruff check**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check src/handlers/bulk_import.py src/services/importer.py src/models/child.py src/bot/child.py`
Expected: All checks passed

- [ ] **Step 5: Commit**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/bot/child.py && git commit -m "feat: register bulk import/export handlers in child.py"`

---

## Future Enhancements (Not in Scope)

- Import of appointments, services, or config settings
- Web-based upload UI
- Multi-sheet Excel (.xlsx) support
- Scheduled recurring imports
