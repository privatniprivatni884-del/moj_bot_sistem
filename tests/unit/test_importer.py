from __future__ import annotations

import builtins
import importlib
import json
import sys
from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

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
    export_employees,
    export_promotions,
    export_services,
    import_promotion_rows,
    import_rows,
    import_rows_async,
    import_service_rows,
    merge_employee_rows,
    normalize_employee_rows,
    parse_csv,
    parse_json,
    undo_import,
    undo_import_async,
    undo_import_promotions,
    undo_import_services,
    validate_import_rows,
    validate_promotion_rows,
    validate_rows,
    validate_service_rows,
)


def _tables():
    names = {
        "employees",
        "employee_schedules",
        "employee_services",
        "services",
        "owners",
        "import_logs",
        "appointments",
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

JSON_VALID = json.dumps(
    [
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
    ]
)

JSON_MISSING_NAME = json.dumps(
    [
        {
            "name": "",
            "telegram_id": None,
            "services": [],
            "schedule": [],
        }
    ]
)


class TestParseCSV:
    def test_parse_valid_csv_generic(self):
        rows = parse_csv(CSV_VALID)
        assert len(rows) == 3
        assert rows[0]["name"] == "Marko"
        # generican parser: services ostaje string, day ostaje string
        assert rows[0]["services"] == "šišanje"
        assert rows[0]["day"] == "0"

    def test_parse_csv_empty(self):
        rows = parse_csv("name,telegram_id,phone,day,start_time,end_time,services")
        assert rows == []


class TestNormalizeEmployeeRows:
    def test_normalizes_employee_schema(self):
        raw = [
            {
                "name": "Marko",
                "telegram_id": "",
                "phone": "",
                "day": "0",
                "start_time": "09:00",
                "end_time": "17:00",
                "services": "šišanje,farbanje",
            }
        ]
        rows = normalize_employee_rows(raw)
        assert rows[0]["name"] == "Marko"
        assert rows[0]["day"] == 0
        assert rows[0]["services"] == ["šišanje", "farbanje"]

    def test_normalizes_empty_services_to_list(self):
        raw = [{"name": "Jelena", "services": "", "day": ""}]
        rows = normalize_employee_rows(raw)
        assert rows[0]["services"] == []
        assert rows[0]["day"] == ""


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
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["šišanje"],
            },
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 1,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["šišanje"],
            },
            {
                "name": "Jelena",
                "telegram_id": 123,
                "phone": "",
                "day": 2,
                "start_time": "10:00",
                "end_time": "18:00",
                "services": ["šišanje", "farbanje"],
            },
        ]
        merged = merge_employee_rows(rows)
        assert len(merged) == 2
        assert merged[0]["name"] == "Marko"
        assert len(merged[0]["schedule"]) == 2
        assert merged[1]["name"] == "Jelena"
        assert len(merged[1]["schedule"]) == 1


class TestValidateImportRows:
    def test_valid_rows_pass(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_VALID))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) == 0
        assert len(valid) == 3

    def test_missing_name(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_MISSING_NAME))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("Ime je obavezno" in e["message"] for e in errors)

    def test_invalid_day(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_INVALID_DAY))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("0-6" in e["message"] for e in errors)

    def test_invalid_time(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_INVALID_TIME))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("HH:MM" in e["message"] for e in errors)

    def test_end_before_start(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_END_BEFORE_START))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("posle" in e["message"] for e in errors)

    def test_invalid_telegram_id(self, session, services):
        rows = normalize_employee_rows(parse_csv(CSV_INVALID_TG_ID))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("broj" in e["message"] for e in errors)

    def test_unknown_service(self, session, services):
        rows = [
            {
                "name": "Test",
                "telegram_id": None,
                "phone": "",
                "services": ["nepostojeca_usluga"],
                "schedule": [{"day": 0, "start_time": "09:00", "end_time": "17:00"}],
            }
        ]
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("ne postoji" in e["message"] for e in errors)


