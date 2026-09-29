"""Godfather orchestrator subpackage."""

from __future__ import annotations

import asyncio

import src.database as database

from .errors import OrchestratorError
from .health import (
    HEALTH_INTERVAL_S,
    HEALTH_MAX_FAILS,
    HEALTH_TIMEOUT_S,
    RESTART_MAX_PER_WINDOW,
    RESTART_WINDOW_SECONDS,
    _ping,
    check_all_fathers,
    health_loop,
    stop_managed_fathers,
)
from .helpers import _api_url, _gf_cfg, _safe_schema
from .lifecycle import (
    _attempt_restart,
    _resolve_config_dir,
    takeover,
    update_child_father_url,
)
from .selection import _free_port, pick_father
from .spawn import SPAWN_HEALTH_WAIT_S, _wait_healthy, spawn_father

# Re-export database functions
get_sessionmaker = database.get_sessionmaker
get_engine = database.get_engine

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
    "HEALTH_INTERVAL_S",
    "HEALTH_TIMEOUT_S",
    "HEALTH_MAX_FAILS",
    "SPAWN_HEALTH_WAIT_S",
    "RESTART_MAX_PER_WINDOW",
    "RESTART_WINDOW_SECONDS",
    "asyncio",
    "get_sessionmaker",
    "get_engine",
    "_free_port",
    "_wait_healthy",
    "_resolve_config_dir",
]
