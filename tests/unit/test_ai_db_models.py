from __future__ import annotations

import pytest
from sqlalchemy import BigInteger, inspect

from src.models.child import BotAnswer, BotQuestion
from src.models.father import (
    AiCostLog,
    AiDecision,
    AiDecisionLog,
    AiInsight,
    BotRegistry,
    OutcomeMeasurement,
    QuestionLog,
    SupervisorReport,
)


@pytest.mark.parametrize("model", [AiInsight, AiDecision, AiCostLog, AiDecisionLog])
def test_father_models_have_tablename(model):
    assert hasattr(model, "__tablename__")


def test_ai_insight_columns():
    cols = {c.name for c in inspect(AiInsight).columns}
    assert "bot_id" in cols
    assert "insight_type" in cols
    assert "severity" in cols


def test_ai_decision_columns():
    cols = {c.name for c in inspect(AiDecision).columns}
    assert "decision_type" in cols
    assert "status" in cols
    assert "risk_level" in cols
    assert "escalated_to" in cols


def test_ai_cost_log_columns():
    cols = {c.name for c in inspect(AiCostLog).columns}
    assert "input_tokens" in cols
    assert "output_tokens" in cols
    assert "cost" in cols


def test_ai_decision_log_columns():
    cols = {c.name for c in inspect(AiDecisionLog).columns}
    assert "decision_id" in cols
    assert "event_type" in cols
    assert "actor" in cols


@pytest.mark.parametrize("model", [BotQuestion, BotAnswer])
def test_child_models_have_tablename(model):
    assert hasattr(model, "__tablename__")


def test_bot_question_columns():
    cols = {c.name for c in inspect(BotQuestion).columns}
    assert "question" in cols
    assert "status" in cols
    assert "owner_id" in cols


def test_bot_registry_owner_telegram_id_is_bigint():
    col = inspect(BotRegistry).columns["owner_telegram_id"]
    assert isinstance(col.type, BigInteger)


def test_supervisor_report_tablename_and_schema():
    assert SupervisorReport.__tablename__ == "supervisor_reports"
    assert SupervisorReport.__table_args__ == {"schema": "father"}


def test_supervisor_report_columns():
    cols = {c.name for c in inspect(SupervisorReport).columns}
    assert {
        "id",
        "period",
        "period_start",
        "period_end",
        "total_bots",
        "total_appointments",
        "total_insights",
        "total_escalations",
        "silent_bots",
        "summary",
        "details_json",
    } <= cols


def test_ai_decision_has_outcome_columns():
    cols = {c.name for c in AiDecision.__table__.columns}
    expected = {"outcome_status", "first_measured_at", "last_measured_at", "outcome_summary", "rollback_info"}
    assert expected.issubset(cols), f"Missing columns: {expected - cols}"


def test_question_log_model_exists():
    assert QuestionLog.__tablename__ == "f_question_log"
    cols = {c.name for c in QuestionLog.__table__.columns}
    assert {"bot_id", "question_text", "detected_intent", "language"}.issubset(cols)


def test_outcome_measurement_model_exists():
    assert OutcomeMeasurement.__tablename__ == "f_outcome_measurements"
    cols = {c.name for c in OutcomeMeasurement.__table__.columns}
    assert {"decision_id", "metric_type", "metric_value", "outcome_status", "p_value"}.issubset(cols)