class TestImportRows:
    def test_import_merge_mode(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "062123456",
                "services": ["Šišanje"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            },
        ]
        log = import_rows(session, rows, owner.id, mode="merge")
        assert log.status == "completed"
        assert log.imported_employees == 1
        assert log.imported_schedules == 1

        emp = session.execute(select(Employee).where(Employee.owner_id == owner.id)).scalar_one()
        assert emp.name == "Marko"
        assert emp.phone == "062123456"

    def test_import_replace_mode_removes_old(self, session, owner, services):
        old = Employee(owner_id=owner.id, name="Stari")
        session.add(old)
        session.flush()
        EmployeeSchedule(
            employee_id=old.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0)
        )
        session.flush()

        rows = [
            {
                "name": "Novi",
                "telegram_id": None,
                "phone": "",
                "services": ["Šišanje"],
                "day": 1,
                "start_time": "10:00",
                "end_time": "18:00",
            }
        ]
        log = import_rows(session, rows, owner.id, mode="replace")
        assert log.status == "completed"

        emps = (
            session.execute(select(Employee).where(Employee.owner_id == owner.id)).scalars().all()
        )
        assert len(emps) == 1
        assert emps[0].name == "Novi"

    def test_strict_mode_rejects_unknown_service(self, session, owner):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["nepostoji"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            }
        ]
        log = import_rows(session, rows, owner.id, strict=True)
        assert log.status == "failed"
        assert log.error_count > 0

    def test_lenient_mode_skips_unknown_service(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["nepostoji", "Šišanje"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            }
        ]
        log = import_rows(session, rows, owner.id, strict=False)
        assert log.status == "completed"
        assert log.imported_employees == 1

    def test_links_services(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["Šišanje", "Farbanje"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            }
        ]
        log = import_rows(session, rows, owner.id)
        assert log.status == "completed"

        emp = session.execute(select(Employee).where(Employee.name == "Marko")).scalar_one()
        links = (
            session.execute(select(EmployeeService).where(EmployeeService.employee_id == emp.id))
            .scalars()
            .all()
        )
        assert len(links) == 2


class TestUndoImport:
    def test_undo_removes_employees(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["Šišanje"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            }
        ]
        log = import_rows(session, rows, owner.id)
        assert log.status == "completed"

        count = undo_import(session, log)
        assert count == 1

        emps = (
            session.execute(select(Employee).where(Employee.owner_id == owner.id)).scalars().all()
        )
        assert len(emps) == 0

    def test_undo_skips_already_reverted(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["Šišanje"],
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
            }
        ]
        log = import_rows(session, rows, owner.id)
        undo_import(session, log)
        count = undo_import(session, log)
        assert count == 0


class TestExport:
    def test_export_csv(self, session, owner, services):
        emp = Employee(owner_id=owner.id, name="Marko")
        session.add(emp)
        session.flush()
        es = EmployeeSchedule(
            employee_id=emp.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0)
        )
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
        es = EmployeeSchedule(
            employee_id=emp.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0)
        )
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


class TestExportPromotions:
    @pytest.mark.asyncio
    async def test_export_promotions_csv(self):
        promo = MagicMock()
        promo.id = 1
        promo.title = "Letnja"
        promo.start_date = date(2026, 8, 1)
        promo.end_date = date(2026, 8, 31)
        promo.discount_type = "percent"
        promo.discount_value = 10.0
        session = MagicMock()

        async def fake_execute(q):
            if "promotion_services" in str(q):
                r = MagicMock()
                r.all.return_value = [(1, "Šišanje")]
                return r
            r = MagicMock()
            r.scalars.return_value.all.return_value = [promo]
            return r

        session.execute = AsyncMock(side_effect=fake_execute)
        out = await export_promotions(session, 1)
        assert "Letnja" in out
        assert "procenat" in out
        assert "Šišanje" in out

    @pytest.mark.asyncio
    async def test_export_promotions_empty(self):
        session = MagicMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        out = await export_promotions(session, 1)
        assert out == ""


class TestExportServices:
    @pytest.mark.asyncio
    async def test_export_services_csv(self):
        svc = MagicMock()
        svc.name = "Farbanje"
        svc.duration_minutes = 60
        svc.price = 25.5
        session = MagicMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [svc]
        session.execute = AsyncMock(return_value=result)
        out = await export_services(session, 1)
        assert "Farbanje" in out
        assert "60" in out

    @pytest.mark.asyncio
    async def test_export_services_empty(self):
        session = MagicMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        out = await export_services(session, 1)
        assert out == ""


