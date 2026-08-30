from __future__ import annotations

import pytest
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.selfimprove.guardrails import (
    check_guardrails,
    evaluate_cost_guardrail,
    evaluate_outcome_guardrail,
)
from src.models import (
    AiCostLog,
    Experiment,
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
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def sm():
    """Override conftest sm fixture with metadata fix and JSONB support."""
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    _fix_metadata_keys()
    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    Experiment.__table__,
                    ExperimentVariant.__table__,
                    ExperimentResult.__table__,
                    AiCostLog.__table__,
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
    """Point guardrails.get_sessionmaker at the in-memory sessionmaker."""
    import src.father.selfimprove.guardrails as guard_mod

    monkeypatch.setattr(guard_mod, "get_sessionmaker", lambda _: sm)
    return sm


async def _create_experiment(
    sm, *, guardrail_config=None, status="running"
) -> tuple[int, int, int]:
    """Create an experiment with control+treatment variants; return (exp_id, control_id, treatment_id)."""
    async with sm() as session:
        exp = Experiment(
            name="guardrail_exp",
            description="",
            status=status,
            variant_type="prompt",
            traffic_allocation={},
            holdout_percentage=0.05,
            guardrail_config=guardrail_config,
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


@pytest.fixture
async def running_experiment(patched_guardrails) -> tuple[int, int, int]:
    guardrail_config = {"enabled": True, "max_cost": 10.0, "p_value_threshold": 0.05}
    return await _create_experiment(
        patched_guardrails, guardrail_config=guardrail_config, status="running"
    )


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


@pytest.mark.asyncio
async def test_evaluate_cost_guardrail(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Cost guardrail is breached when summed variant cost exceeds threshold."""
    exp_id, control_id, treatment_id = running_experiment
    await _add_cost_log(patched_guardrails, exp_id, treatment_id, 0.6)
    await _add_cost_log(patched_guardrails, exp_id, treatment_id, 0.5)

    assert await evaluate_cost_guardrail(exp_id, treatment_id, 1.0) is True
    assert await evaluate_cost_guardrail(exp_id, treatment_id, 2.0) is False
    assert await evaluate_cost_guardrail(exp_id, control_id, 1.0) is False


@pytest.mark.asyncio
async def test_evaluate_outcome_guardrail_worsened_status(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """A latest result marked worsened trips the outcome guardrail."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_experiment_result(
        patched_guardrails, exp_id, treatment_id, p_value=0.01, outcome_status="worsened"
    )
    assert await evaluate_outcome_guardrail(exp_id, treatment_id, 0.05) is True


@pytest.mark.asyncio
async def test_evaluate_outcome_guardrail_pvalue_below_threshold(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Low p-value without worsened status still trips the guardrail."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_experiment_result(
        patched_guardrails, exp_id, treatment_id, p_value=0.01, outcome_status="no_change"
    )
    assert await evaluate_outcome_guardrail(exp_id, treatment_id, 0.05) is True


@pytest.mark.asyncio
async def test_evaluate_outcome_guardrail_improved_not_breached(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Significant improvement must NOT trip the outcome guardrail."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_experiment_result(
        patched_guardrails, exp_id, treatment_id, p_value=0.01, outcome_status="improved"
    )
    assert await evaluate_outcome_guardrail(exp_id, treatment_id, 0.05) is False


@pytest.mark.asyncio
async def test_evaluate_outcome_guardrail_no_breach(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Non-significant p-value does not trip the guardrail."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_experiment_result(
        patched_guardrails, exp_id, treatment_id, p_value=0.8, outcome_status="no_change"
    )
    assert await evaluate_outcome_guardrail(exp_id, treatment_id, 0.05) is False


@pytest.mark.asyncio
async def test_evaluate_outcome_guardrail_no_result(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Missing result data never trips the guardrail."""
    exp_id, _control_id, treatment_id = running_experiment
    assert await evaluate_outcome_guardrail(exp_id, treatment_id, 0.05) is False


@pytest.mark.asyncio
async def test_check_guardrails_no_breach_keeps_running(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """No breach -> not paused, experiment stays running."""
    exp_id, _control_id, _treatment_id = running_experiment
    result = await check_guardrails(exp_id)
    assert result.paused is False
    assert result.reason == ""
    async with patched_guardrails() as session:
        exp = await session.get(Experiment, exp_id)
        assert exp.status == "running"


@pytest.mark.asyncio
async def test_check_guardrails_cost_breach_auto_pauses(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Cost breach -> paused=True, reason mentions cost, status flips to paused."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_cost_log(patched_guardrails, exp_id, treatment_id, 12.0)

    result = await check_guardrails(exp_id)
    assert result.paused is True
    assert "cost" in result.reason
    assert result.variant_id == treatment_id

    async with patched_guardrails() as session:
        exp = await session.get(Experiment, exp_id)
        assert exp.status == "paused"


@pytest.mark.asyncio
async def test_check_guardrails_outcome_breach_auto_pauses(
    patched_guardrails, running_experiment: tuple[int, int, int]
):
    """Outcome breach -> paused=True, reason mentions outcome, status flips to paused."""
    exp_id, _control_id, treatment_id = running_experiment
    await _add_experiment_result(
        patched_guardrails, exp_id, treatment_id, p_value=0.01, outcome_status="worsened"
    )

    result = await check_guardrails(exp_id)
    assert result.paused is True
    assert "outcome" in result.reason
    assert result.variant_id == treatment_id

    async with patched_guardrails() as session:
        exp = await session.get(Experiment, exp_id)
        assert exp.status == "paused"


@pytest.mark.asyncio
async def test_check_guardrails_disabled(patched_guardrails):
    """Explicitly disabled guardrails never pause, even on cost breach."""
    exp_id, _control_id, treatment_id = await _create_experiment(
        patched_guardrails,
        guardrail_config={"enabled": False, "max_cost": 0.01, "p_value_threshold": 0.05},
        status="running",
    )
    await _add_cost_log(patched_guardrails, exp_id, treatment_id, 50.0)

    result = await check_guardrails(exp_id)
    assert result.paused is False

    async with patched_guardrails() as session:
        exp = await session.get(Experiment, exp_id)
        assert exp.status == "running"


@pytest.mark.asyncio
async def test_check_guardrails_not_running(patched_guardrails):
    """Non-running experiments are not guardrail-checked or paused."""
    exp_id, _control_id, treatment_id = await _create_experiment(
        patched_guardrails, guardrail_config={"enabled": True, "max_cost": 0.01}, status="draft"
    )
    await _add_cost_log(patched_guardrails, exp_id, treatment_id, 99.0)

    result = await check_guardrails(exp_id)
    assert result.paused is False


@pytest.mark.asyncio
async def test_check_guardrails_missing_experiment_raises(patched_guardrails):
    with pytest.raises(ValueError):
        await check_guardrails(99999)
