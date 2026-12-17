from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.models import (
    AiCostLog,
    AiDecision,
    Experiment,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.base import Base
from tests.fixtures.fixtures_abtest import (
    abtest_bean as abtest_bean,
)
from tests.fixtures.fixtures_abtest import (
    abtest_patch as abtest_patch,
)
from tests.fixtures.fixtures_abtest import (
    abtest_sm as abtest_sm,
)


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
        "f_outcome_measurements",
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


@pytest.fixture(autouse=True)
def _reset_sequential_state():
    from src.father.selfimprove.sequential_test import reset_sequential_state

    reset_sequential_state()
    yield
    reset_sequential_state()


@pytest.fixture
def patched_modules(sm, monkeypatch):
    """Point all experiment-related get_sessionmaker calls at the in-memory sm."""
    import src.database as db_mod
    import src.father.selfimprove.analysis as analysis_mod
    import src.father.selfimprove.experiment as exp_mod
    import src.father.selfimprove.experiment_scheduler as sched_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(analysis_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(sched_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(db_mod, "get_sessionmaker", lambda _: sm)
    # guardrails module imports get_sessionmaker from src.database inside functions,
    # so patching src.database.get_sessionmaker covers it.
    return sm


async def _create_experiment(
    sm,
    *,
    name: str = "exp",
    status: str = "running",
    guardrail_config: dict | None = None,
    sequential_config: dict | None = None,
) -> tuple[int, int, int]:
    async with sm() as session:
        exp = Experiment(
            name=name,
            description="desc",
            status=status,
            variant_type="prompt",
            traffic_allocation={},
            holdout_percentage=0.0,
            guardrail_config=guardrail_config,
            sequential_config=sequential_config,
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


async def _add_cost_log(sm, exp_id: int, variant_id: int, cost: float) -> None:
    async with sm() as session:
        session.add(
            AiCostLog(
                experiment_id=exp_id,
                experiment_variant_id=variant_id,
                cost=cost,
                input_tokens=100,
                output_tokens=50,
                model="m1",
                success=True,
            )
        )
        await session.commit()


async def _add_decisions(sm, exp_id: int, variant_id: int, count: int = 5) -> None:
    async with sm() as session:
        for i in range(count):
            session.add(
                AiDecision(
                    decision_type="proposal",
                    status="applied",
                    experiment_id=exp_id,
                    experiment_variant_id=variant_id,
                    gap_key=f"gk_{variant_id}_{i}",
                )
            )
        await session.commit()


class TestRunExperimentCron:
    async def test_cron_aggregates_before_guardrails_and_pauses_on_relative_cost(
        self, sm, patched_modules, monkeypatch
    ):
        import src.father.selfimprove.experiment_scheduler as sched_mod

        exp_id, control_id, treatment_id = await _create_experiment(
            sm, guardrail_config={"enabled": True}
        )
        await _add_cost_log(sm, exp_id, control_id, 1.0)
        await _add_cost_log(sm, exp_id, treatment_id, 3.0)

        calls: list[str] = []
        real_aggregate = sched_mod.aggregate_results
        real_persist = sched_mod.persist_results
        real_guardrails = sched_mod.check_guardrails
        real_relative = sched_mod._check_control_relative_cost

        async def rec_aggregate(*args, **kwargs):
            calls.append("aggregate")
            return await real_aggregate(*args, **kwargs)

        async def rec_persist(*args, **kwargs):
            calls.append("persist")
            return await real_persist(*args, **kwargs)

        async def rec_guardrails(*args, **kwargs):
            calls.append("check_guardrails")
            return await real_guardrails(*args, **kwargs)

        async def rec_relative(*args, **kwargs):
            calls.append("relative_cost")
            return await real_relative(*args, **kwargs)

        monkeypatch.setattr(sched_mod, "aggregate_results", rec_aggregate)
        monkeypatch.setattr(sched_mod, "persist_results", rec_persist)
        monkeypatch.setattr(sched_mod, "check_guardrails", rec_guardrails)
        monkeypatch.setattr(sched_mod, "_check_control_relative_cost", rec_relative)

        summary = await sched_mod.run_experiment_cron()

        assert isinstance(summary, dict)
        assert summary["experiments_checked"] == 1
        assert calls == ["aggregate", "persist", "check_guardrails", "relative_cost"]
        assert len(summary["paused"]) == 1
        paused = summary["paused"][0]
        assert paused["experiment_id"] == exp_id
        assert paused["variant_id"] == treatment_id
        assert "control" in paused["reason"]
        assert summary["errors"] == []

        async with sm() as session:
            reloaded = await session.get(Experiment, exp_id)
            assert reloaded.status == "paused"

    async def test_cron_pauses_on_outcome_guardrail_with_fresh_persisted_data(
        self, sm, patched_modules, monkeypatch
    ):
        import src.father.selfimprove.analysis as analysis_mod
        import src.father.selfimprove.experiment_scheduler as sched_mod

        exp_id, _, treatment_id = await _create_experiment(sm, guardrail_config={"enabled": True})

        async def injected_aggregate(exp_id, window_days=7, db_cfg=None):
            return analysis_mod.ExperimentResults(
                experiment_id=exp_id,
                window_days=window_days,
                variants=[
                    analysis_mod.VariantMetrics(
                        experiment_id=exp_id,
                        variant_id=treatment_id,
                        variant_name="treatment",
                        is_control=False,
                        window_days=window_days,
                        sample_size=30,
                        question_reduction_rate=-0.25,
                        p_value=0.01,
                        outcome_status="worsened",
                    )
                ],
            )

        monkeypatch.setattr(sched_mod, "aggregate_results", injected_aggregate)

        summary = await sched_mod.run_experiment_cron()

        assert summary["experiments_checked"] == 1
        assert len(summary["paused"]) == 1
        assert summary["paused"][0]["experiment_id"] == exp_id
        assert summary["paused"][0]["variant_id"] == treatment_id
        assert "outcome" in summary["paused"][0]["reason"]

        async with sm() as session:
            reloaded = await session.get(Experiment, exp_id)
            assert reloaded.status == "paused"

    async def test_cron_concludes_on_sequential_early_stop(self, sm, patched_modules, monkeypatch):
        import src.father.selfimprove.analysis as analysis_mod
        import src.father.selfimprove.experiment_scheduler as sched_mod

        exp_id, _, treatment_id = await _create_experiment(sm, guardrail_config={"enabled": True})
        await _add_decisions(sm, exp_id, treatment_id, count=5)

        async def strong_measure(decision_id, window_days, db_cfg=None):
            return SimpleNamespace(metric_value=0.5, p_value=0.001)

        monkeypatch.setattr(analysis_mod, "measure_outcome", strong_measure)

        summary = await sched_mod.run_experiment_cron()

        assert summary["experiments_checked"] == 1
        assert summary["paused"] == []
        assert len(summary["concluded"]) == 1
        assert summary["concluded"][0]["experiment_id"] == exp_id
        assert summary["concluded"][0]["winner_variant_id"] == treatment_id

        async with sm() as session:
            reloaded = await session.get(Experiment, exp_id)
            assert reloaded.status == "concluded"

    async def test_relative_cost_does_not_pause_under_threshold(self, sm, patched_modules):
        from src.father.selfimprove.experiment_scheduler import run_experiment_cron

        exp_id, control_id, treatment_id = await _create_experiment(
            sm, guardrail_config={"enabled": True}
        )
        await _add_cost_log(sm, exp_id, control_id, 4.0)
        await _add_cost_log(sm, exp_id, treatment_id, 3.0)

        summary = await run_experiment_cron()

        assert summary["experiments_checked"] == 1
        assert summary["paused"] == []
        assert summary["errors"] == []

        async with sm() as session:
            reloaded = await session.get(Experiment, exp_id)
            assert reloaded.status == "running"


class TestControlRelativeCost:
    async def test_no_control_variant_skips(self, sm, patched_modules):
        from src.father.selfimprove.experiment_scheduler import _check_control_relative_cost

        exp_id, _, treatment_id = await _create_experiment(sm)
        await _add_cost_log(sm, exp_id, treatment_id, 10.0)

        async with sm() as session:
            variants = (await session.execute(select(ExperimentVariant))).scalars().all()
        # drop the control variant entirely
        variants = [v for v in variants if not v.is_control]

        result = await _check_control_relative_cost(SimpleNamespace(id=exp_id), variants, sm, 2.0)
        assert result is None

    async def test_zero_control_cost_skips(self, sm, patched_modules):
        from src.father.selfimprove.experiment_scheduler import _check_control_relative_cost

        exp_id, _, treatment_id = await _create_experiment(sm)
        await _add_cost_log(sm, exp_id, treatment_id, 5.0)

        async with sm() as session:
            variants = (await session.execute(select(ExperimentVariant))).scalars().all()

        result = await _check_control_relative_cost(SimpleNamespace(id=exp_id), variants, sm, 2.0)
        assert result is None

    async def test_treatment_over_multiplier_returns_pause(self, sm, patched_modules):
        from src.father.selfimprove.experiment_scheduler import _check_control_relative_cost

        exp_id, control_id, treatment_id = await _create_experiment(sm)
        await _add_cost_log(sm, exp_id, control_id, 1.0)
        await _add_cost_log(sm, exp_id, treatment_id, 5.0)

        async with sm() as session:
            variants = (await session.execute(select(ExperimentVariant))).scalars().all()

        result = await _check_control_relative_cost(SimpleNamespace(id=exp_id), variants, sm, 2.0)
        assert result is not None
        assert result.paused is True
        assert result.variant_id == treatment_id


class TestAbtestApi:
    @pytest.fixture
    def abtest_app(self, sm, monkeypatch):
        import src.father.selfimprove.analysis as analysis_mod
        import src.father.selfimprove.experiment as exp_mod

        monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)
        monkeypatch.setattr(analysis_mod, "get_sessionmaker", lambda _: sm)

        from aiohttp import web

        from src.father.routes import abtest_api

        app = web.Application()
        app["db_cfg"] = None
        app.add_routes(abtest_api.routes)
        return app

    async def test_full_crud_lifecycle(self, aiohttp_client, abtest_app, sm):
        client = await aiohttp_client(abtest_app)

        resp = await client.post(
            "/abtest/experiments",
            json={
                "name": "api_exp",
                "description": "api desc",
                "variant_type": "prompt",
                "variants": [
                    {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
                    {"name": "treatment", "config": {}, "weight": 1.0, "is_control": False},
                ],
                "config": {"traffic_allocation": {"control": 0.5, "treatment": 0.5}},
            },
        )
        assert resp.status == 201
        created = await resp.json()
        exp_id = created["id"]
        assert created["status"] == "draft"
        assert created["name"] == "api_exp"

        resp = await client.post(f"/abtest/experiments/{exp_id}/start")
        assert resp.status == 200

        resp = await client.get("/abtest/experiments")
        assert resp.status == 200
        listed = await resp.json()
        match = [e for e in listed["experiments"] if e["id"] == exp_id]
        assert len(match) == 1
        assert match[0]["status"] == "running"

        resp = await client.get(f"/abtest/experiments/{exp_id}/results")
        assert resp.status == 200
        results = await resp.json()
        assert results["experiment_id"] == exp_id
        names = {v["variant_name"] for v in results["variants"]}
        assert names == {"control", "treatment"}

    async def test_results_reports_cost_metrics(self, aiohttp_client, abtest_app, sm):
        exp_id, _, treatment_id = await _create_experiment(sm, name="metrics_exp")
        await _add_cost_log(sm, exp_id, treatment_id, 6.0)

        client = await aiohttp_client(abtest_app)
        resp = await client.get(f"/abtest/experiments/{exp_id}/results")
        assert resp.status == 200
        results = await resp.json()
        treatment = next(v for v in results["variants"] if v["variant_id"] == treatment_id)
        assert treatment["cost_per_interaction"] == 6.0

    async def test_create_invalid_body_returns_400(self, aiohttp_client, abtest_app):
        client = await aiohttp_client(abtest_app)

        resp = await client.post("/abtest/experiments", json={"name": "no_variants"})
        assert resp.status == 400

        resp = await client.post("/abtest/experiments", json={})
        assert resp.status == 400

    async def test_create_missing_control_returns_400(self, aiohttp_client, abtest_app):
        client = await aiohttp_client(abtest_app)
        resp = await client.post(
            "/abtest/experiments",
            json={
                "name": "x",
                "variant_type": "prompt",
                "variants": [{"name": "treatment", "config": {}, "is_control": False}],
            },
        )
        assert resp.status == 400

    async def test_missing_experiment_returns_404(self, aiohttp_client, abtest_app):
        client = await aiohttp_client(abtest_app)

        resp = await client.post("/abtest/experiments/99999/start")
        assert resp.status == 404

        resp = await client.get("/abtest/experiments/99999/results")
        assert resp.status == 404


class TestFullLifecycle:
    """End-to-end: create -> start -> assign -> execute -> measure -> guardrail -> conclude."""

    async def test_full_lifecycle(self, abtest_bean, monkeypatch):
        import src.father.selfimprove.analysis as analysis_mod
        import src.father.selfimprove.variant_executor as ve_mod
        from src.config import DatabaseConfig
        from src.father.selfimprove.analysis import aggregate_results, persist_results
        from src.father.selfimprove.assignment import get_variant_for_request
        from src.father.selfimprove.experiment import (
            conclude_experiment,
            get_experiment,
            start_experiment,
        )
        from src.father.selfimprove.guardrails import check_guardrails
        from src.father.selfimprove.variant_executor import execute_prompt_variant

        async def fake_chat_completion(*args, **kwargs):
            return "mocked llm reply"

        monkeypatch.setattr(ve_mod, "chat_completion", fake_chat_completion)

        async def fake_measure_outcome(decision_id, window_days, db_cfg=None):
            return SimpleNamespace(metric_value=0.2, p_value=0.001)

        monkeypatch.setattr(analysis_mod, "measure_outcome", fake_measure_outcome)

        sm = abtest_bean.sm
        exp_id = abtest_bean.exp_id
        db_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")

        # create -> draft
        exp = await get_experiment(db_cfg, exp_id)
        assert exp is not None
        assert exp.status == "draft"
        assert len(abtest_bean.variants) == 2

        # start -> running
        await start_experiment(db_cfg, exp_id)
        assert (await get_experiment(db_cfg, exp_id)).status == "running"

        # assign -> deterministic control/treatment variant
        assign_kwargs = dict(
            bot_id=abtest_bean.bots[0],
            user_id="u_lifecycle",
            session_id="s_lifecycle",
            template="ab_lifecycle",
            intent="booking",
        )
        variant = await get_variant_for_request(**assign_kwargs)
        assert variant is not None
        assert variant.name in {"control", "treatment"}
        again = await get_variant_for_request(**assign_kwargs)
        assert again.id == variant.id

        # execute -> real executor over mocked chat_completion
        output = await execute_prompt_variant(variant.config, context="please help")
        assert output == "mocked llm reply"

        # measure -> real aggregation/persistence over mocked measure_outcome
        for v in abtest_bean.variants:
            await _add_decisions(sm, exp_id, v.id, count=6)
            await _add_cost_log(sm, exp_id, v.id, cost=2.0)
        results = await aggregate_results(exp_id)
        assert len(results.variants) == 2
        for vm in results.variants:
            assert vm.sample_size == 6
            assert vm.outcome_status == "improved"
        await persist_results(exp_id, results)

        async with sm() as session:
            persisted = (await session.execute(select(ExperimentResult))).scalars().all()
        assert len(persisted) == 2
        assert all(r.sample_size == 6 for r in persisted)

        # guardrail -> evaluates clean, no pause
        guardrail = await check_guardrails(exp_id)
        assert guardrail.paused is False

        # conclude -> winner recorded, status concluded
        winner = abtest_bean.control.id
        await conclude_experiment(db_cfg, exp_id, winner)
        concluded = await get_experiment(db_cfg, exp_id)
        assert concluded.status == "concluded"
        assert concluded.winner_variant_id == winner
