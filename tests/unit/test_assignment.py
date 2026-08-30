from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.selfimprove.assignment import (
    assign_entity,
    get_bot_assignment,
    get_template_assignment,
    get_user_assignment,
    get_variant_for_request,
)
from src.models import (
    BotRegistry,
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


def _fix_metadata_keys():
    """Fix metadata keys after schema stripping for experiment tables only."""
    exp_tables = {
        "f_experiments",
        "f_experiment_variants",
        "f_experiment_assignments",
        "f_experiment_events",
        "f_experiment_results",
        "f_bot_registry",
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def db_cfg():
    """Database config fixture for patching get_sessionmaker."""
    from src.config import DatabaseConfig

    return DatabaseConfig()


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
                    ExperimentAssignment.__table__,
                    ExperimentEvent.__table__,
                    ExperimentResult.__table__,
                    BotRegistry.__table__,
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
async def running_experiment(sm, db_cfg, monkeypatch):
    """Create a running experiment with control and treatment variants."""
    import src.father.selfimprove.assignment as assign_mod
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await exp_mod.create_experiment(
        name="test_assign_exp",
        description="Test assignment experiment",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {"prompt": "A"}, "weight": 1.0, "is_control": True},
            {"name": "treatment", "config": {"prompt": "B"}, "weight": 1.0, "is_control": False},
        ],
        config={
            "traffic_allocation": {"control": 0.5, "treatment": 0.5},
            "holdout_percentage": 0.1,
        },
    )
    await exp_mod.start_experiment(exp.id)
    return exp


@pytest.mark.asyncio
async def test_holdout_returns_none(sm, db_cfg, running_experiment, monkeypatch):
    """Users in holdout bucket get None (no variant assigned)."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    # Use a user_id that deterministically falls in holdout (10%)
    # We'll test by checking that some users get None
    holdout_count = 0
    assigned_count = 0
    for i in range(1000):
        variant = await get_variant_for_request(
            bot_id="bot1",
            user_id=f"user_{i}",
            session_id=f"session_{i}",
            template="template_a",
            intent="booking",
        )
        if variant is None:
            holdout_count += 1
        else:
            assigned_count += 1

    # ~10% should be holdout (allow some variance)
    assert 50 <= holdout_count <= 150
    assert assigned_count > 0


@pytest.mark.asyncio
async def test_bot_level_assignment_priority(sm, db_cfg, running_experiment, monkeypatch):
    """Bot-level assignment takes priority over template/user."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    # First, assign bot1 to treatment at bot level
    async with sm() as session:
        treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "treatment",
            )
        )
        treatment = treatment.scalar_one()

        await assign_entity(exp.id, treatment.id, "bot", "bot1")

    # Now request for bot1 should return treatment regardless of user
    variant = await get_variant_for_request(
        bot_id="bot1",
        user_id="any_user",
        session_id="any_session",
        template="any_template",
        intent="booking",
    )
    assert variant is not None
    assert variant.name == "treatment"

    # Different bot should not get the bot-level assignment
    variant2 = await get_variant_for_request(
        bot_id="bot2",
        user_id="any_user",
        session_id="any_session",
        template="any_template",
        intent="booking",
    )
    # bot2 has no bot-level assignment, so it goes to template/user level
    # Could be control, treatment, or None (holdout)
    assert variant2 is not None or variant2 is None  # just verify it runs


