from __future__ import annotations

import csv
import io
from datetime import date, time

import pytest

from src.services.import_parser import (
    ImportRow,
    ValidationError,
    parse_import_csv,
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
        row = ImportRow(record_type="service", data={
            "name": "Šišanje", "duration_minutes": "30", "price": "1500",
        }, line_number=2)
        errors = validate_row(row)
        assert len(errors) == 0

    def test_service_missing_name(self):
        row = ImportRow(record_type="service", data={
            "name": "", "duration_minutes": "30", "price": "1500",
        }, line_number=2)
        errors = validate_row(row)
        assert any("naziv" in e.lower() for e in errors)

    def test_service_invalid_duration(self):
        row = ImportRow(record_type="service", data={
            "name": "Test", "duration_minutes": "abc", "price": "100",
        }, line_number=2)
        errors = validate_row(row)
        assert any("trajanje" in e.lower() for e in errors)

    def test_valid_employee(self):
        row = ImportRow(record_type="employee", data={
            "name": "Marko", "phone": "062123456",
            "day": "ponedeljak", "start": "09:00", "end": "17:00",
        }, line_number=2)
        errors = validate_row(row)
        assert len(errors) == 0

    def test_employee_missing_name(self):
        row = ImportRow(record_type="employee", data={
            "name": "", "phone": "062123456",
        }, line_number=2)
        errors = validate_row(row)
        assert any("ime" in e.lower() for e in errors)

    def test_employee_invalid_time(self):
        row = ImportRow(record_type="employee", data={
            "name": "Marko", "phone": "062123456",
            "day": "ponedeljak", "start": "09:00", "end": "25:00",
        }, line_number=2)
        errors = validate_row(row)
        assert any("end" in e.lower() for e in errors) or any("vreme" in e.lower() for e in errors)

    def test_valid_appointment(self):
        row = ImportRow(record_type="appointment", data={
            "name": "Šišanje", "employee": "Marko",
            "date": "2026-08-15", "start": "10:00", "end": "11:00",
            "client_name": "Milan", "client_phone": "061111222",
        }, line_number=2)
        errors = validate_row(row)
        assert len(errors) == 0

    def test_appointment_missing_client(self):
        row = ImportRow(record_type="appointment", data={
            "name": "Šišanje", "employee": "Marko",
            "date": "2026-08-15", "start": "10:00", "end": "11:00",
            "client_name": "", "client_phone": "",
        }, line_number=2)
        errors = validate_row(row)
        assert any("klijent" in e.lower() for e in errors)

    def test_unknown_type_raises(self):
        row = ImportRow(record_type="unknown", data={}, line_number=2)
        errors = validate_row(row)
        assert any("unknown" in e.lower() or "nepoznat" in e.lower() for e in errors)
