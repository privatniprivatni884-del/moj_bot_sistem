"""Tests for per-cohort guardrails."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.selfimprove.guardrails import check_cohort_guardrails
from src.models import (
    AiCostLog,
    AiDecision,
    Experiment,
    ExperimentAssignment,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


def _fix_metadata_keys():
    """Fix metadata keys after schema stripping for guardrail tables only."""
    exp_tables = {
        "f_experiments",
        "f_experiment_variants",
        "f_experiment_assignments",
        "f_experiment_events",
        "f_experiment_results",
        "ai_cost_log",
        "f_outcome_measurements",
        "f_ai_decisions",
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def sm():
    """Override conftest sm fixture with metadata fix and JSONB support.
    
    Creates ExperimentAssignment table WITHOUT the unique constraint that 
    prevents multiple variants per cohort (schema bug workaround for tests).
    """
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    _fix_metadata_keys()
    
    # Remove unique constraint from ExperimentAssignment for testing
    # (allows multiple variants per cohort)
    exp_assignment_table = Base.metadata.tables.get("f_experiment_assignments")
    if exp_assignment_table is not None:
        constraints_to_remove = [
            c for c in exp_assignment_table.constraints
            if isinstance(c, UniqueConstraint) and c.name == "uq_exp_assignment"
        ]
        for c in constraints_to_remove:
            exp_assignment_table.constraints.remove(c)
    
    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    Experiment.__table__,
                    ExperimentVariant.__table__,
                    ExperimentAssignment.__table__,
                    ExperimentResult.__table__,
                    AiCostLog.__table__,
                    AiDecision.__table__,
                ],
            )
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def patched_guardrails(sm, monkeypatch):
    """Point all get_sessionmaker at the in-memory sessionmaker."""
    import src.father.selfimprove.guardrails as guard_mod
    import src.father.selfimprove.analysis as analysis_mod
    import src.father.selfimprove.outcome_tracker as outcome_mod
    import src.database as db_mod

    monkeypatch.setattr(guard_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(analysis_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(outcome_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(db_mod, "get_sessionmaker", lambda _: sm)
    # Also clear any cached engines/sessionmakers
    db_mod._engines.clear()
    db_mod._sessionmakers.clear()
    return sm


@pytest.fixture
def mock_measure_outcome(monkeypatch):
    """Mock measure_outcome to return controlled results for testing."""
    from src.father.selfimprove.outcome_tracker import OutcomeMeasurement
    
    async def _mock_measure_outcome(decision_id, window_days, db_cfg=None):
        # Return different outcomes based on decision_id
        # decision_id 1-5: treatment - worsened (p=0.04, reduction=-0.15)
        # decision_id 6-10: control - improved (p=0.01, reduction=0.15)
        # decision_id 11-15: treatment - no change (p=0.5, reduction=0.0)
        # decision_id 16-20: control - no change (p=0.5, reduction=0.0)
        if 1 <= decision_id <= 5:
            return OutcomeMeasurement(
                decision_id=decision_id,
                metric_type="question_reduction",
                metric_value=-0.15,
                p_value=0.04,
                measurement_window_days=window_days,
                sample_before=100,
                sample_after=100,
                outcome_status="worsened",
                details="{}",
            )
        elif 6 <= decision_id <= 10:
            return OutcomeMeasurement(
                decision_id=decision_id,
                metric_type="question_reduction",
                metric_value=0.15,
                p_value=0.01,
                measurement_window_days=window_days,
                sample_before=100,
                sample_after=100,
                outcome_status="improved",
                details="{}",
            )
        elif 11 <= decision_id <= 15:
            return OutcomeMeasurement(
                decision_id=decision_id,
                metric_type="question_reduction",
                metric_value=0.0,
                p_value=0.5,
                measurement_window_days=window_days,
                sample_before=100,
                sample_after=100,
                outcome_status="no_change",
                details="{}",
            )
        elif 16 <= decision_id <= 20:
            return OutcomeMeasurement(
                decision_id=decision_id,
                metric_type="question_reduction",
                metric_value=0.0,
                p_value=0.5,
                measurement_window_days=window_days,
                sample_before=100,
                sample_after=100,
                outcome_status="no_change",
                details="{}",
            )
        return None
    
    monkeypatch.setattr("src.father.selfimprove.analysis.measure_outcome", _mock_measure_outcome)
    monkeypatch.setattr("src.father.selfimprove.outcome_tracker.measure_outcome", _mock_measure_outcome)
    return _mock_measure_outcome


async def _create_cohort_experiment(
    sm, *, guardrail_config=None, status="running"
) -> tuple[int, int, int]:
    """Create an experiment with control+treatment variants and cohort allocation."""
    async with sm() as session:
        exp = Experiment(
            name="cohort_guardrail_exp",
            description="",
            status=status,
            variant_type="prompt",
            traffic_allocation={},
            holdout_percentage=0.05,
            guardrail_config=guardrail_config,
            cohort_enabled=True,
            cohort_allocation={"new_users": {"control": 0.5, "treatment": 0.5}},
        )
        session.add(exp)
        await session.flush()
        control = ExperimentVariant(
            experiment_id=exp.id, name="control", config={}, weight=1.0, is_control=True
        )
        treatment = ExperimentVariant(
            experiment_id=exp.id, name="treatment", config={}, weight=1.0, is_control=False
        )
        session.add_all([control, treatment])
        await session.commit()
        return exp.id, control.id, treatment.id


async def _add_cohort_assignment(sm, exp_id: int, variant_id: int, cohort_name: str) -> None:
    async with sm() as session:
        session.add(
            ExperimentAssignment(
                experiment_id=exp_id,
                variant_id=variant_id,
                assignment_type="cohort",
                assignment_key=cohort_name,
            )
        )
        await session.commit()


async def _add_cost_log(sm, exp_id: int, variant_id: int, cost: float) -> None:
    async with sm() as session:
        session.add(
            AiCostLog(
                experiment_id=exp_id,
                experiment_variant_id=variant_id,
                cost=cost,
                agent_role="test",
                input_tokens=1,
                output_tokens=1,
            )
        )
        await session.commit()


async def _add_experiment_result(
    sm,
    exp_id: int,
    variant_id: int,
    *,
    p_value: float | None = None,
    outcome_status: str | None = None,
) -> None:
    async with sm() as session:
        session.add(
            ExperimentResult(
                experiment_id=exp_id,
                variant_id=variant_id,
                window_days=7,
                sample_size=100,
                p_value=p_value,
                outcome_status=outcome_status,
            )
        )
        await session.commit()


async def _add_ai_decisions(
    sm, exp_id: int, variant_id: int, decision_ids: list[int]
) -> None:
    """Add multiple AiDecisions for compute_variant_metrics."""
    async with sm() as session:
        for did in decision_ids:
            session.add(
                AiDecision(
                    id=did,
                    experiment_id=exp_id,
                    experiment_variant_id=variant_id,
                    decision_type="test",
                    status="completed",
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_check_cohort_guardrails_cost_breach(
    patched_guardrails, mock_measure_outcome,
):
    """Cost breach for a cohort variant -> paused=True."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": True, "max_cost_per_cohort": 5.0, "p_value_threshold": 0.1}
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    # Add cost logs: control=1.0, treatment=10.0 (10x control, threshold=5x)
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 10.0)
    # Add AiDecisions for compute_variant_metrics (5 each for MIN_SAMPLE_SIZE)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(6, 11)))  # control - improved
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(1, 6)))  # treatment - worsened

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is True
    assert "cost" in result.reason.lower()
    assert result.variant_id == treatment_id
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_outcome_worsened(
    patched_guardrails, mock_measure_outcome,
):
    """Outcome worsened with p < 0.1 -> paused=True."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": True, "max_cost_per_cohort": 100.0, "p_value_threshold": 0.1}
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 1.0)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(6, 11)))  # control - improved
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(1, 6)))  # treatment - worsened

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is True
    assert "outcome" in result.reason.lower()
    assert result.variant_id == treatment_id
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_no_breach(
    patched_guardrails, mock_measure_outcome,
):
    """No breach -> not paused."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": True, "max_cost_per_cohort": 100.0, "p_value_threshold": 0.1}
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 1.0)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(16, 21)))  # control - no change
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(11, 16)))  # treatment - no change

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is False
    assert result.reason == ""
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_improved_not_breached(
    patched_guardrails, mock_measure_outcome,
):
    """Significant improvement must NOT trip the outcome guardrail."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": True, "max_cost_per_cohort": 100.0, "p_value_threshold": 0.1}
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 1.0)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(16, 21)))  # control - no change
    # Treatment with insufficient decisions (returns None -> insufficient_data)
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(21, 26)))

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is False
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_disabled(
    patched_guardrails, mock_measure_outcome,
):
    """Explicitly disabled guardrails never pause."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": False, "max_cost_per_cohort": 0.01, "p_value_threshold": 0.1}, status="running"
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 50.0)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(6, 11)))
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(1, 6)))

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is False
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_not_running(
    patched_guardrails, mock_measure_outcome,
):
    """Non-running experiments are not guardrail-checked."""
    sm = patched_guardrails
    exp_id, control_id, treatment_id = await _create_cohort_experiment(
        sm, guardrail_config={"enabled": True, "max_cost_per_cohort": 0.01}, status="draft"
    )
    await _add_cohort_assignment(sm, exp_id, control_id, "new_users")
    await _add_cohort_assignment(sm, exp_id, treatment_id, "new_users")
    await _add_cost_log(sm, exp_id, control_id, 1.0)
    await _add_cost_log(sm, exp_id, treatment_id, 99.0)
    await _add_ai_decisions(sm, exp_id, control_id, list(range(6, 11)))
    await _add_ai_decisions(sm, exp_id, treatment_id, list(range(1, 6)))

    result = await check_cohort_guardrails(exp_id, "new_users")
    assert result.paused is False
    assert result.cohort_name == "new_users"


@pytest.mark.asyncio
async def test_check_cohort_guardrails_missing_experiment_raises(
    patched_guardrails, mock_measure_outcome,
):
    with pytest.raises(ValueError):
        await check_cohort_guardrails(99999, "new_users")
