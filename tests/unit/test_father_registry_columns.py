"""F6-8: nove kolone FatherRegistry za orkestraciju."""
from src.models.godfather import FatherRegistry


def test_new_columns_exist_on_model():
    cols = {c.name for c in FatherRegistry.__table__.columns}
    assert {"port", "schema_name", "managed_by", "fail_count"} <= cols


def test_defaults():
    f = FatherRegistry(father_id="fx", api_key_hash="")
    assert f.managed_by == "static"
    assert f.fail_count == 0
    assert f.port is None
    assert f.schema_name is None
