from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.father import AIDecision, AIInsight, BotQuestion, BotRegistry


@pytest.fixture
async def sm():
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


class TestSaveInsight:
    async def test_inserts_and_returns_id(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_insight

        result_id = await save_insight(
            sm, bot_id="bot1", content="Test insight", insight_type="filter_stats"
        )

        async with sm() as s:
            row = (await s.execute(select(AIInsight).where(AIInsight.id == result_id))).scalar_one()
            assert row.bot_id == "bot1"
            assert row.content == "Test insight"
            assert row.insight_type == "filter_stats"
            assert row.severity == "info"
            assert row.metadata_json == "{}"

    async def test_accepts_custom_severity_and_metadata(
        self, sm: async_sessionmaker[AsyncSession]
    ) -> None:
        from src.father.crew_db import save_insight

        result_id = await save_insight(
            sm,
            bot_id="bot2",
            content="Critical!",
            insight_type="business_insight",
            severity="critical",
            metadata_json='{"key": "val"}',
        )

        async with sm() as s:
            row = (await s.execute(select(AIInsight).where(AIInsight.id == result_id))).scalar_one()
            assert row.severity == "critical"
            assert row.metadata_json == '{"key": "val"}'


class TestSaveDecision:
    async def test_inserts_and_returns_id(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_decision

        result_id = await save_decision(
            sm, bot_id="bot1", action="alert", message="Something happened"
        )

        async with sm() as s:
            row = (
                await s.execute(select(AIDecision).where(AIDecision.id == result_id))
            ).scalar_one()
            assert row.bot_id == "bot1"
            assert row.action == "alert"
            assert row.message == "Something happened"
            assert row.target == ""
            assert row.severity == "info"
            assert row.was_helpful is None

    async def test_accepts_target_and_severity(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_decision

        result_id = await save_decision(
            sm,
            bot_id="bot2",
            action="ask_owner",
            message="Question?",
            target="owner",
            severity="warning",
        )

        async with sm() as s:
            row = (
                await s.execute(select(AIDecision).where(AIDecision.id == result_id))
            ).scalar_one()
            assert row.target == "owner"
            assert row.severity == "warning"


class TestSaveQuestion:
    async def test_inserts_and_returns_id(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_question

        result_id = await save_question(sm, bot_id="bot1", target="owner", question="How are you?")

        async with sm() as s:
            row = (
                await s.execute(select(BotQuestion).where(BotQuestion.id == result_id))
            ).scalar_one()
            assert row.bot_id == "bot1"
            assert row.target == "owner"
            assert row.question == "How are you?"
            assert row.answered is False
            assert row.answer_text == ""


class TestUpdateDecisionFeedback:
    async def test_sets_was_helpful_true(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_decision, update_decision_feedback

        decision_id = await save_decision(sm, bot_id="bot1", action="alert", message="Test")
        await update_decision_feedback(sm, decision_id=decision_id, was_helpful=True)

        async with sm() as s:
            row = (
                await s.execute(select(AIDecision).where(AIDecision.id == decision_id))
            ).scalar_one()
            assert row.was_helpful is True

    async def test_sets_was_helpful_false(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import save_decision, update_decision_feedback

        decision_id = await save_decision(sm, bot_id="bot1", action="alert", message="Test")
        await update_decision_feedback(sm, decision_id=decision_id, was_helpful=False)

        async with sm() as s:
            row = (
                await s.execute(select(AIDecision).where(AIDecision.id == decision_id))
            ).scalar_one()
            assert row.was_helpful is False


class TestGetOwnersWithChanges:
    async def test_returns_active_bots_with_template(
        self, sm: async_sessionmaker[AsyncSession]
    ) -> None:
        from src.father.crew_db import get_owners_with_changes

        async with sm() as s:
            bot1 = BotRegistry(
                bot_id="bot_active",
                token_encrypted="tok1",
                owner_telegram_id=111,
                template="salon",
                is_active=True,
            )
            bot2 = BotRegistry(
                bot_id="bot_inactive",
                token_encrypted="tok2",
                owner_telegram_id=222,
                template="gym",
                is_active=False,
            )
            s.add_all([bot1, bot2])
            await s.commit()

        result = await get_owners_with_changes(sm)

        assert len(result) == 1
        assert result[0]["bot_id"] == "bot_active"
        assert result[0]["owner_telegram_id"] == 111
        assert result[0]["template"] == "salon"

    async def test_returns_empty_list_for_fresh_db(
        self, sm: async_sessionmaker[AsyncSession]
    ) -> None:
        from src.father.crew_db import get_owners_with_changes

        result = await get_owners_with_changes(sm)
        assert result == []


class TestGetClientsWithChanges:
    async def test_returns_bots(self, sm: async_sessionmaker[AsyncSession]) -> None:
        from src.father.crew_db import get_clients_with_changes

        async with sm() as s:
            bot = BotRegistry(
                bot_id="bot1",
                token_encrypted="tok1",
                owner_telegram_id=111,
                template="salon",
                is_active=True,
            )
            s.add(bot)
            await s.commit()

        result = await get_clients_with_changes(sm)

        assert len(result) == 1
        assert result[0]["bot_id"] == "bot1"
        assert result[0]["owner_telegram_id"] == 111
