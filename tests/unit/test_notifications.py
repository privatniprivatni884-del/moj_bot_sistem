from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from src.models.child import OwnerNotification
from src.services.notifications import flush_undelivered, record_undelivered


class TestOwnerNotification:
    async def test_record_and_flush_undelivered(self):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.add = MagicMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)

        await record_undelivered(sm, 1, "bot1", "Poruka")
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert isinstance(added, OwnerNotification)
        assert added.owner_id == 1
        assert added.bot_id == "bot1"
        assert added.text == "Poruka"
        session.commit.assert_awaited_once()

        sent = await flush_undelivered(sm, 1, MagicMock(), MagicMock())
        assert sent == 0

    async def test_flush_sends_summary_and_messages_for_pending(self):
        n1 = MagicMock()
        n2 = MagicMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [n1, n2]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        bot = MagicMock()
        bot.send_message = AsyncMock()
        cfg = MagicMock()
        cfg.bot.owner_id = 12345

        sent = await flush_undelivered(sm, 1, bot, cfg)

        assert sent == 2
        session.commit.assert_awaited_once()
        assert n1.delivered_at is not None
        assert n2.delivered_at is not None
        assert bot.send_message.await_count == 3
        first = bot.send_message.await_args_list[0]
        assert first.kwargs["chat_id"] == 12345
        assert "propustili ste 2" in first.kwargs["text"]

    async def test_flush_send_failure_marks_delivered_and_returns_zero(self):
        n1 = MagicMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [n1]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        bot = MagicMock()
        bot.send_message = AsyncMock(side_effect=RuntimeError("boom"))
        cfg = MagicMock()
        cfg.bot.owner_id = 12345

        sent = await flush_undelivered(sm, 1, bot, cfg)

        assert sent == 0
        assert n1.delivered_at is not None
        session.commit.assert_awaited_once()
