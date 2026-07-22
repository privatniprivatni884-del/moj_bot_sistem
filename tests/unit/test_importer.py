from __future__ import annotations

import json
from datetime import time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.child import (
    Employee,
    EmployeeSchedule,
    EmployeeService,
    ImportLog,
    Owner,
    Service,
)
from src.services.importer import (
    ImportError,
    export_employees,
    import_rows,
    merge_employee_rows,
    parse_csv,
    parse_json,
    undo_import,
    validate_import_rows,
)


def _tables():
    names = {
        "employees", "employee_schedules", "employee_services",
        "services", "owners", "import_logs", "appointments",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest.fixture
def engine():
    e = create_engine("sqlite://", echo=False)
    for table in _tables():
        table.create(e)
    return e


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def owner(session):
    o = Owner(telegram_id=1, name="Vlasnik")
    session.add(o)
    session.flush()
    return o


@pytest.fixture
def services(session, owner):
    svcs = [
        Service(owner_id=owner.id, name="Šišanje", duration_minutes=30, price=1500),
        Service(owner_id=owner.id, name="Farbanje", duration_minutes=60, price=3000),
    ]
    session.add_all(svcs)
    session.flush()
    return svcs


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
    def test_parse_valid_csv(self):
        rows = parse_csv(CSV_VALID)
        assert len(rows) == 3
        assert rows[0]["name"] == "Marko"
        assert rows[0]["day"] == 0
        assert rows[0]["start_time"] == "09:00"
        assert rows[0]["services"] == ["šišanje"]
        assert rows[1]["name"] == "Marko"
        assert rows[1]["day"] == 1

    def test_parse_csv_empty(self):
        rows = parse_csv("name,telegram_id,phone,day,start_time,end_time,services")
        assert rows == []


class TestParseJSON:
    def test_parse_valid_json(self):
        rows = parse_json(JSON_VALID)
        assert len(rows) == 3
        assert rows[0]["name"] == "Marko"
        assert rows[1]["name"] == "Marko"
        assert rows[2]["name"] == "Jelena"
        assert rows[0]["day"] == 0
        assert rows[2]["day"] == 2

    def test_parse_json_empty(self):
        rows = parse_json("[]")
        assert rows == []

    def test_parse_json_invalid(self):
        with pytest.raises(ValueError, match="Nevalidan"):
            parse_json("not json")


class TestMergeEmployeeRows:
    def test_merges_same_employee(self):
        rows = [
            {"name": "Marko", "telegram_id": None, "phone": "",
             "day": 0, "start_time": "09:00", "end_time": "17:00",
             "services": ["šišanje"]},
            {"name": "Marko", "telegram_id": None, "phone": "",
             "day": 1, "start_time": "09:00", "end_time": "17:00",
             "services": ["šišanje"]},
            {"name": "Jelena", "telegram_id": 123, "phone": "",
             "day": 2, "start_time": "10:00", "end_time": "18:00",
             "services": ["šišanje", "farbanje"]},
        ]
        merged = merge_employee_rows(rows)
        assert len(merged) == 2
        assert merged[0]["name"] == "Marko"
        assert len(merged[0]["schedule"]) == 2
        assert merged[1]["name"] == "Jelena"
        assert len(merged[1]["schedule"]) == 1


class TestValidateImportRows:
    def test_valid_rows_pass(self, session, services):
        rows = parse_csv(CSV_VALID)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) == 0
        assert len(valid) == 3

    def test_missing_name(self, session, services):
        rows = parse_csv(CSV_MISSING_NAME)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("Ime je obavezno" in e["message"] for e in errors)

    def test_invalid_day(self, session, services):
        rows = parse_csv(CSV_INVALID_DAY)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("0-6" in e["message"] for e in errors)

    def test_invalid_time(self, session, services):
        rows = parse_csv(CSV_INVALID_TIME)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("HH:MM" in e["message"] for e in errors)

    def test_end_before_start(self, session, services):
        rows = parse_csv(CSV_END_BEFORE_START)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("posle" in e["message"] for e in errors)

    def test_invalid_telegram_id(self, session, services):
        rows = parse_csv(CSV_INVALID_TG_ID)
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("broj" in e["message"] for e in errors)

    def test_unknown_service(self, session, services):
        rows = [{
            "name": "Test",
            "telegram_id": None,
            "phone": "",
            "services": ["nepostojeca_usluga"],
            "schedule": [{"day": 0, "start_time": "09:00", "end_time": "17:00"}],
        }]
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("ne postoji" in e["message"] for e in errors)


