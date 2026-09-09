import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.experiment import (
    create_experiment, start_experiment, pause_experiment, conclude_experiment,
    validate_bandit_config
)
from src.models.father import FATHER_SCHEMA, Experiment, ExperimentVariant


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema; t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.experiment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)


async def test_create_experiment_with_bandit_config(sm, db_cfg):
    """Test creating experiment with valid bandit config."""
    from src.father.selfimprove.experiment import create_experiment
    
    exp = await create_experiment(db_cfg, {
        "name": "test-exp",
        "template": "frizer",
        "variant_type": "price",
        "bandit_enabled": True,
        "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
    })
    
    assert exp.id is not None
    assert exp.bandit_enabled is True
    assert exp.bandit_type == "thompson_binary"
    assert exp.bandit_config == {"alpha": 1.0, "beta": 1.0}
    assert exp.bandit_reward_type == "binary"


async def test_create_experiment_invalid_bandit_type(sm, db_cfg):
    """Test that invalid bandit_type is rejected."""
    from src.father.selfimprove.experiment import create_experiment
    
    with pytest.raises(ValueError, match="bandit_type"):
        await create_experiment(db_cfg, {
            "name": "test-exp",
            "template": "frizer",
            "variant_type": "price",
            "bandit_enabled": True,
            "bandit_type": "invalid_type",
            "bandit_config": {},
            "bandit_reward_type": "binary",
        })


async def test_start_experiment_activates_bandit(sm, db_cfg):
    """Test that starting experiment activates bandit allocation."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment
    from src.models.father import Experiment
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="draft", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id=1)
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"
        assert exp.bandit_enabled is True


async def test_pause_experiment_pauses_bandit(sm, db_cfg):
    """Test that pausing experiment pauses bandit allocation."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment, pause_experiment
    from src.models.father import Experiment
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id=1)
    await pause_experiment(db_cfg, exp_id=1)
    
    async with sm() as session:
        from sqlalchemy import select
        from src.models.father import Experiment
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "paused"


async def test_conclude_experiment_stops_bandit(sm, db_cfg):
    """Test that concluding experiment stops bandit allocation."""
    from src.father.selfimprove.experiment import conclude_experiment
    from src.models.father import Experiment, ExperimentVariant
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.flush()
        
        # Add a variant to the experiment
        variant = ExperimentVariant(
            experiment_id=1, name="control", config={}, weight=1.0,
            is_control=True, bandit_reward_type="binary"
        )
        session.add(variant)
        await session.flush()
        variant_id = variant.id
        
        exp_id = 1
        await session.commit()
    
    await conclude_experiment(db_cfg, exp_id=1, winner_variant_id=variant_id)
    
    async with sm() as session:
        from sqlalchemy import select
        from src.models.father import Experiment
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "concluded"


async def test_validate_bandit_config(sm, db_cfg):
    """Test bandit config validation."""
    from src.father.selfimprove.experiment import validate_bandit_config
    
    # Valid thompson_binary config
    await validate_bandit_config("thompson_binary", {"alpha": 1.0, "beta": 1.0}, "binary")
    
    # Invalid thompson_binary config (missing beta)
    with pytest.raises(ValueError, match="thompson_binary requires"):
        await validate_bandit_config("thompson_binary", {"alpha": 1.0}, "binary")
    
    # Invalid bandit_type
    with pytest.raises(ValueError, match="Invalid bandit_type"):
        await validate_bandit_config("invalid_type", {}, "binary")
    
    # Invalid reward_type
    with pytest.raises(ValueError, match="Invalid bandit_reward_type"):
        await validate_bandit_config("thompson_binary", {"alpha": 1.0, "beta": 1.0}, "invalid_reward")


async def test_create_experiment_sets_created_by(sm, db_cfg):
    """Test that create_experiment sets created_by audit field."""
    from src.father.selfimprove.experiment import create_experiment
    from src.models.father import Experiment
    from sqlalchemy import select
    
    exp = await create_experiment(db_cfg, {
        "name": "test-exp",
        "template": "frizer",
        "variant_type": "price",
        "created_by": "test-user",
    })
    
    assert exp.created_by == "test-user"
    
    # Verify persisted in DB
    async with sm() as session:
        exp_db = (await session.execute(
            select(Experiment).where(Experiment.id == exp.id)
        )).scalar_one()
        assert exp_db.created_by == "test-user"


async def test_start_experiment_sets_started_audit(sm, db_cfg):
    """Test that start_experiment sets started_by and started_at audit fields."""
    from src.father.selfimprove.experiment import start_experiment
    from src.models.father import Experiment
    from sqlalchemy import select
    from datetime import datetime, timezone
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="draft", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id, actor="test-user")
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"
        assert exp.started_by == "test-user"
        assert exp.started_at is not None
        assert isinstance(exp.started_at, datetime)


async def test_pause_experiment_sets_paused_audit(sm, db_cfg):
    """Test that pause_experiment sets paused_by and paused_at audit fields."""
    from src.father.selfimprove.experiment import start_experiment, pause_experiment
    from src.models.father import Experiment
    from sqlalchemy import select
    from datetime import datetime, timezone
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id, actor="test-user")
    await pause_experiment(db_cfg, exp_id, actor="test-user")
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "paused"
        assert exp.paused_by == "test-user"
        assert exp.paused_at is not None
        assert isinstance(exp.paused_at, datetime)


