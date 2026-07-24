from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, time
from typing import Generator

HEADER_ALIASES = {
    "usluga": "service",
    "naziv": "name",
    "trajanje": "duration_minutes",
    "cena": "price",
    "opis": "description",
    "radnik": "employee",
    "telefon": "phone",
    "pocetak": "start",
    "kraj": "end",
    "datum": "date",
    "klijent": "client_name",
    "klijent telefon": "client_phone",
}

DAY_MAP = {
    "ponedeljak": 0,
    "pon": 0,
    "utorak": 1,
    "uto": 1,
    "sreda": 2,
    "sre": 2,
    "četvrtak": 3,
    "cetvrtak": 3,
    "čet": 3,
    "cet": 3,
    "petak": 4,
    "pet": 4,
    "subota": 5,
    "sub": 5,
    "nedelja": 6,
    "ned": 6,
}

RECORD_TYPES = {"usluga": "service", "radnik": "employee", "termin": "appointment"}

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


class ValidationError(Exception):
    pass


@dataclass(slots=True)
class ImportRow:
    record_type: str
    data: dict[str, str]
    line_number: int = 0
    errors: list[str] | None = None


def _normalise_header(raw: str) -> list[str]:
    parts = [c.strip().lower() for c in csv.reader([raw]).__next__()]
    aliases = HEADER_ALIASES
    return [aliases.get(p, p) for p in parts]


def stream_import_csv(text: str) -> Generator[ImportRow, None, None]:
    if not text or not text.strip():
        raise ValidationError("CSV fajl je prazan")

    reader = csv.reader(io.StringIO(text))
    raw_header = next(reader, None)
    if raw_header is None:
        raise ValidationError("CSV fajl nema header red")

    headers = _normalise_header(",".join(raw_header))
    if "service" not in headers:
        raise ValidationError("CSV fajl nema validan header")

    nh = len(headers)
    record_types = RECORD_TYPES

    for i, row in enumerate(reader, start=2):
        stripped = [c.strip() for c in row]
        if not _any_nonempty(stripped):
            continue

        data = {}
        for idx in range(nh):
            data[headers[idx]] = stripped[idx] if idx < len(stripped) else ""

        raw_type = data.pop("service", "").lower()
        rtype = record_types.get(raw_type)
        if rtype is None:
            raise ValidationError(f"Red {i}: nepoznat tip '{raw_type}'")

        yield ImportRow(record_type=rtype, data=data, line_number=i)


def _any_nonempty(vals: list[str]) -> bool:
    for v in vals:
        if v:
            return True
    return False


def parse_import_csv(text: str) -> list[ImportRow]:
    return list(stream_import_csv(text))


def _parse_time(value: str) -> time | None:
    if not value:
        return None
    m = _TIME_RE.match(value.strip())
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2))
    if h > 23 or mn > 59:
        return None
    return time(h, mn)


def _parse_date(value: str) -> date | None:
    if not value:
        return None
    parts = value.strip().split("-")
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def validate_row(row: ImportRow) -> list[str]:
    errors: list[str] = []
    d = row.data

    if row.record_type == "service":
        if not d.get("name", "").strip():
            errors.append("Nedostaje naziv usluge")
        dur_raw = d.get("duration_minutes", "").strip()
        if dur_raw:
            try:
                val = int(dur_raw)
                if val <= 0:
                    errors.append("Trajanje mora biti pozitivan broj")
            except ValueError:
                errors.append("Trajanje mora biti broj (minuti)")
        price_raw = d.get("price", "").strip()
        if price_raw:
            try:
                float(price_raw)
            except ValueError:
                errors.append("Cena mora biti broj")

    elif row.record_type == "employee":
        if not d.get("name", "").strip():
            errors.append("Nedostaje ime radnika")
        day_raw = d.get("day", "").strip().lower()
        if day_raw:
            if day_raw not in DAY_MAP:
                errors.append(f"Nepoznat dan '{day_raw}'")
        else:
            errors.append("Nedostaje dan")
        start_raw = d.get("start", "").strip()
        end_raw = d.get("end", "").strip()
        if start_raw and _parse_time(start_raw) is None:
            errors.append(f"Neispravno start vreme '{start_raw}'")
        if end_raw and _parse_time(end_raw) is None:
            errors.append(f"Neispravno end vreme '{end_raw}'")

    elif row.record_type == "appointment":
        if not d.get("client_name", "").strip() and not d.get("client_phone", "").strip():
            errors.append("Nedostaje ime klijenta ili telefon")
        date_raw = d.get("date", "").strip()
        if date_raw and _parse_date(date_raw) is None:
            errors.append(f"Neispravan datum '{date_raw}'")
        start_raw = d.get("start", "").strip()
        end_raw = d.get("end", "").strip()
        if start_raw and _parse_time(start_raw) is None:
            errors.append(f"Neispravno start vreme '{start_raw}'")
        if end_raw and _parse_time(end_raw) is None:
            errors.append(f"Neispravno end vreme '{end_raw}'")
        if not d.get("name", "").strip():
            errors.append("Nedostaje naziv usluge za termin")

    else:
        errors.append(f"Nepoznat tip '{row.record_type}'")

    return errors
