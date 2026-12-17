from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.selfimprove.outcome_tracker import OutcomeMeasurement
from src.models import (
    AiCostLog,
    AiDecision,
    Experiment,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.base import Base


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


def _fix_metadata_keys():
    exp_tables = {
        "f_experiments",
        "f_experiment_variants",
        "f_experiment_results",
        "ai_cost_log",
        "f_ai_decisions",
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def sm(tmp_db_path):
    engine = create_async_engine(tmp_db_path, echo=False)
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
def patched_analysis(sm, monkeypatch):
    import src.father.selfimprove.analysis as analysis_mod

    monkeypatch.setattr(analysis_mod, "get_sessionmaker", lambda _: sm)
    return sm


def _outcome(decision_id, value, p_value, status, before=10, after=5):
    return OutcomeMeasurement(
        decision_id=decision_id,
        bot_id="bot1",
        metric_type="question_reduction",
        metric_value=value,
        measurement_window_days=7,
        sample_before=before,
        sample_after=after,
        p_value=p_value,
        outcome_status=status,
        details="{}",
    )


async def _seed_experiment(sm):
    async with sm() as session:
        exp = Experiment(
            name="analysis_exp",
            description="d",
            status="running",
            variant_type="prompt",
            traffic_allocation={},
        )
        session.add(exp)
        await session.flush()
        control = ExperimentVariant(
            experiment_id=exp.id, name="control", config={}, weight=1.0, is_control=True
        )
        variant_a = ExperimentVariant(
            experiment_id=exp.id, name="variant_a", config={}, weight=1.0, is_control=False
        )
        session.add_all([control, variant_a])
        await session.flush()
        d1 = AiDecision(
            decision_type="proposal",
            status="applied",
            experiment_id=exp.id,
            experiment_variant_id=variant_a.id,
            gap_key="g1",
        )
        d2 = AiDecision(
            decision_type="proposal",
            status="applied",
            experiment_id=exp.id,
            experiment_variant_id=variant_a.id,
            gap_key="g2",
        )
        session.add_all([d1, d2])
        await session.flush()
        log1 = AiCostLog(
            experiment_id=exp.id,
            experiment_variant_id=variant_a.id,
            cost=1.0,
            input_tokens=100,
            output_tokens=50,
            model="m1",
            success=True,
        )
        log2 = AiCostLog(
            experiment_id=exp.id,
            experiment_variant_id=variant_a.id,
            cost=3.0,
            input_tokens=200,
            output_tokens=100,
            model="m1",
            success=False,
        )
        session.add_all([log1, log2])
        await session.flush()

        log_ctrl = AiCostLog(
            experiment_id=exp.id,
            experiment_variant_id=control.id,
            cost=2.0,
            input_tokens=50,
            output_tokens=25,
            model="m1",
            success=True,
        )
        session.add(log_ctrl)
        await session.commit()
        ids = {
            "exp_id": exp.id,
            "control_id": control.id,
            "variant_a_id": variant_a.id,
            "d1_id": d1.id,
            "d2_id": d2.id,
        }
    return ids


@pytest.mark.asyncio
async def test_compute_variant_metrics_aggregates_cost_tokens_and_outcome(
    sm, patched_analysis, monkeypatch
):
    from src.father.selfimprove import analysis

    ids = await _seed_experiment(sm)
    d1_id = ids["d1_id"]
    d2_id = ids["d2_id"]

    async def fake_measure(decision_id, window_days, db_cfg=None):
        assert window_days == 7
        if decision_id == d1_id:
            return _outcome(d1_id, 0.5, 0.01, "improved")
        return _outcome(d2_id, 0.3, 0.05, "improved")

    monkeypatch.setattr(analysis, "measure_outcome", fake_measure)

    metrics = await analysis.compute_variant_metrics(ids["exp_id"], ids["variant_a_id"], 7)

    assert metrics.experiment_id == ids["exp_id"]
    assert metrics.variant_id == ids["variant_a_id"]
    assert metrics.variant_name == "variant_a"
    assert metrics.is_control is False
    assert metrics.window_days == 7
    # two decisions measured
    assert metrics.sample_size == 2
    # mean reduction of 0.5 and 0.3
    assert metrics.question_reduction_rate == pytest.approx(0.4)
    # min p_value
    assert metrics.p_value == pytest.approx(0.01)
    # 4.0 total cost / 2 = 2.0 per interaction
    assert metrics.cost_per_interaction == pytest.approx(2.0)
    # (100+50)+(200+100) = 450 tokens / 2 = 225
    assert metrics.tokens_per_interaction == pytest.approx(225.0)
    # 1 of 2 cost logs succeeded
    assert metrics.success_rate == pytest.approx(0.5)


@pytest.mark.asyncio
async def test_compute_variant_metrics_insufficient_data(sm, patched_analysis, monkeypatch):
    from src.father.selfimprove import analysis

    ids = await _seed_experiment(sm)

    async def none_measure(*a, **k):
        return None

    monkeypatch.setattr(analysis, "measure_outcome", none_measure)

    metrics = await analysis.compute_variant_metrics(ids["exp_id"], ids["variant_a_id"], 7)
    assert metrics.sample_size == 0
    assert metrics.question_reduction_rate is None
    assert metrics.outcome_status in ("insufficient_data", None)


@pytest.mark.asyncio
async def test_aggregate_results_per_variant(sm, patched_analysis, monkeypatch):
    from src.father.selfimprove import analysis

    ids = await _seed_experiment(sm)

    async def fake_measure(decision_id, window_days, db_cfg=None):
        return _outcome(decision_id, 0.4, 0.02, "improved")

    monkeypatch.setattr(analysis, "measure_outcome", fake_measure)

    results = await analysis.aggregate_results(ids["exp_id"])

    assert results.experiment_id == ids["exp_id"]
    assert len(results.variants) == 2
    by_name = {v.variant_name: v for v in results.variants}
    assert "control" in by_name and "variant_a" in by_name


@pytest.mark.asyncio
async def test_persist_results_upserts_on_unique_constraint(sm, patched_analysis):
    from src.father.selfimprove import analysis

    ids = await _seed_experiment(sm)
    v = analysis.VariantMetrics(
        experiment_id=ids["exp_id"],
        variant_id=ids["variant_a_id"],
        variant_name="variant_a",
        is_control=False,
        window_days=7,
        sample_size=2,
        question_reduction_rate=0.4,
        p_value=0.01,
        outcome_status="improved",
        cost_per_interaction=2.0,
        tokens_per_interaction=225.0,
        success_rate=0.5,
    )
    results = analysis.ExperimentResults(experiment_id=ids["exp_id"], window_days=7, variants=[v])

    await analysis.persist_results(ids["exp_id"], results)

    async with sm() as session:
        rows = (await session.execute(select(ExperimentResult))).scalars().all()
        assert len(rows) == 1
        row = rows[0]
        assert row.experiment_id == ids["exp_id"]
        assert row.variant_id == ids["variant_a_id"]
        assert row.window_days == 7
        assert row.sample_size == 2
        assert row.question_reduction_rate == pytest.approx(0.4)
        assert row.p_value == pytest.approx(0.01)
        assert row.outcome_status == "improved"
        assert row.cost_per_interaction == pytest.approx(2.0)
        assert row.tokens_per_interaction == pytest.approx(225.0)
        assert row.success_rate == pytest.approx(0.5)

    # upsert again — should still be one row
    await analysis.persist_results(ids["exp_id"], results)
    async with sm() as session:
        rows = (await session.execute(select(ExperimentResult))).scalars().all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_cost_per_interaction_uses_cost_count_when_no_outcome(
    sm, patched_analysis, monkeypatch
):
    """cost_per_interaction/tokens_per_interaction divide by cost-log rows, not outcome sample size."""
    from src.father.selfimprove import analysis

    ids = await _seed_experiment(sm)

    # measure_outcome returns None for every decision -> sample_size == 0, but cost logs exist (2 rows)
    async def none_measure(*a, **k):
        return None

    monkeypatch.setattr(analysis, "measure_outcome", none_measure)

    metrics = await analysis.compute_variant_metrics(ids["exp_id"], ids["variant_a_id"], 7)

    assert metrics.sample_size == 0
    # 2 cost rows for variant_a: total cost 4.0, tokens 450
    assert metrics.cost_per_interaction == pytest.approx(4.0 / 2)
    assert metrics.tokens_per_interaction == pytest.approx(450.0 / 2)
    # 1 of 2 cost rows succeeded
    assert metrics.success_rate == pytest.approx(0.5)