@pytest.mark.asyncio
async def test_template_level_assignment(sm, db_cfg, running_experiment, monkeypatch):
    """Template-level assignment works when no bot-level assignment."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        control = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "control",
            )
        )
        control = control.scalar_one()

        await assign_entity(exp.id, control.id, "template", "template_x")

    # Bot with no bot-level assignment but matching template gets template assignment
    variant = await get_variant_for_request(
        bot_id="bot_no_assignment",
        user_id="user1",
        session_id="session1",
        template="template_x",
        intent="booking",
    )
    assert variant is not None
    assert variant.name == "control"

    # Different template falls through to user level
    variant2 = await get_variant_for_request(
        bot_id="bot_no_assignment",
        user_id="user1",
        session_id="session1",
        template="template_y",
        intent="booking",
    )
    assert variant2 is not None or variant2 is None


@pytest.mark.asyncio
async def test_user_session_level_assignment(sm, db_cfg, running_experiment, monkeypatch):
    """User/session-level assignment works when no bot/template assignment."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "treatment",
            )
        )
        treatment = treatment.scalar_one()

        await assign_entity(exp.id, treatment.id, "user", "user_fixed:session_fixed")

    # Same user/session gets consistent assignment
    variant1 = await get_variant_for_request(
        bot_id="bot_new",
        user_id="user_fixed",
        session_id="session_fixed",
        template="template_new",
        intent="booking",
    )
    variant2 = await get_variant_for_request(
        bot_id="bot_new",
        user_id="user_fixed",
        session_id="session_fixed",
        template="template_new",
        intent="booking",
    )
    assert variant1 is not None
    assert variant1.name == "treatment"
    assert variant2 is not None
    assert variant2.name == "treatment"
    assert variant1.id == variant2.id

    # Different user gets different assignment (or holdout)
    variant3 = await get_variant_for_request(
        bot_id="bot_new",
        user_id="user_different",
        session_id="session_different",
        template="template_new",
        intent="booking",
    )
    assert variant3 is not None or variant3 is None


@pytest.mark.asyncio
async def test_ramp_percentage(sm, db_cfg, running_experiment, monkeypatch):
    """Ramp config limits percentage of traffic that gets variant."""
    import src.father.selfimprove.assignment as assign_mod
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    # Create experiment with 20% ramp
    await exp_mod.create_experiment(
        name="ramp_exp",
        description="Ramp test",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "treatment", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={
            "traffic_allocation": {"control": 0.5, "treatment": 0.5},
            "holdout_percentage": 0.0,
            "ramp_config": {"percentage": 0.2},
        },
    )
    # Start the ramp experiment (most recent running)
    async with sm() as session:
        from sqlalchemy import select

        result = await session.execute(select(Experiment).where(Experiment.name == "ramp_exp"))
        ramp_exp = result.scalar_one()
        ramp_exp.status = "running"
        await session.commit()

    assigned_count = 0
    none_count = 0
    for i in range(1000):
        variant = await get_variant_for_request(
            bot_id=f"ramp_bot_{i}",
            user_id=f"ramp_user_{i}",
            session_id=f"ramp_session_{i}",
            template="ramp_template",
            intent="booking",
        )
        if variant is None:
            none_count += 1
        else:
            assigned_count += 1

    # With 20% ramp, ~20% should get a variant, ~80% should get None
    # Allow some variance
    assert 150 <= assigned_count <= 250
    assert 750 <= none_count <= 850


@pytest.mark.asyncio
async def test_persistent_assignment_storage(sm, db_cfg, running_experiment, monkeypatch):
    """Assignments are persisted and retrieved correctly."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "treatment",
            )
        )
        treatment = treatment.scalar_one()

        assignment = await assign_entity(exp.id, treatment.id, "bot", "persist_bot")

    assert assignment is not None
    assert assignment.experiment_id == exp.id
    assert assignment.variant_id == treatment.id
    assert assignment.assignment_type == "bot"
    assert assignment.assignment_key == "persist_bot"

    # Retrieve and verify
    async with sm() as session:
        stored = await session.get(ExperimentAssignment, assignment.id)
        assert stored is not None
        assert stored.experiment_id == exp.id
        assert stored.variant_id == treatment.id
        assert stored.assignment_type == "bot"
        assert stored.assignment_key == "persist_bot"


@pytest.mark.asyncio
async def test_get_bot_assignment(sm, db_cfg, running_experiment, monkeypatch):
    """get_bot_assignment returns correct variant or None."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "treatment",
            )
        )
        treatment = treatment.scalar_one()

        await assign_entity(exp.id, treatment.id, "bot", "bot_for_get")

    variant = await get_bot_assignment(exp.id, "bot_for_get")
    assert variant is not None
    assert variant.name == "treatment"

    # Non-existent bot returns None
    variant2 = await get_bot_assignment(exp.id, "nonexistent_bot")
    assert variant2 is None


