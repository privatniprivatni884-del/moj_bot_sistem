from __future__ import annotations

from datetime import date, datetime, timezone

from aiohttp import web

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.client_metrics import compute_client_metrics
from src.father.routes import routes


def _parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _date_param(value: str | None, default: date) -> tuple[date | None, str | None]:
    if not value:
        return default, None
    parsed = _parse_date(value)
    if parsed is None:
        return None, "invalid date, expected YYYY-MM-DD"
    return parsed, None


@routes.get("/api/client-metrics")
@require_auth
async def client_metrics(request: web.Request) -> web.Response:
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
    metrics = await compute_client_metrics(sm, start, end)
    metrics["start"] = start.isoformat()
    metrics["end"] = end.isoformat()
    return web.json_response(metrics)
