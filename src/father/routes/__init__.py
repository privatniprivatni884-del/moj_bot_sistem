"""Father routes package — centralized route registration.

Each submodule exposes a `register_routes(app)` function.
Call `register_all_routes(app)` to register all routes at once.
"""

from __future__ import annotations

from aiohttp import web

from src.father.observability.metrics import generate_latest_text, metric_enabled

# Shared route table for backward compatibility
routes = web.RouteTableDef()


def register_all_routes(app: web.Application) -> None:
    """Register all Father routes on the given application."""
    # Import and register each module's routes
    from . import (
        abtest_api,
        abtest_common,
        abtest_power_api,
        analytics,
        botops_dashboard,
        bots,
        client_assist,
        client_metrics,
        cohort_api,
        cost_dashboard,
        cron_cross_bot,
        cron_proactive_kb,
        cross_template_api,
        crossbot,
        events,
        experiment,
        fallback,
        fallback_helpers,
        feature_requests,
        forwarder,
        health,
        human_tasks,
        kb_review,
        optimizer,
        outcomes,
        publisher,
        visit_metrics,
    )

    # Register all module routes
    abtest_api.register_routes(app)
    abtest_common.register_routes(app)
    abtest_power_api.register_routes(app)
    analytics.register_routes(app)
    botops_dashboard.register_routes(app)
    bots.register_routes(app)
    client_assist.register_routes(app)
    client_metrics.register_routes(app)
    cohort_api.register_routes(app)
    cost_dashboard.register_routes(app)
    cron_cross_bot.register_routes(app)
    cron_proactive_kb.register_routes(app)
    cross_template_api.register_routes(app)
    crossbot.register_routes(app)
    events.register_routes(app)
    experiment.register_routes(app)
    fallback.register_routes(app)
    fallback_helpers.register_routes(app)
    feature_requests.register_routes(app)
    forwarder.register_routes(app)
    health.register_routes(app)
    human_tasks.register_routes(app)
    kb_review.register_routes(app)
    optimizer.register_routes(app)
    outcomes.register_routes(app)
    publisher.register_routes(app)
    visit_metrics.register_routes(app)

    # Legacy cron endpoints (defined inline here)
    from src.father.selfimprove.bandit_scheduler import cron_bandit_cleanup as _cron_bandit_cleanup
    from src.father.selfimprove.bandit_scheduler import cron_bandit_persist as _cron_bandit_persist
    from src.father.selfimprove.cohort_scheduler import cron_cohort_health as _cron_cohort_health
    from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval as _cron_cohort_reeval
    from src.father.selfimprove.kb_review import build_digest
    from src.father.selfimprove.kb_staleness import kb_staleness_check
    from src.father.selfimprove.proactive_kb import expire_old_reviews

    async def cron_kb_staleness(app: web.Application) -> web.Response:
        db_cfg = app["db_cfg"]
        try:
            result = await kb_staleness_check(db_cfg)
            return web.json_response({"status": "ok", "result": result})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_kb_digest(app: web.Application) -> web.Response:
        db_cfg = app["db_cfg"]
        try:
            digest = await build_digest(db_cfg)
            return web.json_response({"status": "ok", "digest": digest})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_kb_review_expiry(app: web.Application) -> web.Response:
        db_cfg = app["db_cfg"]
        try:
            expired = await expire_old_reviews(db_cfg)
            return web.json_response({"status": "ok", "expired": expired})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_bandit_persist(app: web.Application) -> web.Response:
        try:
            await _cron_bandit_persist(app)
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_bandit_cleanup(app: web.Application) -> web.Response:
        try:
            await _cron_bandit_cleanup(app)
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_cohort_reeval(app: web.Application) -> web.Response:
        try:
            await _cron_cohort_reeval(app)
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    async def cron_cohort_health(app: web.Application) -> web.Response:
        try:
            await _cron_cohort_health(app)
            return web.json_response({"status": "ok"})
        except Exception as e:
            return web.json_response({"status": "error", "error": str(e)}, status=500)

    app.router.add_post("/cron/proactive-kb", cron_proactive_kb.cron_proactive_kb)
    app.router.add_post("/cron/cross-bot", cron_cross_bot.cron_cross_bot)
    app.router.add_post("/cron/abtest", abtest_api.abtest_cron)
    app.router.add_post("/cron/kb-staleness", cron_kb_staleness)
    app.router.add_post("/cron/kb-digest", cron_kb_digest)
    app.router.add_post("/cron/kb-review-expiry", cron_kb_review_expiry)
    app.router.add_post("/cron/bandit-persist", cron_bandit_persist)
    app.router.add_post("/cron/bandit-cleanup", cron_bandit_cleanup)
    app.router.add_post("/cron/cohort-reeval", cron_cohort_reeval)
    app.router.add_post("/cron/cohort-health", cron_cohort_health)

    # Metrics endpoint
    if metric_enabled():
        async def metrics_handler(request: web.Request) -> web.Response:
            return web.Response(body=generate_latest_text(), content_type="text/plain; version=0.0.4", charset="utf-8")
        app.router.add_get("/metrics", metrics_handler)


def setup_routes(app: web.Application) -> None:
    """Legacy alias for register_all_routes."""
    register_all_routes(app)
