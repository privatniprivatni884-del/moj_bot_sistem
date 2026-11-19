from __future__ import annotations

from aiohttp import web

from src.father.observability.metrics import generate_latest_text, metric_enabled  # noqa: E501

routes = web.RouteTableDef()

from . import (  # noqa: E402 — needed after routes for analytics circular import
    abtest_api,  # noqa: F401
    analytics,  # noqa: F401
    botops_dashboard,  # noqa: F401
    bots,  # noqa: F401
    client_assist,  # noqa: F401
    client_metrics,  # noqa: F401
    cohort_api,  # noqa: F401
    cost_dashboard,  # noqa: F401
    cron_cross_bot,  # noqa: F401
    cron_proactive_kb,  # noqa: F401
    cross_template_api,  # noqa: F401
    crossbot,  # noqa: F401
    events,  # noqa: F401
    experiment,  # noqa: F401
    fallback,  # noqa: F401
    feature_requests,  # noqa: F401
    forwarder,  # noqa: F401
    health,  # noqa: F401
    human_tasks,  # noqa: F401
    kb_review,  # noqa: F401
    optimizer,  # noqa: F401
    outcomes,  # noqa: F401
    publisher,  # noqa: F401
    visit_metrics,  # noqa: F401
)


def setup_routes(app):
    # Register all routes defined on the shared RouteTableDef
    app.router.add_routes(routes)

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

    if metric_enabled():
        async def metrics_handler(request: web.Request) -> web.Response:
            return web.Response(body=generate_latest_text(), content_type="text/plain; version=0.0.4", charset="utf-8")
        app.router.add_get("/metrics", metrics_handler)

    # Cohort API routes
    from .cohort_api import (
        assign_user_to_cohort,
        create_cohort_definition,
        get_cohort_health,
        get_experiment_results_by_cohort,
        list_cohort_definitions,
        trigger_manual_reeval,
        update_cohort_definition,
    )
    app.router.add_post("/abtest/cohorts/definitions", create_cohort_definition)
    app.router.add_get("/abtest/cohorts/definitions", list_cohort_definitions)
    app.router.add_put("/abtest/cohorts/definitions/{name}", update_cohort_definition)
    app.router.add_post("/abtest/cohorts/assign", assign_user_to_cohort)
    app.router.add_get("/abtest/cohorts/health", get_cohort_health)
    app.router.add_get("/abtest/experiments/{id}/results/by-cohort", get_experiment_results_by_cohort)
    app.router.add_post("/abtest/cohorts/reeval/{user_id}", trigger_manual_reeval)

    # Cross-template experiment API (SI-5 v2-4)
    app.router.add_get("/abtest/experiments/{id}/results/cross-template", cross_template_api.cross_template_results_handler)
    app.router.add_get("/abtest/experiments/{id}/bridges", cross_template_api.list_experiment_bridges_handler)
    app.router.add_post("/abtest/experiments/{id}/bridges/{bridge_id}/promote", cross_template_api.promote_bridge_handler)
    app.router.add_post("/abtest/experiments/{id}/bridges/{bridge_id}/retract", cross_template_api.retract_handler)
    app.router.add_get("/abtest/experiments/{id}/bridges/{bridge_id}/capacity", cross_template_api.bridge_capacity_handler)
    app.router.add_post("/abtest/bridges/{bridge_id}/guardrails/check", cross_template_api.bridge_guardrails_check_handler)
    app.router.add_get("/abtest/experiments/{id}/capabilities", cross_template_api.capabilities_handler)

    # Cross-bot experiment API (SI-5 v2-4 §6.2)
    app.router.add_get("/abtest/cross-bot/experiments", cross_template_api.list_cross_bot_experiments_handler)
    app.router.add_post("/abtest/cross-bot/experiments", cross_template_api.create_cross_bot_experiment_handler)
    app.router.add_get("/abtest/cross-bot/experiments/{id}/entries", cross_template_api.cross_bot_entries_handler)
    app.router.add_get("/abtest/cross-bot/experiments/{id}/propagation", cross_template_api.cross_bot_propagation_handler)

    # Experiment routes
    app.router.add_post("/api/experiments", experiment.create_experiment_handler)
    app.router.add_post("/api/experiments/{exp_id}/start", experiment.start_experiment_handler)
    app.router.add_post("/api/experiments/{exp_id}/pause", experiment.pause_experiment_handler)
    app.router.add_post("/api/experiments/{exp_id}/resume", experiment.resume_experiment_handler)
    app.router.add_post("/api/experiments/{exp_id}/conclude", experiment.conclude_experiment_handler)
    app.router.add_get("/api/experiments/{exp_id}", experiment.get_experiment_handler)
    app.router.add_get("/api/experiments", experiment.list_experiments_handler)
    app.router.add_post("/api/experiments/validate-config", experiment.validate_bandit_config_handler)

    # Optimizer routes
    app.router.add_get("/optimizer/status", optimizer.optimizer_status_handler)
    app.router.add_post("/optimizer/override", optimizer.optimizer_override_handler)
    app.router.add_get("/optimizer/proposals", optimizer.optimizer_proposals_handler)
    app.router.add_post("/optimizer/proposals/{proposal_id}/approve", optimizer.optimizer_proposals_approve_handler)
    app.router.add_post("/optimizer/proposals/{proposal_id}/reject", optimizer.optimizer_proposals_reject_handler)
    app.router.add_post("/optimizer/rollback/{variant_id}", optimizer.optimizer_rollback_handler)
    app.router.add_get("/optimizer/rollback/history", optimizer.optimizer_rollback_history_handler)
    app.router.add_get("/optimizer/metrics", optimizer.optimizer_metrics_handler)
    app.router.add_get("/optimizer/roi", optimizer.optimizer_roi_handler)
    app.router.add_post("/optimizer/evaluate", optimizer.optimizer_evaluate_handler)
    app.router.add_post("/optimizer/evaluate/batch", optimizer.optimizer_evaluate_batch_handler)
    app.router.add_post(
        "/optimizer/proposals/{proposal_id}/force-approve",
        optimizer.optimizer_force_approve_handler,
    )
    app.router.add_post(
        "/optimizer/force-approve/rollback/{variant_id}",
        optimizer.optimizer_force_approve_rollback_handler,
    )

    # Golden Set Metadata routes (v1-17)
    app.router.add_get("/optimizer/golden-sets", optimizer.golden_sets_list_handler)
    app.router.add_post("/optimizer/golden-sets", optimizer.golden_sets_create_handler)
    app.router.add_get("/optimizer/golden-sets/{name}/versions", optimizer.golden_set_versions_handler)
    app.router.add_get("/optimizer/golden-sets/{name}/versions/{version}", optimizer.golden_set_version_handler)
    app.router.add_put("/optimizer/golden-sets/{name}/versions/{version}", optimizer.golden_set_update_handler)
    app.router.add_post("/optimizer/golden-sets/{name}/versions/{version}/deprecate", optimizer.golden_set_deprecate_handler)

    # Model Catalog routes (SI-6/7-v1-4 Phase 2)
    app.router.add_get("/optimizer/models", optimizer.optimizer_models_list_handler)
    app.router.add_post("/optimizer/models/sync", optimizer.optimizer_models_sync_handler)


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


