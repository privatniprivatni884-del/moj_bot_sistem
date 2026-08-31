from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import make_mocked_request

_captured = {}


def _app() -> dict:
    return {"db_cfg": MagicMock()}


def _fake_render(name, req, ctx, **kwargs):
    _captured["name"] = name
    _captured["ctx"] = ctx
    return web.Response(text=f"RENDERED:{name}")


def _request(path: str) -> web.Request:
    return make_mocked_request(
        method="GET",
        path=path,
        headers={},
        match_info={"bot_id": "bot-a"},
        app=_app(),
    )


async def _invoke(handler_name: str, path: str, **metric_values) -> tuple[web.Response, dict]:
    import src.godfather.routes.outcomes_dashboard as mod

    handler = getattr(mod, handler_name)
    _captured.clear()
    request = _request(path)
    mocks = {fqn: AsyncMock(return_value=value) for fqn, value in metric_values.items()}
    with ExitStack() as stack:
        stack.enter_context(patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}))
        stack.enter_context(patch("src.godfather.auth.verify_session_cookie", return_value=True))
        stack.enter_context(patch("aiohttp_jinja2.render_template", new=_fake_render))
        stack.enter_context(patch("aiohttp_jinja2.render_template_async", new=_fake_render))
        for fqn, mock in mocks.items():
            stack.enter_context(patch(fqn, new=mock))
        response = await handler(request)
    return response, mocks


async def test_outcomes_overview_partial_renders():
    from src.godfather.routes.outcomes_dashboard import handle_outcomes_overview

    request = _request("/dashboard/outcomes/bot-a/overview")
    summary = {"total_decisions": 10, "measured": 8, "improved": 5, "no_change": 2, "worsened": 1, "insufficient_data": 2}

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=_fake_render),
        patch("aiohttp_jinja2.render_template_async", new=_fake_render),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_summary", new=AsyncMock(return_value=summary)),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_by_gap_type", new=AsyncMock(return_value={})),
        patch("src.godfather.routes.outcomes_dashboard.get_outcome_measurements", new=AsyncMock(return_value=[])),
    ):
        resp = await handle_outcomes_overview(request)
    assert resp.status == 200
    assert "outcomes_overview_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"


async def test_outcomes_trending_renders():
    data = {"series": [{"date": "2026-01-01", "score": 0.8}]}
    resp, mocks = await _invoke(
        "handle_outcomes_trending",
        "/dashboard/outcomes/bot-a/trending?days=7",
        **{"src.godfather.routes.outcomes_dashboard.get_outcomes_trending": data},
    )
    assert resp.status == 200
    assert "outcomes_trending_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"
    assert _captured["ctx"]["days"] == 7
    assert _captured["ctx"]["data"] == data
    mocks["src.godfather.routes.outcomes_dashboard.get_outcomes_trending"].assert_awaited_once_with("bot-a", days=7)


async def test_outcomes_trending_invalid_days_defaults_to_30():
    data = {"series": []}
    resp, mocks = await _invoke(
        "handle_outcomes_trending",
        "/dashboard/outcomes/bot-a/trending?days=not-an-int",
        **{"src.godfather.routes.outcomes_dashboard.get_outcomes_trending": data},
    )
    assert resp.status == 200
    assert "outcomes_trending_partial.html" in resp.text
    assert _captured["ctx"]["days"] == 30
    mocks["src.godfather.routes.outcomes_dashboard.get_outcomes_trending"].assert_awaited_once_with("bot-a", days=30)


async def test_outcomes_cost_renders():
    cost = {"total_cost": 12.5, "by_bot": {}}
    resp, _ = await _invoke(
        "handle_outcomes_cost",
        "/dashboard/outcomes/bot-a/cost",
        **{"src.godfather.routes.outcomes_dashboard.get_cost_overview": cost},
    )
    assert resp.status == 200
    assert "outcomes_cost_partial.html" in resp.text
    assert _captured["ctx"]["days"] == 30
    assert _captured["ctx"]["cost"] == cost


async def test_outcomes_experiments_renders():
    experiments = [{"id": 1, "name": "ab-test"}]
    resp, _ = await _invoke(
        "handle_outcomes_experiments",
        "/dashboard/outcomes/bot-a/experiments",
        **{"src.godfather.routes.outcomes_dashboard.get_experiment_context": experiments},
    )
    assert resp.status == 200
    assert "outcomes_experiments_partial.html" in resp.text
    assert _captured["ctx"]["window_days"] == 7
    assert _captured["ctx"]["experiments"] == experiments


async def test_outcomes_dashboard_shell_renders():
    resp, _ = await _invoke("handle_outcomes_dashboard", "/dashboard/outcomes/bot-a")
    assert resp.status == 200
    assert _captured["name"] == "outcomes_dashboard.html"
    assert _captured["ctx"] == {"bot_id": "bot-a"}
