from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.config import DatabaseConfig
from src.crews.father.db import (
    _safe_json,
    delete_insight,
    get_bots_with_pending_events,
    get_client_candidates,
    get_clients_with_changes,
    get_owner_data,
    get_owners_with_changes,
    get_pending_decisions,
    get_upcoming_appointments,
    log_decision_event,
    mark_events_processed,
    save_decision,
    save_escalation,
    save_insight,
    save_insight_dedupe,
    should_analyze,
    update_analyzed_at,
)
from src.crews.models import EscalationRequest, MentorInsight
from src.models.father import AiInsight


@pytest.mark.asyncio
async def test_save_insight():
    db_cfg = MagicMock(spec=DatabaseConfig)
    insight = MentorInsight(action="ask_owner", message="Test poruka")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_insight(db_cfg, "test-bot", insight)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_save_escalation():
    db_cfg = MagicMock(spec=DatabaseConfig)
    req = EscalationRequest(source_bot_id="bot-1", reason="test", severity="warning")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_escalation(db_cfg, req)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_upcoming_appointments_returns_counts():
    db_cfg = MagicMock(spec=DatabaseConfig)
    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"
    session = AsyncMock()
    session.__aenter__.return_value = session
    today = datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc).date()
    result = MagicMock()
    result.all.return_value = [(today, 2), (today + timedelta(days=1), 3)]
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db.now_aware",
            return_value=datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc),
        ),
    ):
        counts = await get_upcoming_appointments(db_cfg, "frizer-e276ed25")

    assert counts == {"today": 2, "tomorrow": 3}
    assert "frizer_e276ed25.appointments" in str(session.execute.call_args[0][0])


@pytest.mark.asyncio
async def test_get_upcoming_appointments_defaults_to_zero():
    db_cfg = MagicMock(spec=DatabaseConfig)
    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.all.return_value = []
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db.now_aware",
            return_value=datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc),
        ),
    ):
        counts = await get_upcoming_appointments(db_cfg, "frizer-e276ed25")

    assert counts == {"today": 0, "tomorrow": 0}


@pytest.mark.asyncio
async def test_get_upcoming_appointments_uses_timezone():
    db_cfg = MagicMock(spec=DatabaseConfig)
    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.all.return_value = []
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db.now_aware",
            return_value=datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc),
        ) as mock_now,
    ):
        await get_upcoming_appointments(db_cfg, "frizer-e276ed25", tz="Europe/Belgrade")

    mock_now.assert_called_once_with("Europe/Belgrade")


@pytest.mark.asyncio
async def test_save_insight_dedupe_inserts_when_none_open(sm: async_sessionmaker[AsyncSession]):
    db_cfg = MagicMock(spec=DatabaseConfig)
    insight = MentorInsight(action="alert", message="Nemas usluga", severity="warning")

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        inserted = await save_insight_dedupe(db_cfg, "test-bot", insight)

    assert inserted is True
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 1
        assert rows[0].message == "Nemas usluga"


@pytest.mark.asyncio
async def test_save_insight_dedupe_refreshes_existing_open_same_message(
    sm: async_sessionmaker[AsyncSession],
):
    db_cfg = MagicMock(spec=DatabaseConfig)
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="test-bot",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Nemas usluga",
            )
        )
        await s.commit()
    insight = MentorInsight(action="alert", message="Nemas usluga", severity="warning")

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        inserted = await save_insight_dedupe(db_cfg, "test-bot", insight)

    assert inserted is False
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_save_insight_dedupe_inserts_on_different_message(
    sm: async_sessionmaker[AsyncSession],
):
    db_cfg = MagicMock(spec=DatabaseConfig)
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="test-bot",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Nemas usluga",
            )
        )
        await s.commit()
    insight = MentorInsight(action="alert", message="Nemas zaposlenih", severity="warning")

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        inserted = await save_insight_dedupe(db_cfg, "test-bot", insight)

    assert inserted is True
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 2


@pytest.mark.asyncio
async def test_delete_insight_removes_matching_open_row(sm: async_sessionmaker[AsyncSession]):
    db_cfg = MagicMock(spec=DatabaseConfig)
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="test-bot",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Nemas usluga",
            )
        )
        await s.commit()

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await delete_insight(db_cfg, "test-bot", "alert", "Nemas usluga")

    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 0


