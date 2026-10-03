"""Testovi za JSON serijalizaciju sa type preservation."""
from __future__ import annotations

import pickle
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from src.services.serialization import json_dumps, json_loads


def test_datetime_roundtrip():
    dt = datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc)
    assert json_loads(json_dumps({"dt": dt})) == {"dt": dt}


def test_date_roundtrip():
    d = date(2026, 8, 26)
    assert json_loads(json_dumps({"d": d})) == {"d": date(2026, 8, 26)}


def test_uuid_roundtrip():
    u = UUID("12345678-1234-5678-1234-567812345678")
    assert json_loads(json_dumps({"u": u})) == {"u": UUID("12345678-1234-5678-1234-567812345678")}


def test_decimal_roundtrip():
    d = Decimal("123.45")
    assert json_loads(json_dumps({"d": d})) == {"d": Decimal("123.45")}


def test_set_roundtrip():
    s = {1, 2, 3}
    result = json_loads(json_dumps({"s": s}))
    assert result == {"s": {1, 2, 3}}


def test_bytes_roundtrip():
    b = b"hello"
    assert json_loads(json_dumps({"b": b})) == {"b": b"hello"}


def test_nested_structure():
    data = {
        "dt": datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc),
        "items": [1, 2, {"nested": {"date": date(2026, 8, 25)}}],
        "tags": {"a", "b"},
    }
    result = json_loads(json_dumps(data))
    assert result["dt"] == datetime(2026, 8, 26, 14, 30, tzinfo=timezone.utc)
    assert result["items"][2]["nested"]["date"] == date(2026, 8, 25)
    assert result["tags"] == {"a", "b"}


def test_non_utf8_falls_back_to_pickle():
    """Podaci koji nisu UTF-8 (stari pickle) moraju da padnu na pickle fallback."""
    assert json_loads(pickle.dumps({"a": 1})) == {"a": 1}


def test_non_utf8_empty_dict_pickle():
    """Regresija: bytes 80057d942e iz frizer_e276ed25 persistence_entry."""
    assert json_loads(bytes([0x80, 0x05, 0x7D, 0x94, 0x2E])) == {}


def test_truly_garbage_bytes_raise():
    """Bajtovi koji nisu ni JSON ni pickle moraju i dalje pucati."""
    with pytest.raises(Exception):
        json_loads(b"\xff\xfe\xfd\xfcnot-valid")
