import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.bandit_assignment import get_variant_for_request
from src.father.selfimprove.bandit_reward import compute_reward
from src.father.selfimprove.bandit_state import upsert_bandit_state
from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    start_experiment,
)


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    import os
    os.environ["ABTEST_BANDIT_ENABLED"] = "true"
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.experiment.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_assignment.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_reward.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_state.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.experiment.get_sessionmaker", lambda _cfg: sm)

async def test_full_bandit_experiment_lifecycle(sm, db_cfg):
    """Test complete bandit experiment lifecycle: create -> start -> assign -> reward -> conclude."""

    # 1. Create experiment with bandit config
    exp = await create_experiment(db_cfg, {
        "name": "bandit-exp",
        "template": "frizer",
        "variant_type": "bandit",
        "bandit_enabled": True,
        "bandit_type": "thompson",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "traffic_allocation": {"control": "A", "variants": ["B"], "canary": 0.1},
        "bandit_reward_type": "binary",
    })
    assert exp is not None
    assert exp.bandit_enabled is True

    # 2. Start experiment
    await start_experiment(db_cfg, exp.id)
    exp = await get_experiment(db_cfg, exp.id)
    assert exp.status == "running"

    # 3. Assign variants
    for i in range(10):
        variant = await get_variant_for_request(
            bot_id="test-bot",
            user_id=f"user_{i}",
            session_id=f"sess_{i}",
            template="frizer",
            intent="booking",
            db_cfg=db_cfg,
        )
        assert variant in ("A", "B")

    # 4. Record rewards
    for i in range(5):
        await upsert_bandit_state(db_cfg, exp.id, "A", 1, 0)  # A wins 5
    for i in range(3):
        await upsert_bandit_state(db_cfg, exp.id, "B", 1, 0)  # B wins 3

    # 5. Compute reward
    reward_a = await compute_reward(db_cfg, exp.id, "A")
    reward_b = await compute_reward(db_cfg, exp.id, "B")
    assert reward_a == 1.0
    assert reward_b == 1.0

    # 6. Conclude experiment
    await conclude_experiment(db_cfg, exp.id, winner_variant_id=exp.variants[0].id)
    exp = await get_experiment(db_cfg, exp.id)
    assert exp.status == "concluded"
    assert exp.winner_variant_id is not None

async def test_bandit_arms_selection(sm, db_cfg):
    """Test that bandit selects arms according to Thompson sampling."""
    exp = await create_experiment(db_cfg, {
        "name": "bandit-test",
        "template": "frizer",
        "variant_type": "bandit",
        "bandit_enabled": True,
        "bandit_type": "thompson",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
    })
    await start_experiment(db_cfg, exp.id)

    # Assign many requests and check distribution
    counts = {"A": 0, "B": 0}
    for _ in range(100):
        variant = await get_variant_for_request(
            bot_id="test-bot",
            user_id="user",
            session_id="sess",
            template="frizer",
            intent="booking",
            db_cfg=db_cfg,
        )
        counts[variant] = counts.get(variant, 0) + 1

    # Both arms should be selected (not exactly 50/50 due to randomness)
    assert counts["A"] > 0
    assert counts["B"] > 0
