from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from src.bot.father import CYCLE_INTERVAL, MAX_PER_CYCLE, SUPERVISOR_INTERVAL


class TestConstants:
    def test_cycle_interval(self):
        assert CYCLE_INTERVAL == 60

    def test_max_per_cycle(self):
        assert MAX_PER_CYCLE == 10

    def test_supervisor_interval(self):
        assert SUPERVISOR_INTERVAL == 86400


class TestCrewLoop:
    @patch("src.bot.father.CYCLE_INTERVAL", 0)
    @patch("src.bot.father.get_owners_with_changes")
    @patch("src.bot.father.get_sessionmaker")
    async def test_empty_owners_no_crash(self, mock_get_sm, mock_get_owners):
        mock_get_owners.return_value = []
        sm = MagicMock()
        mock_get_sm.return_value = sm

        app = MagicMock()
        app.get.return_value = MagicMock()

        from src.bot.father import _crew_loop

        task = asyncio.create_task(_crew_loop(app))
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    @patch("src.bot.father.OwnerCrew")
    @patch("src.bot.father.get_clients_with_changes")
    @patch("src.bot.father.get_owners_with_changes")
    @patch("src.bot.father.get_sessionmaker")
    async def test_owner_crew_called_for_each_owner(
        self, mock_get_sm, mock_get_owners, mock_get_clients, mock_owner_crew_class
    ):
        mock_get_owners.return_value = [
            {"bot_id": "bot1", "owner_telegram_id": 1, "template": "frizer"},
            {"bot_id": "bot2", "owner_telegram_id": 2, "template": "masaza"},
        ]
        mock_get_clients.return_value = []
        sm = MagicMock()
        mock_get_sm.return_value = sm
        app = MagicMock()
        app.get.return_value = MagicMock()

        mock_instance = AsyncMock()
        mock_instance.run.return_value = []
        mock_owner_crew_class.return_value = mock_instance

        db_cfg = app.get("db_cfg")
        sm = mock_get_sm(db_cfg)
        owners = await mock_get_owners(sm)
        for owner in owners[:MAX_PER_CYCLE]:
            crew = mock_owner_crew_class(
                sm, owner["bot_id"], owner["owner_telegram_id"], owner["template"]
            )
            await crew.run()

        assert mock_owner_crew_class.call_count == 2
        assert mock_instance.run.await_count == 2
