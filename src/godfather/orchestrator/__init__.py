"""Godfather orchestrator subpackage."""

from __future__ import annotations

from .errors import OrchestratorError
from .health import _ping, check_all_fathers, health_loop, stop_managed_fathers
from .helpers import _api_url, _gf_cfg, _safe_schema
from .lifecycle import _attempt_restart, takeover, update_child_father_url
from .selection import _free_port, pick_father
from .spawn import _wait_healthy, spawn_father

__all__ = [
    "OrchestratorError",
    "pick_father",
    "_free_port",
    "spawn_father",
    "_wait_healthy",
    "check_all_fathers",
    "health_loop",
    "stop_managed_fathers",
    "_ping",
    "_attempt_restart",
    "takeover",
    "update_child_father_url",
    "_safe_schema",
    "_gf_cfg",
    "_api_url",
]
