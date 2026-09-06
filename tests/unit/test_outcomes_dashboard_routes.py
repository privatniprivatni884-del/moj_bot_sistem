from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import make_mocked_request

_captured = {}


def _app() -> dict:
    return {"db_cfg": MagicMock()}


async def _fake_render_async(name, req, ctx, **kwargs):
    _captured["name"] = name
    _captured["ctx"] = ctx
    return web.Response(text=f"RENDERED:{name}")


def _fake_render_sync(name, req, ctx, **kwargs):
    _captured["name"] = name
    _captured["ctx"] = ctx
    return web.Response(text=f"RENDERED:{name}")


def _request(method: str, path: str, match_info: dict | None = None, query: str = "") -> web.Request:
    full_path = path
    if query:
        full_path += f"?{query}"
    app = _app()
    return make_mocked_request(
        method=method,
        path=full_path,
        headers={},
        match_info=match_info or {"bot_id": "bot-a"},
        app=app,
    )


async def _invoke(handler_name: str, request: web.Request, **metric_values) -> tuple[web.Response, dict]:
    import src.godfather.routes.outcomes_dashboard as mod

    handler = getattr(mod, handler_name)
    _captured.clear()
    mocks = {fqn: AsyncMock(return_value=value) for fqn, value in metric_values.items()}
    with ExitStack() as stack:
        stack.enter_context(patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}))
        stack.enter_context(patch("src.godfather.auth.verify_session_cookie", return_value=True))
        stack.enter_context(patch("aiohttp_jinja2.render_template", new=_fake_render_sync))
        stack.enter_context(patch("aiohttp_jinja2.render_template_async", new=_fake_render_async))
        for fqn, mock in mocks.items():
            stack.enter_context(patch(fqn, new=mock))
        response = await handler(request)
    return response, mocks


async def test_outcomes_bandit_renders():

    request = _request("GET", "/dashboard/outcomes/bot-a/bandit", query="exp_id=1")
    data = {"variants": [{"variant_id": 1, "name": "A", "allocations": []}]}

    resp, mocks = await _invoke(
        "handle_outcomes_bandit",
        request,
        **{"src.godfather.routes.outcomes_dashboard.get_bandit_visualization": data},
    )
    assert resp.status == 200
    assert "bandit_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"
    assert _captured["ctx"]["data"] == data
    mocks["src.godfather.routes.outcomes_dashboard.get_bandit_visualization"].assert_awaited_once_with("bot-a", 1, request.app["db_cfg"])


async def test_outcomes_sequential_renders():

    request = _request("GET", "/dashboard/outcomes/bot-a/sequential", query="exp_id=2")
    data = {"looks": [{"look": 1, "p_value": 0.05}]}

    resp, mocks = await _invoke(
        "handle_outcomes_sequential",
        request,
        **{"src.godfather.routes.outcomes_dashboard.get_sequential_visualization": data},
    )
    assert resp.status == 200
    assert "sequential_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"
    assert _captured["ctx"]["data"] == data
    mocks["src.godfather.routes.outcomes_dashboard.get_sequential_visualization"].assert_awaited_once_with("bot-a", 2, request.app["db_cfg"])


async def test_outcomes_guardrails_renders():

    request = _request("GET", "/dashboard/outcomes/bot-a/guardrails", query="exp_id=3")
    data = {"events": [{"timestamp": "2026-01-01", "guardrail": "cost", "triggered": True}]}

    resp, mocks = await _invoke(
        "handle_outcomes_guardrails",
        request,
        **{"src.godfather.routes.outcomes_dashboard.get_guardrail_history": data},
    )
    assert resp.status == 200
    assert "guardrails_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"
    assert _captured["ctx"]["data"] == data
    mocks["src.godfather.routes.outcomes_dashboard.get_guardrail_history"].assert_awaited_once_with("bot-a", 3, request.app["db_cfg"])


async def test_outcomes_cross_template_renders():

    request = _request("GET", "/dashboard/outcomes/bot-a/cross-template", query="exp_id=4")
    data = {"results": [{"template": "t1", "score": 0.8}]}

    resp, mocks = await _invoke(
        "handle_outcomes_cross_template",
        request,
        **{"src.godfather.routes.outcomes_dashboard.get_cross_template_results": data},
    )
    assert resp.status == 200
    assert "cross_template_partial.html" in resp.text
    assert _captured["ctx"]["bot_id"] == "bot-a"
    assert _captured["ctx"]["data"] == data
    mocks["src.godfather.routes.outcomes_dashboard.get_cross_template_results"].assert_awaited_once_with("bot-a", 4, request.app["db_cfg"])