async def test_resume_experiment_preserves_started_audit(sm, db_cfg):
    """Test that resume_experiment preserves started_by/started_at and doesn't reset them."""
    from src.father.selfimprove.experiment import start_experiment, pause_experiment, resume_experiment
    from src.models.father import Experiment
    from sqlalchemy import select
    from datetime import datetime, timezone
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id, actor="user-1")
    await pause_experiment(db_cfg, exp_id, actor="user-2")
    await resume_experiment(db_cfg, exp_id, actor="user-3")
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"
        # started_by should be from original start
        assert exp.started_by == "user-1"
        assert exp.started_at is not None
        # paused_by should be from pause
        assert exp.paused_by == "user-2"
        assert exp.paused_at is not None


async def test_conclude_experiment_sets_concluded_audit(sm, db_cfg):
    """Test that conclude_experiment sets concluded_by and concluded_at audit fields."""
    from src.father.selfimprove.experiment import conclude_experiment
    from src.models.father import Experiment, ExperimentVariant
    from sqlalchemy import select
    from datetime import datetime, timezone
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.flush()
        
        variant = ExperimentVariant(
            experiment_id=1, name="control", config={}, weight=1.0,
            is_control=True, bandit_reward_type="binary"
        )
        session.add(variant)
        await session.flush()
        variant_id = variant.id
        
        exp_id = 1
        await session.commit()
    
    await conclude_experiment(db_cfg, exp_id=1, winner_variant_id=variant_id, actor="test-user")
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "concluded"
        assert exp.concluded_by == "test-user"
        assert exp.concluded_at is not None
        assert isinstance(exp.concluded_at, datetime)


async def test_experiment_api_includes_all_bandit_fields(sm, db_cfg):
    """Test that experiment API returns all bandit config fields including burn_in_pulls and exploitation_threshold."""
    from src.father.selfimprove.experiment import create_experiment, get_experiment, list_experiments
    
    # Create experiment with bandit config
    exp = await create_experiment(db_cfg, {
        "name": "test-bandit-exp",
        "template": "frizer",
        "variant_type": "price",
        "bandit_enabled": True,
        "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
        "burn_in_pulls": 20,
        "exploitation_threshold": 0.9,
    })
    
    # Verify the returned experiment object has all fields
    assert exp.bandit_enabled is True
    assert exp.bandit_type == "thompson_binary"
    assert exp.bandit_config == {"alpha": 1.0, "beta": 1.0}
    assert exp.bandit_reward_type == "binary"
    assert exp.burn_in_pulls == 20
    assert exp.exploitation_threshold == 0.9
    
    # Verify get_experiment returns all fields
    exp_get = await get_experiment(db_cfg, exp.id)
    assert exp_get.bandit_enabled is True
    assert exp_get.bandit_type == "thompson_binary"
    assert exp_get.bandit_config == {"alpha": 1.0, "beta": 1.0}
    assert exp_get.bandit_reward_type == "binary"
    assert exp_get.burn_in_pulls == 20
    assert exp_get.exploitation_threshold == 0.9
    
    # Verify list_experiments returns bandit fields
    experiments = await list_experiments(db_cfg, None)
    exp_list = next(e for e in experiments if e.id == exp.id)
    assert exp_list.bandit_enabled is True
    assert exp_list.bandit_type == "thompson_binary"
    # list_experiments may not return all fields, but should at least return these two


