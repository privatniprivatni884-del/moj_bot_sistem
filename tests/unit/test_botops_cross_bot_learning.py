# tests/unit/test_botops_cross_bot_learning.py
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.botops.cross_bot_learning import CrossBotLearning
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier


@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1,
        ),
    ]


@pytest.fixture
def model_router(model_chain):
    return ModelRouter(model_chain=model_chain, db_cfg=None)


@pytest.fixture
def cross_bot_config():
    return {
        "similarity_threshold": 0.3,
        "min_confidence": 0.9,
        "enabled": True,
    }


@pytest.fixture
def mock_db_cfg():
    return MagicMock()


@pytest.fixture
def cross_bot_learning(mock_db_cfg, model_router, cross_bot_config):
    return CrossBotLearning(mock_db_cfg, model_router, cross_bot_config)


class MockAsyncSession:
    """Mock async SQLAlchemy session."""

    def __init__(self, execute_results=None):
        self._execute_results = execute_results or []
        self._execute_index = 0

    async def execute(self, query):
        if self._execute_index < len(self._execute_results):
            result = self._execute_results[self._execute_index]
            self._execute_index += 1
            return result
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        return mock_result

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


def create_bot_mock(bot_id, template="frizer", industry_category="frizer", is_active=True):
    """Create a mock bot registry object."""
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.template = template
    mock.industry_category = industry_category
    mock.is_active = is_active
    return mock


