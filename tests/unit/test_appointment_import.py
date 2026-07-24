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
    def test_parse_valid_csv(self):  # noqa: PLR6301
        rows = parse_appointment_csv(CSV_VALID)
        assert len(rows) == 2
        assert rows[0]["client_name"] == "Marko Markovic"
        assert rows[0]["service_name"] == "Šišanje"
        assert rows[0]["date"] == "2026-08-01"
        assert rows[0]["start_time"] == "10:00"
        assert rows[1]["extra_data"] == {"boja": "plava"}

    def test_empty_csv(self):  # noqa: PLR6301
        rows = parse_appointment_csv("client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status")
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
