from __future__ import annotations

from datetime import datetime, timezone

from aiohttp import web

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.father.routes.client_metrics import _date_param
from src.father.visit_metrics import compute_visit_metrics


@routes.get("/api/visit-metrics")
@require_auth
async def visit_metrics(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    today = datetime.now(timezone.utc).date()
    start, err = _date_param(request.query.get("start"), today.replace(day=1))
    if err:
        return web.json_response({"error": err}, status=400)
    end, err = _date_param(request.query.get("end"), today)
    if err:
        return web.json_response({"error": err}, status=400)
    if end < start:
        return web.json_response({"error": "end must be >= start"}, status=400)

    sm = get_sessionmaker(db_cfg)
    metrics = await compute_visit_metrics(sm, start, end)
    metrics["start"] = start.isoformat()
    metrics["end"] = end.isoformat()
    return web.json_response(metrics)
