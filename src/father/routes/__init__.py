from __future__ import annotations

from aiohttp import web

routes = web.RouteTableDef()

from . import (  # noqa: E402 — needed after routes for analytics circular import
    analytics,  # noqa: F401
    bots,  # noqa: F401
    health,  # noqa: F401
)

__all__ = ["routes"]