class TestMergeEmployeeRowsExtended:
    def test_merge_updates_telegram_id(self):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["a"],
            },
            {
                "name": "Marko",
                "telegram_id": "123",
                "phone": "",
                "day": 1,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["a"],
            },
        ]
        merged = merge_employee_rows(rows)
        assert merged[0]["telegram_id"] == "123"

    def test_merge_updates_phone(self):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["a"],
            },
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "062123",
                "day": 1,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["a"],
            },
        ]
        merged = merge_employee_rows(rows)
        assert merged[0]["phone"] == "062123"

    def test_merge_combines_services(self):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["a"],
            },
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 1,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": ["b"],
            },
        ]
        merged = merge_employee_rows(rows)
        assert len(merged[0]["services"]) == 2
        assert "a" in merged[0]["services"]
        assert "b" in merged[0]["services"]


class TestValidateImportRowsExtended:
    CSV_DAY_NOT_INT = """name,telegram_id,phone,day,start_time,end_time,services
Marko,,,abc,09:00,17:00,šišanje"""

    def test_day_not_int(self, session, services):
        rows = normalize_employee_rows(parse_csv(self.CSV_DAY_NOT_INT))
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("broj" in e["message"] for e in errors)

    @pytest.mark.asyncio
    async def test_validate_rows_async(self):
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=mock_result)
        sm = MagicMock(return_value=session)

        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "day": 0,
                "start_time": "09:00",
                "end_time": "17:00",
                "services": [],
            }
        ]
        valid, errors = await validate_rows(rows, 1, sm)
        assert len(valid) == 1
        assert len(errors) == 0

    def test_day_type_error(self, session, services):
        rows = [
            {
                "name": "Test",
                "telegram_id": None,
                "phone": "",
                "day": [],
                "start_time": "09:00",
                "end_time": "17:00",
                "services": [],
            }
        ]
        valid, errors = validate_import_rows(rows, services)
        assert len(errors) >= 1
        assert any("broj" in e["message"] for e in errors)


class TestImportRowsExtended:
    def test_import_with_schedule_key(self, session, owner, services):
        rows = [
            {
                "name": "Marko",
                "telegram_id": None,
                "phone": "",
                "services": ["Šišanje"],
                "schedule": [{"day": 0, "start_time": "09:00", "end_time": "17:00"}],
            }
        ]
        log = import_rows(session, rows, owner.id)
        assert log.status == "completed"
        assert log.imported_employees == 1
        assert log.imported_schedules == 1

    @pytest.mark.asyncio
    async def test_import_rows_async(self, owner):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        log = ImportLog(owner_id=owner.id, status="completed")

        with patch("src.services.importer.execute.import_rows", return_value=log):
            result = await import_rows_async([], owner.id, sm)
            assert result.status == "completed"

    @pytest.mark.asyncio
    async def test_undo_import_async(self, owner):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        log = ImportLog(owner_id=owner.id, imported_employee_ids="[]", reverted_at=None)

        with patch("src.services.importer.execute.undo_import", return_value=2):
            count = await undo_import_async(log, sm)
            assert count == 2


class TestModuleFallback:
    def _reimport_without_asyncio(self, mod_name):
        orig_import = builtins.__import__

        def mock_import(name, *args, **kwargs):
            if name == "sqlalchemy.ext.asyncio":
                raise ImportError(f"No module named {name}")
            return orig_import(name, *args, **kwargs)

        with patch("builtins.__import__", mock_import):
            if mod_name in sys.modules:
                del sys.modules[mod_name]
            mod = importlib.import_module(mod_name)
        return mod

    def _restore_module(self, mod_name):
        if mod_name in sys.modules:
            del sys.modules[mod_name]
        importlib.import_module(mod_name)

    def test_validate_fallback_when_asyncio_unavailable(self):
        target = "src.services.importer.validate"
        mod = self._reimport_without_asyncio(target)
        assert mod.AsyncSession is None
        assert mod.async_sessionmaker is None
        self._restore_module(target)

    def test_execute_fallback_when_asyncio_unavailable(self):
        target = "src.services.importer.execute"
        mod = self._reimport_without_asyncio(target)
        assert mod.AsyncSession is None
        assert mod.async_sessionmaker is None
        self._restore_module(target)


