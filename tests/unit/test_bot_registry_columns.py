"""Provenance kolone BotRegistry modela."""
from src.models.father import BotRegistry


def test_clone_provenance_columns_exist_on_model():
    cols = {c.name for c in BotRegistry.__table__.columns}
    assert {"father_id", "cloned_from"} <= cols


def test_father_id_is_nullable():
    col = BotRegistry.__table__.columns["father_id"]
    assert col.nullable is True


def test_cloned_from_is_nullable():
    col = BotRegistry.__table__.columns["cloned_from"]
    assert col.nullable is True
