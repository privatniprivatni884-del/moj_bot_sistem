"""Integration tests for CrossBotLearning with real SQLite database."""

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.botops.cross_bot_learning import CrossBotLearning
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier
from src.models import Base
from src.models.child import KnowledgeBase
from src.models.father import BotRegistry


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture
async def db_ctx():
    """Create SQLite in-memory database with schema stripping."""
    print("\n=== FIXTURE db_ctx: Starting ===")
    # Create engine with schema_translate_map to handle father schema
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        execution_options={"schema_translate_map": {"father": None}}
    )
    # Strip schemas from tables
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t] = t.schema
            t.schema = None
    print(f"=== FIXTURE db_ctx: Stripped {len(original_schemas)} table schemas ===")
    print(f"=== FIXTURE db_ctx: BotRegistry.__table__.schema = {BotRegistry.__table__.schema} ===")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        print("=== FIXTURE db_ctx: Tables created ===")
        sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        yield sm
    finally:
        print("=== FIXTURE db_ctx: Cleaning up ===")
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t in original_schemas:
                t.schema = original_schemas[t]
        print("=== FIXTURE db_ctx: Schemas restored ===")


@pytest.fixture
async def test_session(db_ctx):
    """Provide a test session."""
    async with db_ctx() as session:
        yield session