def _svc(name):
    s = MagicMock()
    s.name = name
    return s


class TestValidatePromotionRows:
    def test_valid_row(self):
        rows = [
            {
                "title": "Letnja akcija",
                "start_date": "01.08.2026",
                "end_date": "31.08.2026",
                "discount_type": "procenat",
                "discount_value": "10",
                "services": "Šišanje, Farbanje",
            }
        ]
        valid, errors = validate_promotion_rows(
            rows, [_svc("Šišanje"), _svc("Farbanje")], today=date(2026, 7, 1)
        )
        assert errors == []
        assert len(valid) == 1
        assert valid[0]["discount_type"] == "percent"
        assert valid[0]["discount_value"] == 10.0
        assert valid[0]["start_date"] == date(2026, 8, 1)
        assert valid[0]["services"] == ["Šišanje", "Farbanje"]

    def test_english_discount_type_accepted(self):
        rows = [
            {
                "title": "A",
                "start_date": "2026-08-01",
                "end_date": "2026-08-31",
                "discount_type": "FIXED_PRICE",
                "discount_value": "12",
                "services": "Šišanje",
            }
        ]
        valid, errors = validate_promotion_rows(
            rows, [_svc("Šišanje")], today=date(2026, 7, 1)
        )
        assert errors == []
        assert valid[0]["discount_type"] == "fixed_price"

    def test_unknown_service_rejects(self):
        rows = [
            {
                "title": "A",
                "start_date": "01.08.2026",
                "end_date": "31.08.2026",
                "discount_type": "procenat",
                "discount_value": "10",
                "services": "Nepostojeća",
            }
        ]
        valid, errors = validate_promotion_rows(
            rows, [_svc("Šišanje")], today=date(2026, 7, 1)
        )
        assert len(errors) == 1
        assert "Nepostojeća" in errors[0]["message"]

    def test_invalid_discount_type(self):
        rows = [
            {
                "title": "A",
                "start_date": "01.08.2026",
                "end_date": "31.08.2026",
                "discount_type": "besplatno",
                "discount_value": "10",
                "services": "Šišanje",
            }
        ]
        valid, errors = validate_promotion_rows(
            rows, [_svc("Šišanje")], today=date(2026, 7, 1)
        )
        assert len(errors) == 1

    def test_past_start_date_rejected(self):
        rows = [
            {
                "title": "A",
                "start_date": "01.01.2020",
                "end_date": "31.01.2020",
                "discount_type": "procenat",
                "discount_value": "10",
                "services": "Šišanje",
            }
        ]
        valid, errors = validate_promotion_rows(
            rows, [_svc("Šišanje")], today=date(2026, 7, 1)
        )
        assert len(errors) == 1


class TestImportPromotionRows:
    def test_imports_promotions_and_services(self):
        from src.models.child import Promotion, PromotionService

        owner = MagicMock()
        owner.id = 1
        svc = MagicMock()
        svc.id = 10
        svc.name = "Šišanje"
        session = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [svc]
        rows = [
            {
                "title": "Letnja",
                "start_date": date(2026, 8, 1),
                "end_date": date(2026, 8, 31),
                "discount_type": "percent",
                "discount_value": 10.0,
                "services": ["Šišanje"],
            }
        ]
        log = import_promotion_rows(session, rows, owner.id, filename="promo.csv")
        added = [a for a in session.add.call_args_list]
        assert any(isinstance(a[0][0], Promotion) for a in added)
        assert any(isinstance(a[0][0], PromotionService) for a in added)
        assert log.imported_promotions == 1

    def test_undo_deletes_promotions(self):
        log = MagicMock()
        log.imported_promotion_ids = "[7, 8]"
        session = MagicMock()
        n = undo_import_promotions(session, log)
        assert n == 2
        assert session.delete.call_count >= 2


