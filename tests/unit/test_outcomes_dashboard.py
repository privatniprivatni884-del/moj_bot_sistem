from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import make_mocked_request


def _app() -> dict:
    return {"db_cfg": MagicMock()}


async def test_outcomes_overview_partial_renders():
    from src.godfather.routes.outcomes_dashboard import handle_outcomes_overview

    request = make_mocked_request(
        method="GET",
        path="/dashboard/outcomes/bot-a/overview",
        headers={},
        match_info={"bot_id": "bot-a"},
        app=_app(),
    )
    summary = {"total_decisions": 10, "measured": 8, "improved": 5, "no_change": 2, "worsened": 1, "insufficient_data": 2}

    captured = {}

    def fake_render(name, req, ctx, **kwargs):
        captured["name"] = name
        captured["ctx"] = ctx
        return web.Response(text=f"RENDERED:{name}:{ctx['bot_id']}")

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=fake_render),
        patch("aiohttp_jinja2.render_template_async", new=fake_render),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_summary", new=AsyncMock(return_value=summary)),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_by_gap_type", new=AsyncMock(return_value={})),
        patch("src.godfather.routes.outcomes_dashboard.get_outcome_measurements", new=AsyncMock(return_value=[])),
    ):
        resp = await handle_outcomes_overview(request)
    assert resp.status == 200
    assert "outcomes_overview_partial.html" in resp.text
    assert captured["ctx"]["bot_id"] == "bot-a"
