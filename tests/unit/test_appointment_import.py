from __future__ import annotations

import json
from datetime import date, datetime, time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.models.child import Appointment, Employee, ImportAppointmentLog, Service
from src.services.importer_appointments import (
    import_appointments,
    parse_appointment_csv,
    parse_appointment_json,
    undo_import,
    validate_appointment_rows,
)

CSV_VALID = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko Markovic,+38160123456,,Šišanje,Marko,2026-08-01,10:00,10:30,Kneza Miloša 10,,confirmed
Jelena Kovac,,123456789,Farbanje,,2026-08-01,14:00,15:30,,{"boja":"plava"},confirmed"""

CSV_MISSING_NAME = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
,,,Šišanje,,2026-08-01,10:00,10:30,,,confirmed"""

CSV_INVALID_SERVICE = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko,,,NepostojecaUsluga,,2026-08-01,10:00,10:30,,,confirmed"""

JSON_VALID = json.dumps(
    [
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
    ]
)


class TestParseAppointmentCSV:
    def test_parse_valid_csv(self):  # noqa: PLR6301
        rows = parse_appointment_csv(CSV_VALID)
        assert len(rows) == 2
        assert rows[0]["client_name"] == "Marko Markovic"
        assert rows[0]["service_name"] == "Šišanje"
        assert rows[0]["date"] == "2026-08-01"
        assert rows[0]["start_time"] == "10:00"
        assert rows[1]["extra_data"] == {"boja": "plava"}

    def test_empty_csv(self):  # noqa: PLR6301
        rows = parse_appointment_csv(
            "client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status"
        )
        assert rows == []


class TestParseAppointmentJSON:
    def test_parse_valid_json(self):  # noqa: PLR6301
        rows = parse_appointment_json(JSON_VALID)
        assert len(rows) == 1
        assert rows[0]["client_name"] == "Marko Markovic"
        assert rows[0]["status"] == "confirmed"

    def test_json_empty(self):  # noqa: PLR6301
        rows = parse_appointment_json("[]")
        assert rows == []

    def test_json_invalid(self):  # noqa: PLR6301
        with pytest.raises(ValueError, match="Nevalidan JSON"):
            parse_appointment_json("not json")


class TestValidateAppointmentRows:
    @pytest.fixture
    def mock_sm(self):
        sm = MagicMock()
        return sm

    async def test_valid_rows_pass(self, mock_sm):
        rows = parse_appointment_csv(CSV_VALID)

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower() or "Service" in qs:
                svc1 = MagicMock(id=1)
                svc1.name = "Šišanje"
                svc2 = MagicMock(id=2)
                svc2.name = "Farbanje"
                scalars_result.all.return_value = [svc1, svc2]
                result.scalars.return_value = scalars_result
                result.scalar_one_or_none.return_value = None
            elif "employee" in qs.lower() or "Employee" in qs:
                emp = MagicMock(id=1)
                emp.name = "Marko"
                scalars_result.all.return_value = [emp]
                result.scalars.return_value = scalars_result
                result.scalar_one_or_none.return_value = None
            elif "appointment" in qs.lower() or "Appointment" in qs:
                result.scalar_one_or_none.return_value = None
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        mock_sm.return_value.__aenter__.return_value = session

        valid, errors, conflicts = await validate_appointment_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) == 0
        assert len(conflicts) == 0
        assert len(valid) == 2

    async def test_missing_client_name(self, mock_sm):
        rows = parse_appointment_csv(CSV_MISSING_NAME)

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower() or "Service" in qs:
                svc = MagicMock(id=1)
                svc.name = "Šišanje"
                scalars_result.all.return_value = [svc]
                result.scalars.return_value = scalars_result
            elif "employee" in qs.lower() or "Employee" in qs:
                scalars_result.all.return_value = []
                result.scalars.return_value = scalars_result
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        mock_sm.return_value.__aenter__.return_value = session

        valid, errors, conflicts = await validate_appointment_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("Ime klijenta" in e["message"] for e in errors)

    async def test_invalid_service_name(self, mock_sm):
        rows = parse_appointment_csv(CSV_INVALID_SERVICE)

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower() or "Service" in qs:
                scalars_result.all.return_value = []
                result.scalars.return_value = scalars_result
            elif "employee" in qs.lower() or "Employee" in qs:
                scalars_result.all.return_value = []
                result.scalars.return_value = scalars_result
            elif "appointment" in qs.lower() or "Appointment" in qs:
                result.scalar_one_or_none.return_value = None
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        mock_sm.return_value.__aenter__.return_value = session

        valid, errors, conflicts = await validate_appointment_rows(rows, owner_id=1, sm=mock_sm)
        assert len(errors) >= 1
        assert any("ne postoji" in e["message"] for e in errors)


class TestImportEngine:
    @pytest.fixture
    def mock_sm(self):
        return MagicMock()

    async def _setup_session(self, mock_sm, service_names, employee_names):
        """Helper to create a mocked session with services and employees."""

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower():
                services = []
                for i, name in enumerate(service_names, 1):
                    svc = MagicMock(spec=Service, id=i)
                    svc.name = name
                    services.append(svc)
                scalars_result.all.return_value = services
                result.scalars.return_value = scalars_result
            elif "employee" in qs.lower():
                employees = []
                for i, name in enumerate(employee_names, 1):
                    emp = MagicMock(spec=Employee, id=i)
                    emp.name = name
                    employees.append(emp)
                scalars_result.all.return_value = employees
                result.scalars.return_value = scalars_result
            elif "import_appointment_log" in qs.lower():
                result.scalar_one_or_none.return_value = None
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.flush = AsyncMock()
        session.commit = AsyncMock()

        added_appointments = []

        def track_add(obj):
            if isinstance(obj, Appointment):
                added_appointments.append(obj)
            return None

        session.add = MagicMock(side_effect=track_add)

        async def set_ids():
            for i, a in enumerate(added_appointments):
                if getattr(a, "id", None) is None:
                    a.id = i + 1

        session.flush = AsyncMock(side_effect=set_ids)

        mock_sm.return_value.__aenter__.return_value = session
        return session, added_appointments

    async def test_import_creates_appointments(self, mock_sm):
        rows = [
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
            {
                "client_name": "Jelena Kovac",
                "client_phone": "",
                "client_telegram_id": 123456789,
                "service_name": "Farbanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "14:00",
                "end_time": "15:30",
                "location": "",
                "extra_data": {"boja": "plava"},
                "status": "confirmed",
            },
        ]

        session, added = await self._setup_session(mock_sm, ["Šišanje", "Farbanje"], ["Marko"])
        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm)

        assert ids == [1, 2]
        assert len(errors) == 0

        appt1 = added[0]
        assert appt1.client_name == "Marko Markovic"
        assert appt1.service_id == 1
        assert appt1.employee_id == 1
        assert appt1.appointment_date == date(2026, 8, 1)
        assert appt1.start_time == time(10, 0)
        assert appt1.end_time == time(10, 30)
        assert appt1.owner_id == 1
        assert appt1.location == "Kneza Miloša 10"

        appt2 = added[1]
        assert appt2.client_name == "Jelena Kovac"
        assert appt2.service_id == 2
        assert appt2.employee_id is None
        assert appt2.appointment_date == date(2026, 8, 1)
        assert appt2.start_time == time(14, 0)
        assert appt2.end_time == time(15, 30)

    async def test_import_generates_cancellation_codes(self, mock_sm):
        rows = [
            {
                "client_name": "Marko",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
        ]

        session, added = await self._setup_session(mock_sm, ["Šišanje"], [])
        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm)

        assert len(ids) == 1
        code = added[0].cancellation_code
        assert len(code) == 64
        assert all(c in "0123456789abcdef" for c in code)

    async def test_import_handles_employee_name_none(self, mock_sm):
        rows = [
            {
                "client_name": "Marko",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
        ]

        session, added = await self._setup_session(mock_sm, ["Šišanje"], [])
        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm)

        assert len(ids) == 1
        assert added[0].employee_id is None

    async def test_import_skips_missing_service(self, mock_sm):
        rows = [
            {
                "client_name": "Marko",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "NepostojecaUsluga",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
        ]

        session, added = await self._setup_session(mock_sm, [], [])
        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm)

        assert len(ids) == 0
        assert len(errors) == 1
        assert "ne postoji" in errors[0]["message"].lower()

    async def test_import_updates_log_when_log_id_provided(self, mock_sm):
        rows = [
            {
                "client_name": "Marko",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
        ]

        log_entry = MagicMock(spec=ImportAppointmentLog, id=5)
        log_entry.imported_appointment_ids = ""
        log_entry.imported_appointments = 0
        log_entry.status = "pending"
        log_entry.reverted_at = None

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower():
                svc = MagicMock(spec=Service, id=1)
                svc.name = "Šišanje"
                scalars_result.all.return_value = [svc]
                result.scalars.return_value = scalars_result
            elif "employee" in qs.lower():
                scalars_result.all.return_value = []
                result.scalars.return_value = scalars_result
            elif "import_appointment_log" in qs.lower():
                result.scalar_one_or_none.return_value = log_entry
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.flush = AsyncMock()
        session.commit = AsyncMock()
        added_appointments = []

        def track_add(obj):
            if isinstance(obj, Appointment):
                added_appointments.append(obj)
            return None

        session.add = MagicMock(side_effect=track_add)

        async def set_ids():
            for i, a in enumerate(added_appointments):
                if getattr(a, "id", None) is None:
                    a.id = i + 1

        session.flush = AsyncMock(side_effect=set_ids)
        mock_sm.return_value.__aenter__.return_value = session

        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm, log_id=5)

        assert ids == [1]
        assert log_entry.imported_appointment_ids == "1"
        assert log_entry.imported_appointments == 1
        assert log_entry.status == "completed"

    async def test_import_error_continues(self, mock_sm):
        rows = [
            {
                "client_name": "Marko",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
            {
                "client_name": "Jelena",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Nepostojeca",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "14:00",
                "end_time": "15:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
            {
                "client_name": "Petar",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "Šišanje",
                "employee_name": None,
                "date": "2026-08-01",
                "start_time": "16:00",
                "end_time": "16:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            },
        ]

        async def mock_execute(query):
            result = MagicMock()
            scalars_result = MagicMock()
            qs = str(query)
            if "service" in qs.lower():
                svc = MagicMock(spec=Service, id=1)
                svc.name = "Šišanje"
                scalars_result.all.return_value = [svc]
                result.scalars.return_value = scalars_result
            elif "employee" in qs.lower():
                scalars_result.all.return_value = []
                result.scalars.return_value = scalars_result
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.flush = AsyncMock()
        session.commit = AsyncMock()
        added_appointments = []

        def track_add(obj):
            if isinstance(obj, Appointment):
                added_appointments.append(obj)
            return None

        session.add = MagicMock(side_effect=track_add)

        async def set_ids():
            for i, a in enumerate(added_appointments):
                if getattr(a, "id", None) is None:
                    a.id = i + 1

        session.flush = AsyncMock(side_effect=set_ids)
        mock_sm.return_value.__aenter__.return_value = session

        ids, errors = await import_appointments(rows, owner_id=1, sm=mock_sm)

        assert ids == [1, 2]
        assert len(errors) == 1
        assert "ne postoji" in errors[0]["message"].lower()


class TestUndoImport:
    @pytest.fixture
    def mock_sm(self):
        return MagicMock()

    async def _setup_reverted_log(self, mock_sm, log_status="completed", log_ids="1,2,3"):
        """Helper to set up a session with a mock log that can track mutations."""
        log_entry = MagicMock(spec=ImportAppointmentLog, id=1)
        log_entry.imported_appointment_ids = log_ids
        log_entry.imported_appointments = 3
        log_entry.status = log_status
        log_entry.reverted_at = None
        log_entry.reverted_at = None  # already set

        async def mock_execute(query):
            result = MagicMock()
            qs = str(query)
            if "import_appointment_log" in qs.lower():
                result.scalar_one_or_none.return_value = log_entry
            elif "delete" in qs.lower():
                result.rowcount = len(log_ids.split(",")) if log_ids else 0
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.commit = AsyncMock()
        mock_sm.return_value.__aenter__.return_value = session

        return session, log_entry

    async def test_undo_deletes_appointments(self, mock_sm):
        session, log_entry = await self._setup_reverted_log(mock_sm)

        count = await undo_import(log_id=1, sm=mock_sm)

        assert count == 3

    async def test_undo_sets_reverted_at(self, mock_sm):
        session, log_entry = await self._setup_reverted_log(mock_sm)

        await undo_import(log_id=1, sm=mock_sm)

        assert log_entry.reverted_at is not None
        assert isinstance(log_entry.reverted_at, datetime)
        assert log_entry.status == "reverted"

    async def test_undo_invalid_log_id(self, mock_sm):
        async def mock_execute(query):
            result = MagicMock()
            result.scalar_one_or_none.return_value = None
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.commit = AsyncMock()
        mock_sm.return_value.__aenter__.return_value = session

        count = await undo_import(log_id=999, sm=mock_sm)
        assert count == 0

    async def test_undo_already_reverted(self, mock_sm):
        log_entry = MagicMock(spec=ImportAppointmentLog, id=1)
        log_entry.imported_appointment_ids = "1,2,3"
        log_entry.status = "reverted"
        log_entry.reverted_at = datetime(2026, 1, 1)

        async def mock_execute(query):
            result = MagicMock()
            result.scalar_one_or_none.return_value = log_entry
            return result

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=mock_execute)
        session.commit = AsyncMock()
        mock_sm.return_value.__aenter__.return_value = session

        count = await undo_import(log_id=1, sm=mock_sm)
        assert count == 0
