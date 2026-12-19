import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.cohort_criteria import (
    _matches_criteria,
)


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

def test_matches_criteria_intent():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 10, "value_tier": 500, "min_appointments": 2, "geo": "RS"}
    criteria = {"intent": ["price", "booking"], "template": ["beauty"]}
    assert _matches_criteria(profile, criteria) is True

def test_matches_criteria_intent_mismatch():
    profile = {"intent": "schedule", "template": "beauty", "tenure_days": 10, "value_tier": 500, "min_appointments": 2}
    criteria = {"intent": ["price", "booking"]}
    assert _matches_criteria(profile, criteria) is False

def test_matches_criteria_tenure_range():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 15, "value_tier": 500, "min_appointments": 2}
    criteria = {"tenure_days_min": 10, "tenure_days_max": 30}
    assert _matches_criteria(profile, criteria) is True

def test_matches_criteria_tenure_out_of_range():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 5, "value_tier": 500, "min_appointments": 2}
    criteria = {"tenure_days_min": 10, "tenure_days_max": 30}
    assert _matches_criteria(profile, criteria) is False

def test_matches_criteria_value_tier():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 15, "value_tier": 1500, "min_appointments": 5}
    criteria = {"value_tier_min": 1000, "value_tier_max": 5000}
    assert _matches_criteria(profile, criteria) is True

def test_matches_criteria_min_appointments():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 15, "value_tier": 500, "min_appointments": 5}
    criteria = {"min_appointments": 3}
    assert _matches_criteria(profile, criteria) is True

def test_matches_criteria_empty_criteria():
    profile = {"intent": "price", "template": "beauty", "tenure_days": 100, "value_tier": 100, "min_appointments": 1}
    criteria = {}
    assert _matches_criteria(profile, criteria) is True  # empty criteria = match all