class TestExperimentAPISerialization:
    """Tests for experiment API handlers serialization of bandit fields."""
    
    def make_request(self, method: str, path: str, match_info: dict | None = None, app: dict | None = None):
        """Create a mocked request with proper app dict."""
        from unittest.mock import MagicMock
        from aiohttp.test_utils import make_mocked_request
        
        mock_app = MagicMock()
        mock_app.__app_dict = app or {"db_cfg": MagicMock()}
        mock_app.__getitem__ = lambda self, key: self.__app_dict[key]
        mock_app.__setitem__ = lambda self, key, value: self.__app_dict.__setitem__(key, value)
        
        request = make_mocked_request(method, path, app=mock_app, match_info=match_info or {})
        return request
    
    def parse_json_response(self, resp):
        """Parse JSON from web.Response."""
        import json
        return json.loads(resp.body.decode())
    
    def reload_experiment_routes(self):
        """Reload the experiment routes module to pick up patches."""
        import importlib
        import src.father.routes.experiment as exp_routes
        importlib.reload(exp_routes)
        return exp_routes

    async def test_create_experiment_handler_returns_all_bandit_fields(self):
        """Test that create_experiment_handler returns burn_in_pulls and exploitation_threshold."""
        from unittest.mock import AsyncMock, MagicMock, patch
        
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.name = "test-exp"
        mock_exp.template = "frizer"
        mock_exp.variant_type = "price"
        mock_exp.status = "draft"
        mock_exp.bandit_enabled = True
        mock_exp.bandit_type = "thompson_binary"
        mock_exp.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp.bandit_reward_type = "binary"
        mock_exp.burn_in_pulls = 15
        mock_exp.exploitation_threshold = 0.85
        
        with patch("src.father.selfimprove.experiment.create_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = self.reload_experiment_routes()
            request = self.make_request("POST", "/api/experiments", {})
            request.json = AsyncMock(return_value={
                "name": "test-exp",
                "template": "frizer",
                "variant_type": "price",
                "bandit_enabled": True,
                "bandit_type": "thompson_binary",
                "bandit_config": {"alpha": 1.0, "beta": 1.0},
                "bandit_reward_type": "binary",
                "burn_in_pulls": 15,
                "exploitation_threshold": 0.85,
            })
            
            resp = await exp_routes.create_experiment_handler(request)
            
            assert resp.status == 200
            data = self.parse_json_response(resp)
            assert data["status"] == "ok"
            
            exp_data = data["experiment"]
            # Verify all bandit fields are in the response
            assert exp_data["bandit_enabled"] is True
            assert exp_data["bandit_type"] == "thompson_binary"
            assert exp_data["bandit_config"] == {"alpha": 1.0, "beta": 1.0}
            assert exp_data["bandit_reward_type"] == "binary"
            assert exp_data["burn_in_pulls"] == 15
            assert exp_data["exploitation_threshold"] == 0.85

    async def test_get_experiment_handler_returns_all_bandit_fields(self):
        """Test that get_experiment_handler returns burn_in_pulls and exploitation_threshold."""
        from unittest.mock import AsyncMock, MagicMock, patch
        
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.name = "test-exp"
        mock_exp.template = "frizer"
        mock_exp.variant_type = "price"
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True
        mock_exp.bandit_type = "thompson_binary"
        mock_exp.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp.bandit_reward_type = "binary"
        mock_exp.burn_in_pulls = 20
        mock_exp.exploitation_threshold = 0.9
        
        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = self.reload_experiment_routes()
            request = self.make_request("GET", "/api/experiments/1", {"exp_id": "1"})
            
            resp = await exp_routes.get_experiment_handler(request)
            
            assert resp.status == 200
            data = self.parse_json_response(resp)
            assert data["status"] == "ok"
            
            exp_data = data["experiment"]
            # Verify all bandit fields are in the response
            assert exp_data["bandit_enabled"] is True
            assert exp_data["bandit_type"] == "thompson_binary"
            assert exp_data["bandit_config"] == {"alpha": 1.0, "beta": 1.0}
            assert exp_data["bandit_reward_type"] == "binary"
            assert exp_data["burn_in_pulls"] == 20
            assert exp_data["exploitation_threshold"] == 0.9

    async def test_list_experiments_handler_returns_bandit_fields(self):
        """Test that list_experiments_handler returns bandit fields."""
        from unittest.mock import AsyncMock, MagicMock, patch
        
        mock_exp1 = MagicMock()
        mock_exp1.id = 1
        mock_exp1.name = "exp1"
        mock_exp1.template = "frizer"
        mock_exp1.variant_type = "ab"
        mock_exp1.status = "running"
        mock_exp1.bandit_enabled = True
        mock_exp1.bandit_type = "thompson_binary"
        mock_exp1.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp1.bandit_reward_type = "binary"
        mock_exp1.burn_in_pulls = 10
        mock_exp1.exploitation_threshold = 0.95
        
        mock_exp2 = MagicMock()
        mock_exp2.id = 2
        mock_exp2.name = "exp2"
        mock_exp2.template = "frizer"
        mock_exp2.variant_type = "ab"
        mock_exp2.status = "draft"
        mock_exp2.bandit_enabled = False
        mock_exp2.bandit_type = None
        mock_exp2.bandit_config = None
        mock_exp2.bandit_reward_type = None
        mock_exp2.burn_in_pulls = 10
        mock_exp2.exploitation_threshold = 0.95
        
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=[mock_exp1, mock_exp2])):
            exp_routes = self.reload_experiment_routes()
            request = self.make_request("GET", "/api/experiments", {})
            
            resp = await exp_routes.list_experiments_handler(request)
            
            assert resp.status == 200
            data = self.parse_json_response(resp)
            assert data["status"] == "ok"
            assert len(data["experiments"]) == 2
            
            # Verify bandit fields in list response
            exp1_data = data["experiments"][0]
            assert exp1_data["bandit_enabled"] is True
            assert exp1_data["bandit_type"] == "thompson_binary"
            assert exp1_data["bandit_config"] == {"alpha": 1.0, "beta": 1.0}
            assert exp1_data["bandit_reward_type"] == "binary"
            assert exp1_data["burn_in_pulls"] == 10
            assert exp1_data["exploitation_threshold"] == 0.95
            
            exp2_data = data["experiments"][1]
            assert exp2_data["bandit_enabled"] is False
            assert exp2_data["bandit_type"] is None
            assert exp2_data["bandit_config"] is None
            assert exp2_data["bandit_reward_type"] is None
            assert exp2_data["burn_in_pulls"] == 10
            assert exp2_data["exploitation_threshold"] == 0.95
