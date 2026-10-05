"""Health server for child bot."""

from __future__ import annotations

import time
from typing import Any
from aiohttp import web
from aiohttp.web import AppRunner, TCPSite

from src.bot.child.errors import HealthServerError

# Global health state
_health_state: dict[str, Any] = {
    "bot_id": "unknown",
    "start_time": time.time(),
    "degraded_features": [],
    "father_available": True,
    "db_available": True,
    "version": "0.1.0",
}


async def health_handler(request: web.Request) -> web.Response:
    """Handle /health endpoint requests."""
    global _health_state
    
    # Check database availability
    db_ok = True
    sm = request.app.get("_sessionmaker")
    if sm:
        try:
            async with sm() as session:
                await session.execute("SELECT 1")
        except Exception:
            db_ok = False
    
    _health_state["db_available"] = db_ok
    
    # Determine overall status
    if not db_ok:
        status = "degraded"
        http_status = 503
    elif _health_state["degraded_features"]:
        status = "degraded"
        http_status = 200  # Still 200 for degraded features
    else:
        status = "ok"
        http_status = 200
    
    uptime = time.time() - _health_state["start_time"]
    
    return web.json_response(
        {
            "status": status,
            "bot_id": _health_state["bot_id"],
            "db": db_ok,
            "father": _health_state["father_available"],
            "degraded_features": _health_state["degraded_features"],
            "uptime_s": uptime,
            "version": _health_state["version"],
        },
        status=http_status,
    )


def create_health_app(
    bot_id: str,
    sessionmaker,
    degraded_features: list[str] | None = None,
    father_available: bool = True,
) -> web.Application:
    """Create aiohttp application with health endpoint."""
    global _health_state
    
    _health_state.update({
        "bot_id": bot_id,
        "start_time": time.time(),
        "degraded_features": degraded_features or [],
        "father_available": father_available,
        "db_available": True,
    })
    
    app = web.Application()
    app["_sessionmaker"] = sessionmaker
    app.router.add_get("/health", health_handler)
    
    return app


async def start_health_server(
    bot_id: str,
    port: int,
    sessionmaker,
    degraded_features: list[str] | None = None,
    father_available: bool = True,
) -> AppRunner:
    """Start the health server on the specified port."""
    try:
        app = create_health_app(
            bot_id=bot_id,
            sessionmaker=sessionmaker,
            degraded_features=degraded_features,
            father_available=father_available,
        )
        
        runner = AppRunner(app)
        await runner.setup()
        
        site = TCPSite(runner, "0.0.0.0", port)
        await site.start()
        
        return runner
    except Exception as e:
        raise HealthServerError(f"Failed to start health server on port {port}: {e}", e)


def update_health_state(**kwargs) -> None:
    """Update health state (called when features degrade/recover)."""
    global _health_state
    _health_state.update(kwargs)


def add_degraded_feature(feature: str) -> None:
    """Mark a feature as degraded."""
    global _health_state
    if feature not in _health_state["degraded_features"]:
        _health_state["degraded_features"].append(feature)


def remove_degraded_feature(feature: str) -> None:
    """Mark a feature as recovered."""
    global _health_state
    if feature in _health_state["degraded_features"]:
        _health_state["degraded_features"].remove(feature)


def set_father_available(available: bool) -> None:
    """Update father availability status."""
    global _health_state
    _health_state["father_available"] = available
