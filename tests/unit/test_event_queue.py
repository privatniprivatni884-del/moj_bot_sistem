"""Tests for child bot local event queue with rotation."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from src.models.child import PendingEvent


class TestEventQueueRotation:
    """Tests for event queue rotation logic."""

    MAX_QUEUE_SIZE = 10000
    WATERMARK_PCT = 80
    DROP_OLDEST_PCT = 10

    @pytest.fixture
    def mock_session(self):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.__aexit__ = AsyncMock()
        session.execute = AsyncMock()
        session.add = MagicMock()
        session.commit = AsyncMock()
        return session

    @pytest.fixture
    def mock_sm(self, mock_session):
        sm = MagicMock(return_value=mock_session)
        return sm

    async def test_enqueue_adds_event(self, mock_sm, mock_session):
        from src.bot.child.event_queue import enqueue_event

        # Mock count query to return 0 (queue not full)
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        
        # Mock existing check to return None (no existing)
        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = None
        
        # execute is called twice: first for count, then for existing check
        mock_session.execute.side_effect = [count_result, existing_result]

        result = await enqueue_event(
            mock_sm,
            bot_id="test-bot",
            event_type="appointment_booked",
            payload={"service": "Sisanje"},
        )

        assert result is True
        mock_session.add.assert_called_once()
        added_event = mock_session.add.call_args[0][0]
        assert isinstance(added_event, PendingEvent)
        assert added_event.bot_id == "test-bot"
        assert added_event.event_type == "appointment_booked"
        assert json.loads(added_event.payload_json) == {"service": "Sisanje"}
        mock_session.commit.assert_awaited_once()

    async def test_enqueue_dedupes_by_event_key(self, mock_sm, mock_session):
        from src.bot.child.event_queue import enqueue_event, _make_event_key

        # First enqueue - count=0, no existing
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = None
        mock_session.execute.side_effect = [count_result, existing_result]

        event_key = _make_event_key("test-bot", "appointment_booked", {"service": "Sisanje"})
        
        await enqueue_event(
            mock_sm,
            bot_id="test-bot",
            event_type="appointment_booked",
            payload={"service": "Sisanje"},
        )

        # Second enqueue with same key - should detect existing
        count_result2 = MagicMock()
        count_result2.scalar.return_value = 1  # queue has 1 event now
        existing_result2 = MagicMock()
        existing_result2.scalar_one_or_none.return_value = MagicMock(sent=True)
        mock_session.execute.side_effect = [count_result2, existing_result2]

        result = await enqueue_event(
            mock_sm,
            bot_id="test-bot",
            event_type="appointment_booked",
            payload={"service": "Sisanje"},
        )

        assert result is True
        # Should not add again (add was only called once from first enqueue)
        assert mock_session.add.call_count == 1

    async def test_rotation_triggers_at_watermark(self, mock_sm, mock_session):
        from src.bot.child.event_queue import maybe_rotate_queue

        # Set queue at watermark (80% of 10000 = 8000)
        count_result = MagicMock()
        count_result.scalar.return_value = 8000
        
        # Mock the rotation to delete oldest 10% (1000 events)
        delete_result = MagicMock()
        delete_result.rowcount = 1000
        
        # _rotate_queue does 2 execute calls: count + delete
        mock_session.execute.side_effect = [count_result, delete_result]

        rotated = await maybe_rotate_queue(mock_sm)

        assert rotated is True
        # Should have executed delete for oldest 10%
        assert mock_session.execute.call_count >= 2
        mock_session.commit.assert_awaited()

    async def test_rotation_drops_oldest_10_percent(self, mock_sm, mock_session):
        from src.bot.child.event_queue import maybe_rotate_queue

        # Queue at max size
        count_result = MagicMock()
        count_result.scalar.return_value = 10000
        
        # Mock delete to return 1000 rows deleted
        delete_result = MagicMock()
        delete_result.rowcount = 1000
        
        mock_session.execute.side_effect = [count_result, delete_result]

        rotated = await maybe_rotate_queue(mock_sm)

        assert rotated is True
        # Check that delete was called with subquery containing LIMIT 1000 (10% of 10000)
        delete_calls = [c for c in mock_session.execute.call_args_list 
                       if "DELETE" in str(c[0][0]).upper()]
        assert len(delete_calls) >= 1
        # Verify subquery with LIMIT 1000 (compile with literal_binds)
        delete_stmt = delete_calls[0][0][0]
        compiled = str(delete_stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "LIMIT 1000" in compiled
        assert "ORDER BY" in compiled.upper()

    async def test_no_rotation_below_watermark(self, mock_sm, mock_session):
        from src.bot.child.event_queue import maybe_rotate_queue

        # Queue at 50% - below watermark
        count_result = MagicMock()
        count_result.scalar.return_value = 5000
        mock_session.execute.return_value = count_result

        rotated = await maybe_rotate_queue(mock_sm)

        assert rotated is False
        # Should not have executed any DELETE
        delete_calls = [c for c in mock_session.execute.call_args_list 
                       if "DELETE" in str(c[0][0]).upper()]
        assert len(delete_calls) == 0

    async def test_rotation_uses_created_at_ordering(self, mock_sm, mock_session):
        from src.bot.child.event_queue import maybe_rotate_queue

        count_result = MagicMock()
        count_result.scalar.return_value = 9000
        
        delete_result = MagicMock()
        delete_result.rowcount = 1000
        
        mock_session.execute.side_effect = [count_result, delete_result]

        await maybe_rotate_queue(mock_sm)

        # Check ORDER BY created_at ASC in delete subquery
        delete_calls = [c for c in mock_session.execute.call_args_list 
                       if "DELETE" in str(c[0][0]).upper()]
        assert len(delete_calls) >= 1
        delete_stmt = delete_calls[0][0][0]
        compiled = str(delete_stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "ORDER BY" in compiled.upper()
        assert "CREATED_AT" in compiled.upper()
        assert "ASC" in compiled.upper()


class TestEventQueueFlush:
    """Tests for event queue flush loop."""

    @pytest.fixture
    def mock_session(self):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.__aexit__ = AsyncMock()
        session.execute = AsyncMock()
        session.add = MagicMock()
        session.commit = AsyncMock()
        return session

    @pytest.fixture
    def mock_sm(self, mock_session):
        sm = MagicMock(return_value=mock_session)
        return sm

    def _make_event(self, event_id: int, due: bool = True) -> MagicMock:
        """Create a mock event with all required attributes."""
        ev = MagicMock(spec=PendingEvent)
        ev.id = event_id
        ev.bot_id = "test-bot"
        ev.event_type = "test_event"
        ev.payload_json = '{}'
        ev.event_key = f"key{event_id}"
        ev.sent = False
        ev.attempts = 0
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        if due:
            ev.next_attempt_at = now_naive
        else:
            # Far future
            ev.next_attempt_at = now_naive.replace(year=2099)
        ev.created_at = now_naive
        return ev

    async def test_flush_sends_pending_events(self, mock_sm, mock_session):
        from src.bot.child.event_queue import flush_pending_events

        # Create mock pending events
        ev1 = self._make_event(1)
        ev1.event_type = "appointment_booked"
        ev1.payload_json = '{"service": "Sisanje"}'
        ev1.event_key = "key1"

        ev2 = self._make_event(2)
        ev2.event_type = "client_visit"
        ev2.payload_json = '{"client_id": 123}'
        ev2.event_key = "key2"

        # Mock select to return pending events
        select_result = MagicMock()
        select_result.scalars.return_value.all.return_value = [ev1, ev2]
        mock_session.execute.return_value = select_result

        # Mock post_event to succeed
        with patch("src.bot.child.event_queue._post_event", new_callable=AsyncMock, return_value=True) as post_mock:
            sent_count = await flush_pending_events(mock_sm, batch_size=100)

        assert sent_count == 2
        assert ev1.sent is True
        assert ev2.sent is True
        assert post_mock.await_count == 2
        mock_session.commit.assert_awaited()

    async def test_flush_respects_batch_size(self, mock_sm, mock_session):
        from src.bot.child.event_queue import flush_pending_events

        # Create 150 mock events
        events = [self._make_event(i) for i in range(150)]

        select_result = MagicMock()
        select_result.scalars.return_value.all.return_value = events[:100]  # Only first 100 due to LIMIT
        mock_session.execute.return_value = select_result

        with patch("src.bot.child.event_queue._post_event", new_callable=AsyncMock, return_value=True):
            sent_count = await flush_pending_events(mock_sm, batch_size=100)

        # Should only process batch_size (100) events
        assert sent_count == 100

    async def test_flush_retries_failed_events(self, mock_sm, mock_session):
        from src.bot.child.event_queue import flush_pending_events

        ev = self._make_event(1)

        select_result = MagicMock()
        select_result.scalars.return_value.all.return_value = [ev]
        mock_session.execute.return_value = select_result

        with patch("src.bot.child.event_queue._post_event", new_callable=AsyncMock, return_value=False):
            sent_count = await flush_pending_events(mock_sm, batch_size=100)

        assert sent_count == 0
        assert ev.sent is False
        assert ev.attempts == 1
        # next_attempt_at should be updated with exponential backoff
        assert ev.next_attempt_at is not None

    async def test_flush_only_due_events(self, mock_sm, mock_session):
        from src.bot.child.event_queue import flush_pending_events

        # Event due now
        ev_due = self._make_event(2, due=True)

        select_result = MagicMock()
        select_result.scalars.return_value.all.return_value = [ev_due]  # Only due event returned
        mock_session.execute.return_value = select_result

        with patch("src.bot.child.event_queue._post_event", new_callable=AsyncMock, return_value=True):
            sent_count = await flush_pending_events(mock_sm, batch_size=100)

        # Should only process the due event
        assert sent_count == 1


class TestEventQueueConstants:
    """Tests for event queue constants."""

    def test_max_queue_size_constant(self):
        from src.bot.child.event_queue import MAX_QUEUE_SIZE
        assert MAX_QUEUE_SIZE == 10000

    def test_watermark_percentage_constant(self):
        from src.bot.child.event_queue import WATERMARK_PCT
        assert WATERMARK_PCT == 80

    def test_drop_oldest_percentage_constant(self):
        from src.bot.child.event_queue import DROP_OLDEST_PCT
        assert DROP_OLDEST_PCT == 10
