# tests/unit/test_autoapprove.py

from src.father.selfimprove.autoapprove import (
    ELIGIBLE_GAP_TYPES,
    is_complete,
    is_eligible_gap_type,
    is_valid,
)


def test_eligible_gap_types_exclude_schedule():
    assert "service" in ELIGIBLE_GAP_TYPES
    assert "location" in ELIGIBLE_GAP_TYPES
    assert "kb_answer" in ELIGIBLE_GAP_TYPES
    assert "schedule_override" not in ELIGIBLE_GAP_TYPES


def test_is_eligible_gap_type():
    assert is_eligible_gap_type({"gap_type": "service"}) is True
    assert is_eligible_gap_type({"gap_type": "schedule_override"}) is False
    assert is_eligible_gap_type({"gap_type": "unknown"}) is False


def test_is_complete_service():
    assert is_complete({"gap_type": "service", "name": "sisanje", "price": 1500, "duration_minutes": 30}) is True
    assert is_complete({"gap_type": "service", "name": "sisanje"}) is False


def test_is_complete_location():
    assert is_complete({"gap_type": "location", "address": "Bulevar 12"}) is True
    assert is_complete({"gap_type": "location", "name": "Lokacija"}) is False


def test_is_complete_kb_answer():
    assert is_complete({"gap_type": "kb_answer", "question": "cena?", "answer": "800 RSD"}) is True
    assert is_complete({"gap_type": "kb_answer", "question": "cena?"}) is False


def test_is_valid_service_positive_numerics():
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 30}) is True
    assert is_valid({"gap_type": "service", "price": 0, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": -5, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 0}) is False
    assert is_valid({"gap_type": "service", "price": "abc", "duration_minutes": 30}) is False