class TestImportRows:
    def test_import_merge_mode(self, session, owner, services):
        rows = [
            {
                "name": "Marko", "telegram_id": None, "phone": "062123456",
                "services": ["Šišanje"],
                "day": 0, "start_time": "09:00", "end_time": "17:00",
            },
        ]
        log = import_rows(session, rows, owner.id, mode="merge")
        assert log.status == "completed"
        assert log.imported_employees == 1
        assert log.imported_schedules == 1

        emp = session.execute(
            select(Employee).where(Employee.owner_id == owner.id)
        ).scalar_one()
        assert emp.name == "Marko"
        assert emp.phone == "062123456"

    def test_import_replace_mode_removes_old(self, session, owner, services):
        old = Employee(owner_id=owner.id, name="Stari")
        session.add(old)
        session.flush()
        EmployeeSchedule(employee_id=old.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0))
        session.flush()

        rows = [{
            "name": "Novi", "telegram_id": None, "phone": "",
            "services": ["Šišanje"],
            "day": 1, "start_time": "10:00", "end_time": "18:00",
        }]
        log = import_rows(session, rows, owner.id, mode="replace")
        assert log.status == "completed"

        emps = session.execute(
            select(Employee).where(Employee.owner_id == owner.id)
        ).scalars().all()
        assert len(emps) == 1
        assert emps[0].name == "Novi"

    def test_strict_mode_rejects_unknown_service(self, session, owner):
        rows = [{
            "name": "Marko", "telegram_id": None, "phone": "",
            "services": ["nepostoji"],
            "day": 0, "start_time": "09:00", "end_time": "17:00",
        }]
        log = import_rows(session, rows, owner.id, strict=True)
        assert log.status == "failed"
        assert log.error_count > 0

    def test_lenient_mode_skips_unknown_service(self, session, owner, services):
        rows = [{
            "name": "Marko", "telegram_id": None, "phone": "",
            "services": ["nepostoji", "Šišanje"],
            "day": 0, "start_time": "09:00", "end_time": "17:00",
        }]
        log = import_rows(session, rows, owner.id, strict=False)
        assert log.status == "completed"
        assert log.imported_employees == 1

    def test_links_services(self, session, owner, services):
        rows = [{
            "name": "Marko", "telegram_id": None, "phone": "",
            "services": ["Šišanje", "Farbanje"],
            "day": 0, "start_time": "09:00", "end_time": "17:00",
        }]
        log = import_rows(session, rows, owner.id)
        assert log.status == "completed"

        emp = session.execute(
            select(Employee).where(Employee.name == "Marko")
        ).scalar_one()
        links = session.execute(
            select(EmployeeService).where(EmployeeService.employee_id == emp.id)
        ).scalars().all()
        assert len(links) == 2


class TestUndoImport:
    def test_undo_removes_employees(self, session, owner, services):
        rows = [{
            "name": "Marko", "telegram_id": None, "phone": "",
            "services": ["Šišanje"],
            "day": 0, "start_time": "09:00", "end_time": "17:00",
        }]
        log = import_rows(session, rows, owner.id)
        assert log.status == "completed"

        count = undo_import(session, log)
        assert count == 1

        emps = session.execute(
            select(Employee).where(Employee.owner_id == owner.id)
        ).scalars().all()
        assert len(emps) == 0

    def test_undo_skips_already_reverted(self, session, owner, services):
        rows = [{
            "name": "Marko", "telegram_id": None, "phone": "",
            "services": ["Šišanje"],
            "day": 0, "start_time": "09:00", "end_time": "17:00",
        }]
        log = import_rows(session, rows, owner.id)
        undo_import(session, log)
        count = undo_import(session, log)
        assert count == 0


class TestExport:
    def test_export_csv(self, session, owner, services):
        emp = Employee(owner_id=owner.id, name="Marko")
        session.add(emp)
        session.flush()
        es = EmployeeSchedule(employee_id=emp.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0))
        session.add(es)
        session.flush()

        result = export_employees(session, owner.id, fmt="csv")
        assert "Marko" in result
        assert "09:00" in result
        assert "17:00" in result

    def test_export_json(self, session, owner, services):
        emp = Employee(owner_id=owner.id, name="Marko")
        session.add(emp)
        session.flush()
        es = EmployeeSchedule(employee_id=emp.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0))
        session.add(es)
        esvc = EmployeeService(employee_id=emp.id, service_id=services[0].id)
        session.add(esvc)
        session.flush()

        result = export_employees(session, owner.id, fmt="json")
        data = json.loads(result)
        assert len(data) == 1
        assert data[0]["name"] == "Marko"
        assert len(data[0]["schedule"]) == 1

    def test_export_empty_no_employees(self, session, owner):
        result = export_employees(session, owner.id, fmt="csv")
        assert result.strip() == ""