async def test_create_experiment_form_renders():
    from src.godfather.routes.outcomes_dashboard import handle_create_experiment_form

    request = _request("GET", "/dashboard/outcomes/bot-a/create")

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=_fake_render_sync),
        patch("aiohttp_jinja2.render_template_async", new=_fake_render_async),
    ):
        resp = await handle_create_experiment_form(request)

    assert resp.status == 200
    assert "create_partial.html" in resp.text
    assert _captured["ctx"] == {}


async def test_create_experiment_post_success():
    from src.godfather.routes.outcomes_dashboard import handle_create_experiment

    request = _request("POST", "/dashboard/experiments/create")
    mock_post = AsyncMock(return_value={
        "name": "test-exp",
        "template": "t1",
        "variant_type": "bandit",
        "description": "Test experiment",
    })
    mock_create = AsyncMock(return_value=MagicMock(id=1))

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=_fake_render_sync),
        patch("aiohttp_jinja2.render_template_async", new=_fake_render_async),
        patch.object(request, "post", mock_post),
        patch("src.godfather.routes.outcomes_dashboard.create_experiment_web", mock_create),
    ):
        resp = await handle_create_experiment(request)

    assert resp.status == 200
    mock_create.assert_awaited_once()
    call_args = mock_create.call_args
    assert call_args[0][0] == request.app["db_cfg"]
    assert call_args[0][1]["name"] == "test-exp"
    assert call_args[0][2] == "web_user"
    assert "create_partial.html" in resp.text


async def test_create_experiment_post_missing_fields():
    from src.godfather.routes.outcomes_dashboard import handle_create_experiment

    request = _request("POST", "/dashboard/experiments/create")
    mock_post = AsyncMock(return_value={
        "name": "test-exp",
    })

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=_fake_render_sync),
        patch("aiohttp_jinja2.render_template_async", new=_fake_render_async),
        patch.object(request, "post", mock_post),
        patch("src.godfather.routes.outcomes_dashboard.create_experiment_web", AsyncMock()),
    ):
        resp = await handle_create_experiment(request)

    assert resp.status == 200
    assert "create_partial.html" in resp.text
    assert "error" in _captured["ctx"]


async def test_start_experiment():
    from src.godfather.routes.outcomes_dashboard import handle_start_experiment

    request = _request("POST", "/dashboard/experiments/1/start", match_info={"id": "1"})
    mock_start = AsyncMock(return_value=MagicMock(id=1))

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.start_experiment_web", mock_start),
    ):
        resp = await handle_start_experiment(request)

    assert resp.status == 200
    assert resp.content_type == "application/json"
    import json
    body = json.loads(resp.body)
    assert body == {"ok": True}
    mock_start.assert_awaited_once_with(request.app["db_cfg"], 1, "web_user")


async def test_pause_experiment():
    from src.godfather.routes.outcomes_dashboard import handle_pause_experiment

    request = _request("POST", "/dashboard/experiments/2/pause", match_info={"id": "2"})
    mock_pause = AsyncMock(return_value=MagicMock(id=2))

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.pause_experiment_web", mock_pause),
    ):
        resp = await handle_pause_experiment(request)

    assert resp.status == 200
    assert resp.content_type == "application/json"
    import json
    body = json.loads(resp.body)
    assert body == {"ok": True}
    mock_pause.assert_awaited_once_with(request.app["db_cfg"], 2, "web_user")


async def test_conclude_experiment():
    from src.godfather.routes.outcomes_dashboard import handle_conclude_experiment

    request = _request("POST", "/dashboard/experiments/3/conclude", match_info={"id": "3"})
    mock_post = AsyncMock(return_value={"winner_variant_id": "2"})
    mock_conclude = AsyncMock(return_value=MagicMock(id=3))

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch.object(request, "post", mock_post),
        patch("src.godfather.routes.outcomes_dashboard.conclude_experiment_web", mock_conclude),
    ):
        resp = await handle_conclude_experiment(request)

    assert resp.status == 200
    assert resp.content_type == "application/json"
    import json
    body = json.loads(resp.body)
    assert body == {"ok": True}
    mock_conclude.assert_awaited_once_with(request.app["db_cfg"], 3, 2, "web_user")


