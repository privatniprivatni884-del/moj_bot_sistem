"""Shared helpers for the abtest route modules."""

from __future__ import annotations

from aiohttp import web


def _parse_exp_id(request: web.Request) -> int | None:
    raw = request.match_info.get("id")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None
