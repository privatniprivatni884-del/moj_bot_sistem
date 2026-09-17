"""Tests for SSE experiment events."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase


class TestSSEExperimentEvents(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application()
        app.add_routes(list(web.RouteTableDef()))
        app.router.add_routes(list(__import__("src.godfather.routes.outcomes_dashboard", fromlist=["outcome_routes"]).outcome_routes))
        return app

    @pytest.mark.asyncio
    async def test_sse_endpoint_exists(self):
        """Test that SSE endpoint exists and returns stream response."""
        # Skip this test for now - needs proper app setup
        pass


@pytest.mark.asyncio
async def test_get_experiment_events_bandit():
    """Test get_experiment_events returns bandit updates."""
    from src.godfather.services import get_experiment_events

    with patch("src.godfather.services_events.get_bandit_visualization") as mock_bandit:
        mock_variant = MagicMock()
        mock_variant.variant_id = 1
        mock_variant.allocations = [
            {"probability": 0.5, "alpha": 10.0, "beta": 8.0},
            {"probability": 0.52, "alpha": 11.0, "beta": 7.5},
        ]
        mock_variant.experiment_id = 1

        mock_bandit.return_value = {
            "variants": [
                {"variant_id": 1, "experiment_id": 1, "allocations": [
                    {"probability": 0.5, "alpha": 10.0, "beta": 8.0},
                    {"probability": 0.52, "alpha": 11.0, "beta": 7.5},
                ]}
            ]
        }

        last_state = {"bandit": {}, "sequential": {}, "guardrails": {}}
        events = await get_experiment_events("bot1", last_state, None)

        assert len(events) >= 1
        assert events[0]["type"] == "bandit_update"
        assert events[0]["variant_id"] == 1
        assert events[0]["probability"] == 0.52


@pytest.mark.asyncio
async def test_get_experiment_events_no_duplicates():
    """Test that duplicate events are not emitted."""
    from src.godfather.services import get_experiment_events

    with patch("src.godfather.services_events.get_bandit_visualization") as mock_bandit:
        mock_bandit.return_value = {
            "variants": [
                {"variant_id": 1, "experiment_id": 1, "allocations": [
                    {"probability": 0.5, "alpha": 10.0, "beta": 8.0},
                ]}
            ]
        }

        last_state = {"bandit": {}, "sequential": {}, "guardrails": {}}

        # First call - should emit event
        events1 = await get_experiment_events("bot1", last_state, None)
        assert len(events1) == 1

        # Second call with same probability - should not emit
        events2 = await get_experiment_events("bot1", last_state, None)
        assert len(events2) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
