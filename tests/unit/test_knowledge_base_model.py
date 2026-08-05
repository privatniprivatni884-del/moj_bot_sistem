from __future__ import annotations

from sqlalchemy import inspect

from src.models.child import KnowledgeBase


def test_knowledge_base_has_tablename():
    assert hasattr(KnowledgeBase, "__tablename__")
    assert KnowledgeBase.__tablename__ == "knowledge_base"


def test_knowledge_base_columns():
    cols = {c.name for c in inspect(KnowledgeBase).columns}
    assert "owner_id" in cols
    assert "question" in cols
    assert "answer" in cols
    assert "keywords" in cols
    assert "usage_count" in cols
    assert "answered" in cols
    assert "id" in cols


def test_knowledge_base_defaults():
    cols = {c.name: c for c in inspect(KnowledgeBase).columns}
    assert cols["answer"].default.arg == ""
    assert cols["usage_count"].default.arg == 0
    assert cols["answered"].default.arg is False
