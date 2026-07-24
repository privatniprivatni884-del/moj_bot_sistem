from __future__ import annotations

import io
from datetime import date, time

import pytest

from src.services.import_parser import (
    ImportRow,
    ValidationError,
    _parse_date,
    _parse_time,
    parse_import_csv,
    stream_import_csv,
    validate_row,
)

SAMPLE_HEADER = "service,name,duration_minutes,price,description,employee,phone,day,start,end,date,client_name,client_phone"
SAMPLE_ROWS = [
    "Usluga,Šišanje,30,1500,Standardno šišanje,,,,,,,,,",
    "Usluga,Farbanje,60,3000,Boja za kosu,,,,,,,,,",
    "Radnik,Marko,,,,__employee__,062123456,ponedeljak,09:00,17:00,,,",
    "Radnik,Jelena,,,,_employee__,063987654,utorak,10:00,18:00,,,",
    "Termin,Šišanje,,,,Marko,,,2026-08-15,10:00,11:00,Milan,061111222",
    "Termin,Farbanje,,,,Jelena,,,2026-08-16,14:00,15:30,Sofija,062333444",
]


def _csv_text(header=None, rows=None):
    if header is None:
        header = SAMPLE_HEADER
    if rows is None:
        rows = SAMPLE_ROWS
    buf = io.StringIO()
    buf.write(header)
    buf.write("\n")
    for r in rows:
        buf.write(r)
        buf.write("\n")
    buf.seek(0)
    return buf.read()


class TestParseImportCsv:
    def test_parse_valid_csv(self):
        text = _csv_text()
        result = parse_import_csv(text)
        assert len(result) == 6
        assert all(isinstance(r, ImportRow) for r in result)
        assert result[0].record_type == "service"
        assert result[0].data["name"] == "Šišanje"
        assert result[4].record_type == "appointment"
        assert result[4].data["client_name"] == "Milan"

    def test_parse_empty_raises(self):
        with pytest.raises(ValidationError, match="prazan"):
            parse_import_csv("")

    def test_parse_missing_header_raises(self):
        with pytest.raises(ValidationError, match="header"):
            parse_import_csv("a,b,c\n1,2,3")

    def test_parse_blank_rows_skipped(self):
        text = SAMPLE_HEADER + "\n\n\n\n"
        result = parse_import_csv(text)
        assert len(result) == 0


