from src.models.child import KnowledgeBase
from src.models.father import (
    BotRegistry,
    CrossBotConflict,
    CrossBotKBEntry,
    CrossBotPattern,
    MissingServiceCandidate,
)


def test_cross_bot_models_exist():
    assert CrossBotPattern.__tablename__ == "f_cross_bot_patterns"
    assert MissingServiceCandidate.__tablename__ == "f_missing_service_candidates"
    assert CrossBotKBEntry.__tablename__ == "f_cross_bot_kb_entries"
    assert CrossBotConflict.__tablename__ == "f_cross_bot_conflicts"


def test_bot_registry_cross_learning_column():
    cols = {c.name for c in BotRegistry.__table__.columns}
    assert "cross_learning_enabled" in cols
    assert "industry_category" in cols
    assert BotRegistry.__table__.c.cross_learning_enabled.default.arg is True


def test_knowledge_base_cross_bot_columns():
    cols = {c.name for c in KnowledgeBase.__table__.columns}
    assert "cross_bot_source" in cols
    assert "source_template" in cols
    assert "source_bot_id" in cols
    assert "template_version" in cols