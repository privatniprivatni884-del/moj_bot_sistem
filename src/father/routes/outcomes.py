from __future__ import annotations

import logging

from aiohttp import web
from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.father.selfimprove.metrics import (
    get_cost_overview,
    get_cost_summary,
    get_experiment_context,
    get_outcome_measurements,
    get_outcomes_by_gap_type,
    get_outcomes_summary,
    get_outcomes_trending,
    get_recent_outcomes,
)
from src.models.father import OutcomeMeasurement

logger = logging.getLogger(__name__)


def _db_cfg_or_500(request: web.Request) -> tuple[dict | None, web.Response | None]:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return None, web.json_response({"error": "database not configured"}, status=500)
    return db_cfg, None


@routes.get("/api/outcomes/{bot_id}")
@require_auth
async def handle_outcomes_summary(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        summary = await get_outcomes_summary(bot_id, db_cfg)
        by_gap = await get_outcomes_by_gap_type(bot_id, db_cfg)
        recent = await get_recent_outcomes(bot_id, days=30, db_cfg=db_cfg)
        return web.json_response(
            {
                "bot_id": bot_id,
                "summary": summary,
                "by_gap_type": by_gap,
                "recent_measurements": recent[:20],
            }
        )
    except Exception:
        logger.exception("Failed to get outcomes for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/outcomes/{bot_id}/decisions/{decision_id}")
@require_auth
async def handle_decision_measurements(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    decision_id = int(request.match_info["decision_id"])
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            q = (
                select(OutcomeMeasurement)
                .where(OutcomeMeasurement.decision_id == decision_id)
                .order_by(OutcomeMeasurement.measurement_window_days)
            )
            result = await session.execute(q)
            measurements = result.scalars().all()
            return web.json_response(
                {
                    "decision_id": decision_id,
                    "bot_id": bot_id,
                    "measurements": [
                        {
                            "window_days": m.measurement_window_days,
                            "metric_type": m.metric_type,
                            "metric_value": m.metric_value,
                            "status": m.outcome_status,
                            "p_value": m.p_value,
                        }
                        for m in measurements
                    ],
                }
            )
    except Exception:
        logger.exception("Failed to get measurements for decision %d", decision_id)
        return web.json_response({"error": "internal error"}, status=500)


def _maybe_csv(request: web.Request, data, filename: str) -> web.Response | None:
    if request.query.get("format") != "csv":
        return None
    import csv
    import io

    output = io.StringIO()
    if isinstance(data, dict) and "windows" in data:
        rows = [
            {"window_days": w, **point}
            for w, points in data["windows"].items()
            for point in points
        ]
    elif isinstance(data, dict) and "by_model" in data and "by_day" in data:
        rows = [
            {"level": "model", "key": m, "cost": v["cost"], "calls": v["calls"]}
            for m, v in data["by_model"].items()
        ] + [
            {"level": "day", "key": d["date"], "cost": d["cost"], "calls": d["calls"]}
            for d in data["by_day"]
        ]
    elif isinstance(data, list):
        rows = data
    else:
        rows = []
    if rows:
        writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return web.Response(
        text=output.getvalue(),
        content_type="text/csv",
        charset="utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@routes.get("/api/outcomes/{bot_id}/trending")
@require_auth
async def handle_outcomes_trending(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    try:
        windows = [int(w) for w in request.query.get("windows", "1,7,30,90").split(",") if w.strip()]
    except ValueError:
        return web.json_response({"error": "invalid windows"}, status=400)
    try:
        data = await get_outcomes_trending(bot_id, days=days, windows=windows, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, f"outcomes-trending-{bot_id}.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed trending for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/outcomes/{bot_id}/measurements")
@require_auth
async def handle_outcome_measurements(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        window = int(request.query["window"]) if request.query.get("window") else None
    except ValueError:
        return web.json_response({"error": "invalid window"}, status=400)
    try:
        limit = int(request.query.get("limit", 100))
    except ValueError:
        return web.json_response({"error": "invalid limit"}, status=400)
    status = request.query.get("status") or None
    try:
        data = await get_outcome_measurements(
            bot_id, window_days=window, status=status, limit=limit, db_cfg=db_cfg
        )
        csv_resp = _maybe_csv(request, data, f"outcomes-measurements-{bot_id}.csv")
        return csv_resp or web.json_response({"bot_id": bot_id, "measurements": data})
    except Exception:
        logger.exception("Failed measurements for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/cost/overview")
@require_auth
async def handle_cost_overview(request: web.Request) -> web.Response:
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    exp_raw = request.query.get("experiment_id")
    try:
        experiment_id = int(exp_raw) if exp_raw else None
    except ValueError:
        return web.json_response({"error": "invalid experiment_id"}, status=400)
    try:
        data = await get_cost_overview(days=days, experiment_id=experiment_id, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, "cost-overview.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed cost overview")
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/outcomes/{bot_id}/cost-summary")
@require_auth
async def handle_bot_cost_summary(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    try:
        data = await get_cost_summary(bot_id=bot_id, days=days, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, f"cost-summary-{bot_id}.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed cost summary for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/experiments")
@require_auth
async def handle_outcomes_experiments(request: web.Request) -> web.Response:
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        return web.json_response({"error": "invalid window_days"}, status=400)
    try:
        data = await get_experiment_context(window_days=window_days, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, "experiments.csv")
        return csv_resp or web.json_response({"experiments": data})
    except Exception:
        logger.exception("Failed experiment context")
        return web.json_response({"error": "internal error"}, status=500)
