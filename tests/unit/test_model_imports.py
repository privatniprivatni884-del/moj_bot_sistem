import pytest
from sqlalchemy import inspect

from src.models.father import (
    FATHER_SCHEMA,
    AiCostLog,
    AiDecision,
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
)


def test_abtest_models_exist():
    assert Experiment.__tablename__ == "f_experiments"
    assert ExperimentVariant.__tablename__ == "f_experiment_variants"
    assert ExperimentAssignment.__tablename__ == "f_experiment_assignments"
    assert ExperimentEvent.__tablename__ == "f_experiment_events"
    assert ExperimentResult.__tablename__ == "f_experiment_results"


def test_ai_decision_experiment_columns():
    cols = {c.name for c in AiDecision.__table__.columns}
    assert "experiment_id" in cols
    assert "experiment_variant_id" in cols


def test_ai_cost_log_experiment_columns():
    cols = {c.name for c in AiCostLog.__table__.columns}
    assert "experiment_id" in cols
    assert "experiment_variant_id" in cols