class TestValidateServiceRows:
    def test_valid_row(self):
        rows = [{"name": "Farbanje", "duration_minutes": "60", "price": "25,50"}]
        valid, errors = validate_service_rows(rows, [])
        assert errors == []
        assert valid[0]["name"] == "Farbanje"
        assert valid[0]["duration_minutes"] == 60
        assert valid[0]["price"] == 25.5

    def test_missing_name(self):
        rows = [{"name": "", "duration_minutes": "60", "price": "25"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_duplicate_in_file(self):
        rows = [
            {"name": "Farbanje", "duration_minutes": "60", "price": "25"},
            {"name": "Farbanje", "duration_minutes": "30", "price": "15"},
        ]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_exists_in_db(self):
        existing = [MagicMock()]
        existing[0].name = "Farbanje"
        rows = [{"name": "farbanje", "duration_minutes": "60", "price": "25"}]
        valid, errors = validate_service_rows(rows, existing)
        assert len(errors) == 1

    def test_invalid_duration(self):
        rows = [{"name": "A", "duration_minutes": "abc", "price": "25"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_invalid_price(self):
        rows = [{"name": "A", "duration_minutes": "30", "price": "abc"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1


class TestImportServiceRows:
    def test_imports_services(self, session, owner):
        rows = [
            {"name": "Farbanje", "duration_minutes": 60, "price": 25.5},
            {"name": "Pedikir", "duration_minutes": 45, "price": 20.0},
        ]
        log = import_service_rows(session, rows, owner.id, filename="services.csv")
        assert log.imported_services == 2
        ids = json.loads(log.imported_service_ids)
        assert len(ids) == 2
        stored = (
            session.execute(select(Service).where(Service.owner_id == owner.id))
            .scalars()
            .all()
        )
        assert len(stored) == 2
        assert {s.name for s in stored} == {"Farbanje", "Pedikir"}

    def test_undo_deletes_services(self):
        log = MagicMock()
        log.imported_service_ids = "[10, 11]"
        log.reverted_at = None
        session = MagicMock()
        n = undo_import_services(session, log)
        assert n == 2
        assert session.delete.call_count == 2

    def test_undo_skips_already_reverted(self):
        log = MagicMock()
        log.imported_service_ids = "[10, 11]"
        log.reverted_at = object()
        session = MagicMock()
        n = undo_import_services(session, log)
        assert n == 0
        session.delete.assert_not_called()


class TestUndoImportBranching:
    def test_undo_routes_to_promotions_via_sync_session(self):
        from src.services.importer.execute import undo_import

        log = MagicMock()
        log.reverted_at = None
        log.imported_promotion_ids = "[7]"
        log.imported_service_ids = ""
        log.imported_employee_ids = ""
        session = MagicMock()
        sync = MagicMock()
        session.sync_session = sync
        with patch("src.services.importer.execute.undo_import_promotions", return_value=1) as m:
            n = undo_import(session, log)
        assert n == 1
        m.assert_called_once_with(sync, log)

    def test_undo_routes_to_services_via_sync_session(self):
        from src.services.importer.execute import undo_import

        log = MagicMock()
        log.reverted_at = None
        log.imported_promotion_ids = ""
        log.imported_service_ids = "[10]"
        log.imported_employee_ids = ""
        session = MagicMock()
        sync = MagicMock()
        session.sync_session = sync
        with patch("src.services.importer.execute.undo_import_services", return_value=2) as m:
            n = undo_import(session, log)
        assert n == 2
        m.assert_called_once_with(sync, log)

    def test_undo_promotions_plain_session_falls_back_to_session(self):
        from src.services.importer.execute import undo_import

        log = MagicMock()
        log.reverted_at = None
        log.imported_promotion_ids = "[7]"
        log.imported_service_ids = ""
        log.imported_employee_ids = ""
        session = MagicMock(spec=object)
        with patch("src.services.importer.execute.undo_import_promotions", return_value=1) as m:
            n = undo_import(session, log)
        assert n == 1
        m.assert_called_once_with(session, log)
