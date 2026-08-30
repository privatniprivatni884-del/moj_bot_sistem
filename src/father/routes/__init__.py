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
    events,  # noqa: F401
    fallback,  # noqa: F401
    feature_requests,  # noqa: F401
    forwarder,  # noqa: F401
    health,  # noqa: F401
    outcomes,  # noqa: F401
    publisher,  # noqa: F401
    visit_metrics,  # noqa: F401
)


def setup_routes(app):
    app.router.add_post("/cron/proactive-kb", cron_proactive_kb.cron_proactive_kb)
    app.router.add_post("/cron/cross-bot", cron_cross_bot.cron_cross_bot)
    app.router.add_post("/cron/abtest", abtest_api.abtest_cron)
