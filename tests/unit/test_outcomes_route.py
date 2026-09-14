from __future__ import annotations

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request


def _route_app() -> dict:
    return {"db_cfg": MagicMock()}


def _summary_payload() -> dict:
    return {
        "total_decisions": 10,
        "measured": 8,
        "improved": 5,
        "no_change": 2,
        "worsened": 1,
        "insufficient_data": 2,
    }


async def test_outcomes_summary_200():
    from src.father.routes.outcomes import handle_outcomes_summary

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a",
        headers={"X-API-Key": "valid-key"},
        match_info={"bot_id": "bot-a"},
        app=_route_app(),
    )
    by_gap = {"knowledge_gap": {"improved": 3, "no_change": 1}}
    recent = [
        {
            "decision_id": 7,
            "summary": "reduced no-shows",
            "metric_type": "questions",
            "metric_value": 0.4,
            "window_days": 7,
            "outcome_status": "improved",
            "p_value": 0.01,
            "measured_at": "2026-08-01T00:00:00+00:00",
        }
    ]
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch(
            "src.father.routes.outcomes.get_outcomes_summary",
            new=AsyncMock(return_value=_summary_payload()),
        ),
        patch(
            "src.father.routes.outcomes.get_outcomes_by_gap_type",
            new=AsyncMock(return_value=by_gap),
        ),
        patch(
            "src.father.routes.outcomes.get_recent_outcomes",
            new=AsyncMock(return_value=recent),
        ),
    ):
        resp = await handle_outcomes_summary(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["bot_id"] == "bot-a"
    assert body["summary"]["improved"] == 5
    assert body["by_gap_type"]["knowledge_gap"]["improved"] == 3
    assert body["recent_measurements"][0]["decision_id"] == 7


async def test_outcomes_summary_500_on_error():
    from src.father.routes.outcomes import handle_outcomes_summary

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a",
        headers={"X-API-Key": "valid-key"},
        match_info={"bot_id": "bot-a"},
        app=_route_app(),
    )
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch(
            "src.father.routes.outcomes.get_outcomes_summary",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ),
    ):
        resp = await handle_outcomes_summary(request)
    assert resp.status == 500
    body = json.loads(resp.body)
    assert body == {"error": "internal error"}


async def test_outcomes_summary_db_not_configured_500():
    from src.father.routes.outcomes import handle_outcomes_summary

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a",
        headers={"X-API-Key": "valid-key"},
        match_info={"bot_id": "bot-a"},
        app={},
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await handle_outcomes_summary(request)
    assert resp.status == 500


async def test_decision_measurements_200():
    from src.father.routes.outcomes import handle_decision_measurements

    measurements = [
        SimpleNamespace(
            measurement_window_days=1,
            metric_type="questions",
            metric_value=0.3,
            outcome_status="no_change",
            p_value=0.5,
        ),
        SimpleNamespace(
            measurement_window_days=7,
            metric_type="questions",
            metric_value=0.4,
            outcome_status="improved",
            p_value=0.01,
        ),
    ]
    scalars_proxy = MagicMock()
    scalars_proxy.all.return_value = measurements
    result = MagicMock()
    result.scalars.return_value = scalars_proxy
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a/decisions/7",
        headers={"X-API-Key": "valid-key"},
        match_info={"bot_id": "bot-a", "decision_id": "7"},
        app=_route_app(),
    )

    @asynccontextmanager
    async def _fake_sm():
        yield session

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch(
            "src.father.routes.outcomes.get_sessionmaker",
            new=MagicMock(return_value=_fake_sm),
        ),
    ):
        resp = await handle_decision_measurements(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["decision_id"] == 7
    assert body["bot_id"] == "bot-a"
    assert len(body["measurements"]) == 2
    assert body["measurements"][1]["window_days"] == 7
    assert body["measurements"][1]["status"] == "improved"
    assert body["measurements"][1]["p_value"] == 0.01


async def test_decision_measurements_db_not_configured_500():
    from src.father.routes.outcomes import handle_decision_measurements

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a/decisions/7",
        headers={"X-API-Key": "valid-key"},
        match_info={"bot_id": "bot-a", "decision_id": "7"},
        app={},
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await handle_decision_measurements(request)
    assert resp.status == 500


async def test_outcomes_unauthorized_401():
    from src.father.routes.outcomes import handle_outcomes_summary

    request = make_mocked_request(
        method="GET",
        path="/api/outcomes/bot-a",
        headers={"X-API-Key": "wrong-key"},
        match_info={"bot_id": "bot-a"},
        app=_route_app(),
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await handle_outcomes_summary(request)
    assert resp.status == 401


def test_outcome_routes_registered():
    from src.father.routes import routes

    registered = {(rd.method, rd.path) for rd in routes}
    assert ("GET", "/api/outcomes/{bot_id}") in registered
    assert ("GET", "/api/outcomes/{bot_id}/decisions/{decision_id}") in registered


def _csv_app_headers() -> dict:
    return {"X-API-Key": "valid-key"}


async def test_outcomes_trending_json():
    from src.father.routes.outcomes import handle_outcomes_trending

    request = make_mocked_request(
        method="GET", path="/api/outcomes/bot-a/trending?days=7&windows=7",
        headers=_csv_app_headers(), match_info={"bot_id": "bot-a"},
        app=_route_app(),
    )
    payload = {"windows": {"7": [{"date": "2026-08-25", "improved": 2, "total": 2}]}}
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_outcomes_trending", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_outcomes_trending(request)
    assert resp.status == 200
    assert json.loads(resp.body) == payload


async def test_outcomes_trending_csv():
    from src.father.routes.outcomes import handle_outcomes_trending

    request = make_mocked_request(
        method="GET", path="/api/outcomes/bot-a/trending?days=7&windows=7&format=csv",
        headers=_csv_app_headers(), match_info={"bot_id": "bot-a"},
        app=_route_app(),
    )
    payload = {"windows": {7: [{"date": "2026-08-25", "improved": 2, "total": 2}]}}
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_outcomes_trending", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_outcomes_trending(request)
    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert "improved" in resp.text


async def test_cost_overview_endpoint():
    from src.father.routes.outcomes import handle_cost_overview

    request = make_mocked_request(
        method="GET", path="/api/cost/overview?days=30",
        headers=_csv_app_headers(), app=_route_app(),
    )
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_cost_overview",
              new=AsyncMock(return_value={"total_cost": 10.5, "total_calls": 12})),
    ):
        resp = await handle_cost_overview(request)
    assert resp.status == 200
    assert json.loads(resp.body)["total_cost"] == 10.5