@pytest.fixture
async def model_router():
    """Create a model router for testing."""
    model_chain = [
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
    return ModelRouter(model_chain=model_chain, db_cfg=None)


@pytest.fixture
def cross_bot_config():
    """Default config for cross-bot learning."""
    return {
        "similarity_threshold": 0.3,
        "min_confidence": 0.9,
        "enabled": True,
    }


@pytest.fixture
async def cross_bot_learning(db_ctx, model_router, cross_bot_config):
    """Create CrossBotLearning instance with test sessionmaker."""
    def session_factory():
        return db_ctx()

    return CrossBotLearning(
        db_cfg=None,
        model_router=model_router,
        config=cross_bot_config,
        session_factory=session_factory,
    )


async def _make_bot(session, bot_id: str, template: str = "frizer", industry_category: str = "wellness", is_active: bool = True):
    """Create a BotRegistry entry in the database."""
    bot = BotRegistry(
        bot_id=bot_id,
        template=template,
        industry_category=industry_category,
        is_active=is_active,
        owner_telegram_id=123456,
        token_encrypted="test_token",
        status="active",
        cross_learning_enabled=True,
    )
    session.add(bot)
    await session.flush()
    return bot


async def _make_kb_entry(session, owner_id: int = 1, question: str = "Test?", answer: str = "Answer", category: str = "test", source_bot_id: str = None, template: str = "frizer", confidence: float = 0.9):
    """Create a KnowledgeBase entry in the database."""
    kb = KnowledgeBase(
        owner_id=owner_id,
        question=question,
        answer=answer,
        category=category,
        source_bot_id=source_bot_id,
        template=template,
        confidence=confidence,
    )
    session.add(kb)
    await session.flush()
    return kb


class TestCrossBotLearningIntegration:
    """Integration tests for CrossBotLearning with real database."""

    @pytest.mark.asyncio
    async def test_cross_bot_learning_initialization(self, cross_bot_learning):
        """Test CrossBotLearning initializes with correct config."""
        assert cross_bot_learning.similarity_threshold == 0.3
        assert cross_bot_learning.min_confidence == 0.9
        assert cross_bot_learning.enabled is True
        assert cross_bot_learning._session_factory is not None

    @pytest.mark.asyncio
    async def test_find_similar_bots_by_template(self, db_ctx, cross_bot_learning):
        """Test finding similar bots by template."""
        # Create test bots in database
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot3", template="kozmeticki_salon", industry_category="sport")
            await session.commit()

        similar = await cross_bot_learning._find_similar_bots("bot1")

        # Should find bots with same template (excluding self)
        assert "bot2" in similar
        assert "bot1" not in similar  # Exclude source bot
        assert "bot3" not in similar  # Different template

    @pytest.mark.asyncio
    async def test_find_similar_bots_by_industry(self, db_ctx, cross_bot_learning):
        """Test finding similar bots by industry when template differs."""
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="kozmeticki", industry_category="wellness")
            await _make_bot(session, "bot3", template="kozmeticki_salon", industry_category="sport")
            await session.commit()

        similar = await cross_bot_learning._find_similar_bots("bot1")

        # Should find bot2 (same industry)
        assert "bot2" in similar
        assert "bot3" not in similar  # Different industry

    @pytest.mark.asyncio
    async def test_propagate_kb_update_to_similar_bots(self, db_ctx, cross_bot_learning):
        """Test propagating KB update to similar bots."""
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot3", template="kozmeticki_salon", industry_category="sport")
            await session.commit()

        kb_update = {
            "question": "Kako dodati uslugu?",
            "answer": "Idite na Postavke -> Usluge -> Dodaj novu",
            "category": "usluge",
            "confidence": 0.95,
        }

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Verify KB entry was created for bot2 (similar bot)
        async with db_ctx() as session:
            result = await session.execute(
                select(KnowledgeBase).where(
                    KnowledgeBase.source_bot_id == "bot2",
                    KnowledgeBase.question == kb_update["question"],
                )
            )
            kb_entry = result.scalar_one_or_none()
            assert kb_entry is not None
            assert kb_entry.answer == kb_update["answer"]
            assert kb_entry.keywords == kb_update["category"]
            assert kb_entry.confidence == kb_update["confidence"]

    @pytest.mark.asyncio
    async def test_propagate_kb_update_excludes_source(self, db_ctx, cross_bot_learning):
        """Test that KB update is not propagated back to source bot."""
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="frizer", industry_category="wellness")
            await session.commit()

        kb_update = {"question": "Test?", "answer": "Answer", "confidence": 0.95}

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Verify source bot is not in similar bots
        similar = await cross_bot_learning._find_similar_bots("bot1")
        assert "bot1" not in similar

    @pytest.mark.asyncio
    async def test_share_anomaly_pattern(self, db_ctx, cross_bot_learning):
        """Test sharing anomaly pattern across bots."""
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot3", template="kozmeticki_salon", industry_category="sport")
            await session.commit()

        anomaly_pattern = {
            "type": "high_error_rate",
            "pattern": "Error rate spikes during peak hours",
            "threshold": 0.15,
            "affected_models": ["llama-3.1-8b-instant"],
            "source_bot_id": "bot1",
        }

        await cross_bot_learning.share_anomaly_pattern("high_error_rate", anomaly_pattern)

        # Verify the method completed without error
        similar = await cross_bot_learning._find_similar_bots("bot1")
        assert "bot2" in similar
        assert "bot3" not in similar

    @pytest.mark.asyncio
    async def test_disabled_cross_bot_learning(self, db_ctx, model_router):
        """Test that CrossBotLearning does nothing when disabled."""
        config = {
            "similarity_threshold": 0.8,
            "min_confidence": 0.9,
            "enabled": False,
        }

        def session_factory():
            return db_ctx()

        cross_bot_learning = CrossBotLearning(
            db_cfg=None,
            model_router=model_router,
            config=config,
            session_factory=session_factory,
        )

        # Should not propagate when disabled
        await cross_bot_learning.propagate_kb_update("bot1", {"question": "Test?", "answer": "Ans"})
        await cross_bot_learning.share_anomaly_pattern("test", {"pattern": "test"})

        # Session factory should be None when disabled
        assert cross_bot_learning._session_factory is None

    @pytest.mark.asyncio
    async def test_min_confidence_filter(self, db_ctx, cross_bot_learning):
        """Test that KB updates below min_confidence are not propagated."""
        async with db_ctx() as session:
            await _make_bot(session, "bot1", template="frizer", industry_category="wellness")
            await _make_bot(session, "bot2", template="frizer", industry_category="wellness")
            await session.commit()

        # KB update with low confidence
        kb_update = {
            "question": "Test?",
            "answer": "Answer",
            "confidence": 0.5,  # Below min_confidence of 0.9
        }

        await cross_bot_learning.propagate_kb_update("bot1", kb_update)

        # Verify no KB entry was created for bot2 (should not propagate)
        async with db_ctx() as session:
            result = await session.execute(
                select(KnowledgeBase).where(
                    KnowledgeBase.source_bot_id == "bot2",
                    KnowledgeBase.question == "Test?",
                )
            )
            kb_entry = result.scalar_one_or_none()
            assert kb_entry is None


class TestCrossBotLearningConfigIntegration:
    """Integration tests for CrossBotLearning configuration."""

    @pytest.mark.asyncio
    async def test_default_config_values(self, db_ctx, model_router):
        """Test default configuration values."""
        def session_factory():
            return db_ctx()

        cross_bot_learning = CrossBotLearning(
            db_cfg=None,
            model_router=model_router,
            config={},
            session_factory=session_factory,
        )

        assert cross_bot_learning.similarity_threshold == 0.8
        assert cross_bot_learning.min_confidence == 0.9

    @pytest.mark.asyncio
    async def test_custom_config_values(self, db_ctx, model_router):
        """Test custom configuration values."""
        config = {
            "similarity_threshold": 0.7,
            "min_confidence": 0.85,
        }

        def session_factory():
            return db_ctx()

        cross_bot_learning = CrossBotLearning(
            db_cfg=None,
            model_router=model_router,
            config=config,
            session_factory=session_factory,
        )

        assert cross_bot_learning.similarity_threshold == 0.7
        assert cross_bot_learning.min_confidence == 0.85
