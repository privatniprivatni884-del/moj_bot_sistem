"""Helper functions for orchestrator."""

from __future__ import annotations

import logging

import src.config as config_mod
from src.config import DEFAULT_FATHER_API_URL
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


def _safe_schema(name: str) -> str:
    """Validira ime šeme pre nego što uđe u DDL/podproces.

    Dozvoljeno: ASCII slova/cifre i `_`, ne sme počinjati cifrom, najviše 63
    bajta (PostgreSQL limit identifikatora). Isto pravilo kao
    `src.models.father.utils.rebind_father_schema`.
    """
    if (
        not name
        or len(name) > 63
        or name[0].isdigit()
        or not name.isascii()
        or not all(c.isalnum() or c == "_" for c in name)
    ):
        from src.godfather.orchestrator.errors import OrchestratorError

        raise OrchestratorError(f"neispravno ime šeme: {name!r}")
    return name


def _gf_cfg() -> config_mod.Config:
    import sys
    print(f"DEBUG _gf_cfg: called from {sys._getframe(1).f_code.co_filename}:{sys._getframe(1).f_lineno}")
    result = config_mod.load_config("config")
    print(f"DEBUG _gf_cfg: phase2_migration = {result.godfather.features.phase2_migration}")
    return result


def _api_url(row: FatherRegistry) -> str:
    return f"http://127.0.0.1:{row.port}" if row.port else DEFAULT_FATHER_API_URL
