from __future__ import annotations

from aiohttp import web

routes = web.RouteTableDef()

from . import (  # noqa: E402 — needed after routes for analytics circular import
    abtest_api,  # noqa: F401
    analytics,  # noqa: F401
    bots,  # noqa: F401
    client_metrics,  # noqa: F401
    cron_cross_bot,  # noqa: F401
    cron_proactive_kb,  # noqa: F401
    crossbot,  # noqa: F401
    events,  # noqa: F401
    fallback,  # noqa: F401
    feature_requests,  # noqa: F401
    forwarder,  # noqa: F401
    health,  # noqa: F401
    kb_review,  # noqa: F401
    outcomes,  # noqa: F401
    publisher,  # noqa: F401
    visit_metrics,  # noqa: F401
)


def setup_routes(app):
    app.router.add_post("/cron/proactive-kb", cron_proactive_kb.cron_proactive_kb)
    app.router.add_post("/cron/cross-bot", cron_cross_bot.cron_cross_bot)
    app.router.add_post("/cron/abtest", abtest_api.abtest_cron)
    app.router.add_post("/cron/kb-staleness", cron_kb_staleness)
    app.router.add_post("/cron/kb-digest", cron_kb_digest)


async def cron_kb_staleness(app: web.Application) -> web.Response:
    """Cron endpoint for KB staleness check (monthly)."""
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.kb_staleness import kb_staleness_check
        result = await kb_staleness_check(db_cfg)
        return web.json_response({"status": "ok", "result": result})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cron_kb_digest(app: web.Application) -> web.Response:
    """Cron endpoint for daily KB digest (daily 06:00)."""
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.kb_review import build_digest
        digest = await build_digest(db_cfg)
        return web.json_response({"status": "ok", "digest": digest})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
