"""Helper functions for orchestrator."""

from __future__ import annotations

import logging

import src.config as config_mod
from src.config import DEFAULT_FATHER_API_URL
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


def _safe_schema(name: str) -> str:
    if not name or not all(c.isalnum() and c.isascii() for c in name) or name[0].isdigit():
        from src.godfather.orchestrator.errors import OrchestratorError
        raise OrchestratorError(f"neispravno ime šeme: {name!r}")
    return name


def _gf_cfg() -> config_mod.Config:
    return config_mod.load_config("config")


def _api_url(row: FatherRegistry) -> str:
    return f"http://127.0.0.1:{row.port}" if row.port else DEFAULT_FATHER_API_URL
