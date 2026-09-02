import pytest
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_reward import compute_reward
from src.models.father import FATHER_SCHEMA, OutcomeMeasurement, ExperimentVariant


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture
def variant_binary():
    from src.models.father import ExperimentVariant
    return ExperimentVariant(
        id=1, experiment_id=1, name="control", config={}, weight=1.0,
        is_control=True, bandit_reward_type="binary"
    )


async def test_compute_reward_binary():
    from src.models.father import OutcomeMeasurement
    from datetime import datetime, timezone
    
    outcome = OutcomeMeasurement(
        experiment_id=1, variant_id=1, window_days=7,
        question_reduction_rate=0.8,  # improved
        p_value=0.01, outcome_status="improved",
        cost_per_interaction=0.05, tokens_per_interaction=100,
        sample_size=1000, measured_at=datetime.now(timezone.utc)
    )
    
    from src.models.father import ExperimentVariant
    variant = ExperimentVariant(
        id=1, experiment_id=1, name="control", config={}, weight=1.0,
        is_control=True, bandit_reward_type="binary"
    )
    
    cost = 0.0  # Not used for binary
    
    reward = await compute_reward(outcome, cost, variant)
    # Binary: improved=1.0, no_change=0.5, worsened=0.0
    # BINARY_WEIGHT=0.5, so 1.0 * 0.5 = 0.5
    assert abs(reward - 0.5) < 0.01


async def test_compute_reward_cost():
    from src.models.father import OutcomeMeasurement
    from datetime import datetime, timezone
    
    outcome = OutcomeMeasurement(
        experiment_id=1, variant_id=1, window_days=7,
        question_reduction_rate=0.5,  # no_change
        p_value=0.5, outcome_status="no_change",
        cost_per_interaction=0.10, tokens_per_interaction=200,
        sample_size=500, measured_at=datetime.now(timezone.utc)
    )
    
    from src.models.father import ExperimentVariant
    variant = ExperimentVariant(
        id=1, experiment_id=1, name="variant_a", config={}, weight=1.0,
        is_control=False, bandit_reward_type="cost"
    )
    
    cost = 0.50  # cost per interaction
    
    reward = await compute_reward(outcome, cost, variant)
    # Cost: -cost_usd * COST_WEIGHT = -0.50 * 10.0 = -5.0
    assert abs(reward - (-5.0)) < 0.01


async def test_compute_reward_continuous():
    from src.models.father import OutcomeMeasurement
    from datetime import datetime, timezone
    
    outcome = OutcomeMeasurement(
        experiment_id=1, variant_id=1, window_days=7,
        question_reduction_rate=0.8,  # improved
        p_value=0.001, outcome_status="improved",
        cost_per_interaction=0.05, tokens_per_interaction=150,
        sample_size=1000, measured_at=datetime.now(timezone.utc)
    )
    
    from src.models.father import ExperimentVariant
    variant = ExperimentVariant(
        id=1, experiment_id=1, name="variant_b", config={}, weight=1.0,
        is_control=False, bandit_reward_type="continuous"
    )
    
    cost = 0.0  # Not used for continuous
    
    reward = await compute_reward(outcome, cost, variant)
    # Continuous: uses question_reduction_rate as continuous signal
    # Reward = question_reduction_rate * BINARY_WEIGHT + ...
    assert reward > 0  # Should be positive for improvement
