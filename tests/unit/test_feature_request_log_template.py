from __future__ import annotations

from src.models.godfather import FeatureRequestLog


def test_feature_request_log_has_template_column():
    col = FeatureRequestLog.__table__.columns["template"]
    assert str(col.type) == "VARCHAR(255)"


def test_template_orm_default_is_empty_string():
    fr = FeatureRequestLog(
        father_bot_id="father1",
        child_bot_id="frizer-e123",
        request_type="cancel_deadline",
        description="test",
    )
    assert fr.template == ""