async def test_cost_overview_csv():
    from src.father.routes.outcomes import handle_cost_overview

    request = make_mocked_request(
        method="GET", path="/api/cost/overview?days=30&format=csv",
        headers=_csv_app_headers(), app=_route_app(),
    )
    payload = {
        "total_cost": 10.5,
        "total_calls": 12,
        "by_model": {"gpt-4": {"cost": 8.0, "calls": 8}, "claude": {"cost": 2.5, "calls": 4}},
        "by_day": [{"date": "2026-08-25", "cost": 10.5, "calls": 12}],
    }
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_cost_overview", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_cost_overview(request)
    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert "level" in resp.text
    assert "model" in resp.text
    assert "day" in resp.text


async def test_experiments_endpoint():
    from src.father.routes.outcomes import handle_outcomes_experiments

    request = make_mocked_request(
        method="GET", path="/api/experiments",
        headers=_csv_app_headers(), app=_route_app(),
    )
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_experiment_context", new=AsyncMock(return_value=[])),
    ):
        resp = await handle_outcomes_experiments(request)
    assert resp.status == 200
    assert json.loads(resp.body) == {"experiments": []}


async def test_cost_summary_endpoint():
    from src.father.routes.outcomes import handle_bot_cost_summary

    request = make_mocked_request(
        method="GET", path="/api/outcomes/BOT-123/cost-summary?days=30",
        headers=_csv_app_headers(), match_info={"bot_id": "BOT-123"},
        app=_route_app(),
    )
    payload = [
        {"window_days": 7, "outcome_status": "improved", "avg_cost": 1.5, "total_cost": 3.0, "tokens": 45, "call_count": 2},
        {"window_days": 30, "outcome_status": "improved", "avg_cost": 1.5, "total_cost": 3.0, "tokens": 45, "call_count": 2},
    ]
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_cost_summary", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_bot_cost_summary(request)
    assert resp.status == 200
    assert json.loads(resp.body) == payload


async def test_cost_summary_csv():
    from src.father.routes.outcomes import handle_bot_cost_summary

    request = make_mocked_request(
        method="GET", path="/api/outcomes/BOT-123/cost-summary?days=30&format=csv",
        headers=_csv_app_headers(), match_info={"bot_id": "BOT-123"},
        app=_route_app(),
    )
    payload = [
        {"window_days": 7, "outcome_status": "improved", "avg_cost": 1.5, "total_cost": 3.0, "tokens": 45, "call_count": 2},
    ]
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_cost_summary", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_bot_cost_summary(request)
    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert "window_days" in resp.text
    assert "outcome_status" in resp.text
    assert "avg_cost" in resp.text


async def test_cost_tracker_log_call_persists_bot_id():
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.crews.godfather.cost_tracker import CostTracker
    from src.models.father import AiCostLog

    db_cfg = MagicMock()
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        await tracker.log_call(
            agent_role="strategist",
            model="gpt-test",
            input_tokens=10,
            output_tokens=5,
            cost=0.001,
            duration_ms=0,
            bot_id="BOT-123",
        )

    session.add.assert_called_once()
    added_record = session.add.call_args[0][0]
    assert isinstance(added_record, AiCostLog)
    assert added_record.bot_id == "BOT-123"
    assert added_record.agent_role == "strategist"
    assert added_record.model == "gpt-test"
    session.commit.assert_awaited_once()