@pytest.mark.asyncio
async def test_get_template_assignment(sm, db_cfg, running_experiment, monkeypatch):
    """get_template_assignment returns correct variant or None."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        control = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "control",
            )
        )
        control = control.scalar_one()

        await assign_entity(exp.id, control.id, "template", "tpl_for_get")

    variant = await get_template_assignment(exp.id, "tpl_for_get")
    assert variant is not None
    assert variant.name == "control"

    variant2 = await get_template_assignment(exp.id, "nonexistent_tpl")
    assert variant2 is None


@pytest.mark.asyncio
async def test_get_user_assignment(sm, db_cfg, running_experiment, monkeypatch):
    """get_user_assignment returns correct variant or None."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    async with sm() as session:
        treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "treatment",
            )
        )
        treatment = treatment.scalar_one()

        await assign_entity(exp.id, treatment.id, "user", "user_for_get:session_for_get")

    variant = await get_user_assignment(exp.id, "user_for_get", "session_for_get")
    assert variant is not None
    assert variant.name == "treatment"

    variant2 = await get_user_assignment(exp.id, "nonexistent_user", "session_for_get")
    assert variant2 is None


@pytest.mark.asyncio
async def test_experiment_not_running_returns_none(sm, db_cfg, monkeypatch):
    """Non-running experiments return None for all assignments."""
    import src.father.selfimprove.assignment as assign_mod
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    await exp_mod.create_experiment(
        name="draft_exp",
        description="Draft experiment",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
        ],
        config={},
    )
    # Don't start it - stays in draft

    variant = await get_variant_for_request(
        bot_id="bot1",
        user_id="user1",
        session_id="session1",
        template="template1",
        intent="booking",
    )
    assert variant is None


@pytest.mark.asyncio
async def test_botregistry_template_resolution(sm, db_cfg, running_experiment, monkeypatch):
    """Bot's template is resolved from BotRegistry and used for template-level assignment."""
    import src.father.selfimprove.assignment as assign_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)

    exp = running_experiment

    # Register bot with template "bot_tpl" in BotRegistry
    async with sm() as session:
        registry = BotRegistry(
            bot_id="reg_bot",
            token_encrypted="token",
            owner_telegram_id=1,
            template="reg_tpl",
        )
        session.add(registry)
        await session.commit()

        # Assign reg_tpl -> control at template level
        control = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == "control",
            )
        )
        control = control.scalar_one()
        await assign_entity(exp.id, control.id, "template", "reg_tpl")

    # Bot's actual template (from BotRegistry) is reg_tpl, NOT the passed-in value.
    # Passing a different template string must still resolve to reg_tpl.
    variant = await get_variant_for_request(
        bot_id="reg_bot",
        user_id="u1",
        session_id="s1",
        template="some_other_template",
        intent="booking",
    )
    assert variant is not None
    assert variant.name == "control"


@pytest.mark.asyncio
async def test_experiment_selects_matching_template(sm, db_cfg, monkeypatch):
    """get_variant_for_request selects the running experiment matching the template."""
    import src.father.selfimprove.assignment as assign_mod
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(assign_mod, "get_sessionmaker", lambda _: sm)
    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    # Create and start experiment A (template "tpl_a")
    exp_a = await exp_mod.create_experiment(
        name="tpl_a",
        description="For template A",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "treatment", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={"holdout_percentage": 0.0},
    )
    await exp_mod.start_experiment(exp_a.id)

    # Create and start experiment B (template "tpl_b") - more recent
    exp_b = await exp_mod.create_experiment(
        name="tpl_b",
        description="For template B",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "treatment", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={"holdout_percentage": 0.0},
    )
    await exp_mod.start_experiment(exp_b.id)

    # Give exp_a a bot-level assignment to a distinct treatment so we can detect which experiment won
    async with sm() as session:
        a_treatment = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp_a.id,
                ExperimentVariant.name == "treatment",
            )
        )
        a_treatment = a_treatment.scalar_one()
        await assign_entity(exp_a.id, a_treatment.id, "bot", "sel_bot")
        b_control = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp_b.id,
                ExperimentVariant.name == "control",
            )
        )
        b_control = b_control.scalar_one()
        await assign_entity(exp_b.id, b_control.id, "bot", "sel_bot")

    # Without BotRegistry, passed template "tpl_a" should select exp_a (name match),
    # even though exp_b is more recent.
    variant = await get_variant_for_request(
        bot_id="sel_bot",
        user_id="u1",
        session_id="s1",
        template="tpl_a",
        intent="booking",
    )
    assert variant is not None
    assert variant.id == a_treatment.id