async def cron_kb_review_expiry(app: web.Application) -> web.Response:
    """Cron endpoint to expire stale review items (daily 06:00)."""
    db_cfg = app["db_cfg"]
    try:
        from src.father.selfimprove.proactive_kb import expire_old_reviews
        expired = await expire_old_reviews(db_cfg)
        return web.json_response({"status": "ok", "expired": expired})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cron_bandit_persist(app: web.Application) -> web.Response:
    """Cron endpoint for persisting bandit state (every 5 min)."""
    try:
        from src.father.selfimprove.bandit_scheduler import cron_bandit_persist
        await cron_bandit_persist(app)
        return web.json_response({"status": "ok"})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cron_bandit_cleanup(app: web.Application) -> web.Response:
    """Cron endpoint for cleaning up old bandit allocation logs (daily 03:00)."""
    try:
        from src.father.selfimprove.bandit_scheduler import cron_bandit_cleanup
        await cron_bandit_cleanup(app)
        return web.json_response({"status": "ok"})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cron_cohort_reeval(app: web.Application) -> web.Response:
    """Cron endpoint for cohort re-evaluation (daily 03:30)."""
    try:
        from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval as _cron
        await _cron(app)
        return web.json_response({"status": "ok"})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cron_cohort_health(app: web.Application) -> web.Response:
    """Cron endpoint for cohort health metrics (daily 04:30)."""
    try:
        from src.father.selfimprove.cohort_scheduler import cron_cohort_health as _cron
        await _cron(app)
        return web.json_response({"status": "ok"})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