async def test_export_experiments_csv():
    from src.godfather.routes.outcomes_dashboard import handle_export

    request = _request("GET", "/dashboard/outcomes/bot-a/export/experiments", match_info={"bot_id": "bot-a", "etype": "experiments"})
    csv_data = "id,name,template,status,variant_type,created_at,concluded_at\n1,test,t1,active,bandit,2026-01-01,\n"
    mock_export = AsyncMock(return_value=csv_data)

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.export_experiments_csv", mock_export),
    ):
        resp = await handle_export(request)

    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert 'attachment; filename="experiments_bot-a.csv"' in resp.headers.get("Content-Disposition", "")
    assert csv_data in resp.text
    mock_export.assert_awaited_once_with("bot-a", request.app["db_cfg"])


async def test_export_bandit_csv():
    from src.godfather.routes.outcomes_dashboard import handle_export

    request = _request("GET", "/dashboard/outcomes/bot-a/export/bandit", match_info={"bot_id": "bot-a", "etype": "bandit"}, query="exp_id=1")
    csv_data = "experiment_id,variant_id,variant_name,date,probability,alpha,beta,method\n1,1,A,2026-01-01,0.5,1,1,thompson\n"
    mock_export = AsyncMock(return_value=csv_data)

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.export_bandit_csv", mock_export),
    ):
        resp = await handle_export(request)

    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert 'attachment; filename="bandit_bot-a_exp1.csv"' in resp.headers.get("Content-Disposition", "")
    assert csv_data in resp.text
    mock_export.assert_awaited_once_with(1, request.app["db_cfg"])


async def test_export_sequential_csv():
    from src.godfather.routes.outcomes_dashboard import handle_export

    request = _request("GET", "/dashboard/outcomes/bot-a/export/sequential", match_info={"bot_id": "bot-a", "etype": "sequential"}, query="exp_id=2")
    csv_data = "experiment_id,look,date,variant_id,variant_name,p_value,upper_bound,lower_bound,stopped,method,alpha_spent,window_days\n2,1,2026-01-01,1,A,0.05,0.1,0.01,False,obf,0.025,7\n"
    mock_export = AsyncMock(return_value=csv_data)

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.export_sequential_csv", mock_export),
    ):
        resp = await handle_export(request)

    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert 'attachment; filename="sequential_bot-a_exp2.csv"' in resp.headers.get("Content-Disposition", "")
    assert csv_data in resp.text
    mock_export.assert_awaited_once_with(2, request.app["db_cfg"])


async def test_export_guardrails_csv():
    from src.godfather.routes.outcomes_dashboard import handle_export

    request = _request("GET", "/dashboard/outcomes/bot-a/export/guardrails", match_info={"bot_id": "bot-a", "etype": "guardrails"}, query="exp_id=3")
    csv_data = "experiment_id,timestamp,guardrail,triggered,value,threshold,note\n3,2026-01-01,cost,True,100,50,warning\n"
    mock_export = AsyncMock(return_value=csv_data)

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("src.godfather.routes.outcomes_dashboard.export_guardrails_csv", mock_export),
    ):
        resp = await handle_export(request)

    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert 'attachment; filename="guardrails_bot-a_exp3.csv"' in resp.headers.get("Content-Disposition", "")
    assert csv_data in resp.text
    mock_export.assert_awaited_once_with(3, request.app["db_cfg"])


async def test_export_invalid_etype_returns_400():
    from aiohttp import web

    from src.godfather.routes.outcomes_dashboard import handle_export

    request = _request("GET", "/dashboard/outcomes/bot-a/export/invalid", match_info={"bot_id": "bot-a", "etype": "invalid"})

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
    ):
        try:
            await handle_export(request)
        except web.HTTPBadRequest as e:
            assert e.status == 400
            return
    assert False, "Expected HTTPBadRequest to be raised"


def test_new_routes_registered():
    from src.godfather.routes import routes

    registered = {(rd.method, rd.path) for rd in routes}
    assert ("GET", "/dashboard/outcomes/{bot_id}/bandit") in registered
    assert ("GET", "/dashboard/outcomes/{bot_id}/sequential") in registered
    assert ("GET", "/dashboard/outcomes/{bot_id}/guardrails") in registered
    assert ("GET", "/dashboard/outcomes/{bot_id}/cross-template") in registered
    assert ("GET", "/dashboard/outcomes/{bot_id}/create") in registered
    assert ("POST", "/dashboard/experiments/create") in registered
    assert ("POST", "/dashboard/experiments/{id}/start") in registered
    assert ("POST", "/dashboard/experiments/{id}/pause") in registered
    assert ("POST", "/dashboard/experiments/{id}/conclude") in registered
    assert ("GET", "/dashboard/outcomes/{bot_id}/export/{etype}") in registered