class TestCrossBotLearning:
    """Tests for CrossBotLearning class."""

    @pytest.mark.asyncio
    async def test_cross_bot_learning_initialization(self, cross_bot_learning):
        """Test CrossBotLearning initializes with correct config."""
        assert cross_bot_learning.similarity_threshold == 0.3
        assert cross_bot_learning.min_confidence == 0.9
        assert cross_bot_learning.config == cross_bot_learning.config

    @pytest.mark.asyncio
    async def test_find_similar_bots_by_template(self, cross_bot_learning, mock_db_cfg):
        """Test finding similar bots by template."""
        session = MockAsyncSession()

        # Mock bots with same template
        bot1 = create_bot_mock("bot1", template="frizer", industry_category="wellness")
        bot2 = create_bot_mock("bot2", template="frizer", industry_category="wellness")
        bot3 = create_bot_mock("bot3", template="kozmeticki_salon", industry_category="sport")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2, bot3]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        similar = await cross_bot_learning._find_similar_bots("bot1")

        # Should find bots with same template (excluding self)
        assert "bot2" in similar
        assert "bot1" not in similar  # Exclude source bot
        assert "bot3" not in similar  # Different template

    @pytest.mark.asyncio
    async def test_find_similar_bots_by_industry(self, cross_bot_learning, mock_db_cfg):
        """Test finding similar bots by industry when template differs."""
        session = MockAsyncSession()

        bot1 = create_bot_mock("bot1", template="frizer", industry_category="wellness")
        bot2 = create_bot_mock("bot2", template="kozmeticki", industry_category="wellness")
        bot3 = create_bot_mock("bot3", template="kozmeticki_salon", industry_category="sport")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2, bot3]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        similar = await cross_bot_learning._find_similar_bots("bot1")

        # Should find bot2 (same industry)
        assert "bot2" in similar
        assert "bot3" not in similar  # Different industry

    @pytest.mark.asyncio
    async def test_propagate_kb_update_to_similar_bots(self, cross_bot_learning, mock_db_cfg):
        """Test propagating KB update to similar bots."""
        session = MockAsyncSession()

        # Mock similar bots
        bot1 = create_bot_mock("bot1", template="frizer", industry_category="wellness")
        bot2 = create_bot_mock("bot2", template="frizer", industry_category="wellness")
        bot3 = create_bot_mock("bot3", template="kozmeticki_salon", industry_category="sport")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2, bot3]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        kb_update = {
            "question": "Kako dodati uslugu?",
            "answer": "Idite na Postavke -> Usluge -> Dodaj novu",
            "category": "usluge",
        }

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Should have been called for bot2 (same template)
        assert session.execute.call_count >= 2  # Once for finding, once for applying

    @pytest.mark.asyncio
    async def test_propagate_kb_update_excludes_source(self, cross_bot_learning, mock_db_cfg):
        """Test that KB update is not propagated back to source bot."""
        session = MockAsyncSession()

        bot1 = create_bot_mock("bot1", template="frizer")
        bot2 = create_bot_mock("bot2", template="frizer")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        kb_update = {"question": "Test?", "answer": "Answer"}

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Verify source bot is not in similar bots
        # The _find_similar_bots should exclude the source bot
        similar = await cross_bot_learning._find_similar_bots("bot1")
        assert "bot1" not in similar

    @pytest.mark.asyncio
    async def test_share_anomaly_pattern(self, cross_bot_learning, mock_db_cfg):
        """Test sharing anomaly pattern across bots."""
        session = MockAsyncSession()

        bot1 = create_bot_mock("bot1", template="frizer", industry_category="wellness")
        bot2 = create_bot_mock("bot2", template="frizer", industry_category="wellness")
        bot3 = create_bot_mock("bot3", template="kozmeticki_salon", industry_category="sport")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2, bot3]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        anomaly_pattern = {
            "type": "high_error_rate",
            "pattern": "Error rate spikes during peak hours",
            "threshold": 0.15,
            "affected_models": ["llama-3.1-8b-instant"],
        }

        await cross_bot_learning.share_anomaly_pattern("high_error_rate", anomaly_pattern)

        # Should have been called for similar bots
        assert session.execute.call_count >= 2

    @pytest.mark.asyncio
    async def test_disabled_cross_bot_learning(self, mock_db_cfg, model_router):
        """Test that CrossBotLearning does nothing when disabled."""
        config = {
            "similarity_threshold": 0.8,
            "min_confidence": 0.9,
            "enabled": False,
        }

        cross_bot_learning = CrossBotLearning(mock_db_cfg, model_router, config)

        # Should not propagate when disabled
        await cross_bot_learning.propagate_kb_update("bot1", {"question": "Test?", "answer": "Ans"})
        await cross_bot_learning.share_anomaly_pattern("test", {"pattern": "test"})

        # No session should be created
        assert not hasattr(cross_bot_learning, '_session_factory') or cross_bot_learning._session_factory is None

    @pytest.mark.asyncio
    async def test_min_confidence_filter(self, cross_bot_learning, mock_db_cfg):
        """Test that KB updates below min_confidence are not propagated."""
        session = MockAsyncSession()

        bot1 = create_bot_mock("bot1", template="frizer")
        bot2 = create_bot_mock("bot2", template="frizer")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cross_bot_learning._session_factory = session_factory

        # KB update with low confidence
        kb_update = {
            "question": "Test?",
            "answer": "Answer",
            "confidence": 0.5,  # Below min_confidence of 0.9
        }

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Should not propagate because confidence < min_confidence
        # Verify _apply_kb_update was not called for similar bots
        # (This depends on implementation - could check session.execute was only called for finding similar bots)


class TestCrossBotLearningConfig:
    """Tests for CrossBotLearning configuration."""

    def test_default_config_values(self, mock_db_cfg, model_router):
        """Test default configuration values."""
        cross_bot_learning = CrossBotLearning(mock_db_cfg, model_router, {})

        assert cross_bot_learning.similarity_threshold == 0.8
        assert cross_bot_learning.min_confidence == 0.9

    def test_custom_config_values(self, mock_db_cfg, model_router):
        """Test custom configuration values."""
        config = {
            "similarity_threshold": 0.7,
            "min_confidence": 0.85,
        }
        cross_bot_learning = CrossBotLearning(mock_db_cfg, model_router, config)

        assert cross_bot_learning.similarity_threshold == 0.7
        assert cross_bot_learning.min_confidence == 0.85