class TestValidateRow:
    def test_valid_service(self):
        row = ImportRow(
            record_type="service",
            data={
                "name": "Šišanje",
                "duration_minutes": "30",
                "price": "1500",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert len(errors) == 0

    def test_service_missing_name(self):
        row = ImportRow(
            record_type="service",
            data={
                "name": "",
                "duration_minutes": "30",
                "price": "1500",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("naziv" in e.lower() for e in errors)

    def test_service_invalid_duration(self):
        row = ImportRow(
            record_type="service",
            data={
                "name": "Test",
                "duration_minutes": "abc",
                "price": "100",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("trajanje" in e.lower() for e in errors)

    def test_valid_employee(self):
        row = ImportRow(
            record_type="employee",
            data={
                "name": "Marko",
                "phone": "062123456",
                "day": "ponedeljak",
                "start": "09:00",
                "end": "17:00",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert len(errors) == 0

    def test_employee_missing_name(self):
        row = ImportRow(
            record_type="employee",
            data={
                "name": "",
                "phone": "062123456",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("ime" in e.lower() for e in errors)

    def test_employee_invalid_time(self):
        row = ImportRow(
            record_type="employee",
            data={
                "name": "Marko",
                "phone": "062123456",
                "day": "ponedeljak",
                "start": "09:00",
                "end": "25:00",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("end" in e.lower() for e in errors) or any("vreme" in e.lower() for e in errors)

    def test_valid_appointment(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "Šišanje",
                "employee": "Marko",
                "date": "2026-08-15",
                "start": "10:00",
                "end": "11:00",
                "client_name": "Milan",
                "client_phone": "061111222",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert len(errors) == 0

    def test_appointment_missing_client(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "Šišanje",
                "employee": "Marko",
                "date": "2026-08-15",
                "start": "10:00",
                "end": "11:00",
                "client_name": "",
                "client_phone": "",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("klijent" in e.lower() for e in errors)

    def test_unknown_type_raises(self):
        row = ImportRow(record_type="unknown", data={}, line_number=2)
        errors = validate_row(row)
        assert any("unknown" in e.lower() or "nepoznat" in e.lower() for e in errors)


class TestStreamImportCsv:
    def test_parse_unknown_record_type(self):
        text = _csv_text(rows=["Nepoznato,Test,30,1500,,,,,,,,,"])
        with pytest.raises(ValidationError, match="nepoznat tip"):
            parse_import_csv(text)

    def test_header_none_when_csv_reader_empty(self):
        from unittest.mock import patch

        with patch("src.services.import_parser.csv.reader", return_value=iter([])):
            with pytest.raises(ValidationError, match="header"):
                parse_import_csv("a,b,c\n1,2,3")


class TestParseTime:
    def test_empty(self):
        assert _parse_time("") is None

    def test_invalid_format(self):
        assert _parse_time("abc") is None

    def test_invalid_hours(self):
        assert _parse_time("24:00") is None

    def test_valid(self):
        assert _parse_time("09:30") == time(9, 30)


class TestParseDate:
    def test_empty(self):
        assert _parse_date("") is None

    def test_invalid_format(self):
        assert _parse_date("abc") is None

    def test_invalid_date(self):
        assert _parse_date("2026-13-01") is None

    def test_valid(self):
        assert _parse_date("2026-08-15") == date(2026, 8, 15)


class TestValidateRowExtended:
    def test_service_invalid_duration_zero(self):
        row = ImportRow(
            record_type="service",
            data={"name": "Test", "duration_minutes": "0", "price": "100"},
            line_number=2,
        )
        errors = validate_row(row)
        assert any("pozitivan" in e.lower() for e in errors)

    def test_service_invalid_price(self):
        row = ImportRow(
            record_type="service",
            data={"name": "Test", "duration_minutes": "30", "price": "abc"},
            line_number=2,
        )
        errors = validate_row(row)
        assert any("cena" in e.lower() for e in errors)

    def test_employee_unknown_day(self):
        row = ImportRow(
            record_type="employee",
            data={
                "name": "Marko",
                "day": "nepoznat_dan",
                "start": "09:00",
                "end": "17:00",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("nepoznat dan" in e.lower() for e in errors)

    def test_employee_invalid_start_time(self):
        row = ImportRow(
            record_type="employee",
            data={
                "name": "Marko",
                "day": "ponedeljak",
                "start": "abc",
                "end": "17:00",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("start" in e.lower() for e in errors)

    def test_appointment_invalid_date(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "Šišanje",
                "employee": "Marko",
                "date": "abc",
                "start": "10:00",
                "end": "11:00",
                "client_name": "Milan",
                "client_phone": "061111222",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("datum" in e.lower() for e in errors)

    def test_appointment_invalid_start_time(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "Šišanje",
                "employee": "Marko",
                "date": "2026-08-15",
                "start": "abc",
                "end": "11:00",
                "client_name": "Milan",
                "client_phone": "061111222",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("start" in e.lower() for e in errors)

    def test_appointment_invalid_end_time(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "Šišanje",
                "employee": "Marko",
                "date": "2026-08-15",
                "start": "10:00",
                "end": "abc",
                "client_name": "Milan",
                "client_phone": "061111222",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("end" in e.lower() for e in errors)

    def test_appointment_missing_service_name(self):
        row = ImportRow(
            record_type="appointment",
            data={
                "name": "",
                "employee": "Marko",
                "date": "2026-08-15",
                "start": "10:00",
                "end": "11:00",
                "client_name": "Milan",
                "client_phone": "061111222",
            },
            line_number=2,
        )
        errors = validate_row(row)
        assert any("usluge" in e.lower() or "naziv" in e.lower() for e in errors)
