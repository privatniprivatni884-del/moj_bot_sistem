from __future__ import annotations

import logging

from aiohttp import web
from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.father.selfimprove.metrics import (
    get_outcomes_by_gap_type,
    get_outcomes_summary,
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