@pytest.mark.asyncio
async def test_delete_insight_keeps_non_matching_row(sm: async_sessionmaker[AsyncSession]):
    db_cfg = MagicMock(spec=DatabaseConfig)
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="test-bot",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Nemas usluga",
            )
        )
        await s.commit()

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await delete_insight(db_cfg, "test-bot", "alert", "Nemas zaposlenih")

    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_save_insight_dedupe_inserts_when_existing_dismissed(
    sm: async_sessionmaker[AsyncSession],
):
    db_cfg = MagicMock(spec=DatabaseConfig)
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="test-bot",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Nemas usluga",
                dismissed_at=datetime.now(timezone.utc),
            )
        )
        await s.commit()
    insight = MentorInsight(action="alert", message="Nemas usluga", severity="warning")

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        inserted = await save_insight_dedupe(db_cfg, "test-bot", insight)

    assert inserted is True
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 2


@pytest.mark.asyncio
async def test_get_owners_with_changes_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [
        (1, 12345, "Salon", "Europe/Belgrade", 3, 2)
    ]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[("frizer-e276ed25", "frizer_e276ed25")],
        ),
    ):
        results = await get_owners_with_changes(db_cfg)

    assert isinstance(results, list)
    assert len(results) == 1
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert results[0]["business_name"] == "Salon"
    assert "frizer_e276ed25.owners" in str(session.execute.call_args[0][0])


@pytest.mark.asyncio
async def test_save_decision_returns_int():
    db_cfg = MagicMock(spec=DatabaseConfig)
    decision = {
        "decision_type": "test",
        "status": "pending",
        "summary": "test summary",
        "details": {"key": "val"},
        "solution": {"action": "fix"},
        "reviewed_by": "father",
        "risk_level": "info",
    }

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    mock_record = MagicMock()
    mock_record.id = 42

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.AiDecision", return_value=mock_record),
    ):
        result = await save_decision(db_cfg, decision)

    assert result == 42
    session.add.assert_called_once_with(mock_record)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_log_decision_event():
    db_cfg = MagicMock(spec=DatabaseConfig)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await log_decision_event(
            db_cfg,
            1,
            "rejected",
            "godfather",
            prev_status="pending",
            new_status="rejected",
            notes="no reason",
        )

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_clients_with_changes_returns_list_of_dicts():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [
        ("John", 3, 1),
        ("Jane", 0, 2),
    ]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[("frizer-e276ed25", "frizer_e276ed25")],
        ),
    ):
        results = await get_clients_with_changes(db_cfg)

    assert isinstance(results, list)
    assert len(results) == 2
    assert results[0]["client_name"] == "John"
    assert results[0]["cancellations"] == 3
    assert results[0]["no_shows"] == 1
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert "frizer_e276ed25.appointments" in str(session.execute.call_args[0][0])


@pytest.mark.asyncio
async def test_get_owners_with_changes_merges_multiple_bots():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [(1, 12345, "Salon", "Europe/Belgrade", 3, 2)]
    sm = MagicMock(return_value=session)

    engine = MagicMock()
    engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.get_engine", return_value=engine),
        patch(
            "src.crews.father.db._active_child_bots",
            return_value=[
                ("frizer-e276ed25", "frizer_e276ed25"),
                ("salon-b2", "salon_b2"),
            ],
        ),
    ):
        results = await get_owners_with_changes(db_cfg)

    assert len(results) == 2
    assert results[0]["bot_id"] == "frizer-e276ed25"
    assert results[1]["bot_id"] == "salon-b2"
    assert session.execute.await_count == 2


@pytest.mark.asyncio
async def test_active_child_bots_maps_bot_id_to_schema():
    from src.crews.father.db import _active_child_bots

    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    bot_result = MagicMock()
    bot_result.all.return_value = [("frizer-e276ed25",), ("salon-b2",)]
    session.execute = AsyncMock(return_value=bot_result)
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        result = await _active_child_bots(db_cfg)

    assert result == [("frizer-e276ed25", "frizer_e276ed25"), ("salon-b2", "salon_b2")]


@pytest.mark.asyncio
async def test_get_pending_decisions_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session

    mock_decision = MagicMock()
    mock_decision.id = 1
    mock_decision.decision_type = "test"
    mock_decision.summary = "summary"
    mock_decision.details = '{"key": "val"}'
    mock_decision.risk_level = "info"
    mock_decision.created_at = None

    session.execute.return_value = MagicMock()
    session.execute.return_value.scalars.return_value.all.return_value = [mock_decision]
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        results = await get_pending_decisions(db_cfg)

    assert isinstance(results, list)
    assert len(results) == 1
    assert results[0]["id"] == 1
    assert results[0]["decision_type"] == "test"
    assert results[0]["summary"] == "summary"
    assert results[0]["details"] == {"key": "val"}
    assert results[0]["risk_level"] == "info"
    assert results[0]["created_at"] is None


def test_safe_json_valid_string():
    assert _safe_json('{"key": "value"}') == {"key": "value"}


def test_safe_json_invalid_string():
    assert _safe_json("not valid json") == {}


def test_safe_json_dict_input():
    assert _safe_json({"key": "value"}) == {"key": "value"}


def test_safe_json_none_input():
    assert _safe_json(None) == {}


class TestPendingEventHelpers:
    @pytest.mark.asyncio
    async def test_get_bots_with_pending_events(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.all.return_value = [
            ("frizer-e276ed25",),
            ("salon-b2",),
        ]
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            result = await get_bots_with_pending_events(db_cfg)

        assert result == ["frizer-e276ed25", "salon-b2"]

    @pytest.mark.asyncio
    async def test_get_owner_data_single_bot(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.first.return_value = (1, 12345, "Salon", "Europe/Belgrade", 3, 2)
        session.execute.return_value = result
        sm = MagicMock(return_value=session)

        engine = MagicMock()
        engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

        with (
            patch("src.crews.father.db.get_sessionmaker", return_value=sm),
            patch("src.crews.father.db.get_engine", return_value=engine),
        ):
            owner = await get_owner_data(db_cfg, "frizer-e276ed25")

        assert owner["bot_id"] == "frizer-e276ed25"
        assert owner["business_name"] == "Salon"
        assert owner["service_count"] == 3
        assert "frizer_e276ed25.owners" in str(session.execute.call_args[0][0])

    @pytest.mark.asyncio
    async def test_get_owner_data_none_when_missing(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.first.return_value = None
        session.execute.return_value = result
        sm = MagicMock(return_value=session)

        engine = MagicMock()
        engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

        with (
            patch("src.crews.father.db.get_sessionmaker", return_value=sm),
            patch("src.crews.father.db.get_engine", return_value=engine),
        ):
            owner = await get_owner_data(db_cfg, "frizer-e276ed25")

        assert owner is None

    @pytest.mark.asyncio
    async def test_get_client_candidates_single_bot(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.all.return_value = [("John", 3, 1)]
        sm = MagicMock(return_value=session)

        engine = MagicMock()
        engine.dialect.identifier_preparer.quote_schema.return_value = "frizer_e276ed25"

        with (
            patch("src.crews.father.db.get_sessionmaker", return_value=sm),
            patch("src.crews.father.db.get_engine", return_value=engine),
        ):
            candidates = await get_client_candidates(db_cfg, "frizer-e276ed25")

        assert candidates[0]["client_name"] == "John"
        assert candidates[0]["cancellations"] == 3
        assert candidates[0]["no_shows"] == 1
        assert "frizer_e276ed25.appointments" in str(session.execute.call_args[0][0])

    @pytest.mark.asyncio
    async def test_mark_events_processed(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            await mark_events_processed(db_cfg, "frizer-e276ed25")

        session.execute.assert_awaited_once()
        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_update_analyzed_at(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            await update_analyzed_at(db_cfg, "frizer-e276ed25")

        session.execute.assert_awaited_once()
        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_should_analyze_true_when_never_analyzed(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            result = await should_analyze(db_cfg, "frizer-e276ed25")

        assert result is True

    @pytest.mark.asyncio
    async def test_should_analyze_false_when_recent(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = datetime.now(
            timezone.utc
        )
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            result = await should_analyze(db_cfg, "frizer-e276ed25", window_minutes=15)

        assert result is False

    @pytest.mark.asyncio
    async def test_should_analyze_true_when_stale(self):
        db_cfg = MagicMock(spec=DatabaseConfig)
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = datetime.now(
            timezone.utc
        ) - timedelta(hours=1)
        sm = MagicMock(return_value=session)

        with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
            result = await should_analyze(db_cfg, "frizer-e276ed25", window_minutes=15)

        assert result is True
