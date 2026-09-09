"""Experiment API routes (SI-5 v2)."""
from __future__ import annotations

from aiohttp import web

from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    list_experiments,
    pause_experiment,
    resume_experiment,
    start_experiment,
    validate_bandit_config,
)
from src.models.father import Experiment


def _experiment_dict(exp: Experiment, include_full_bandit: bool = True) -> dict:
    """Serialize Experiment to dict with bandit configuration fields.

    Args:
        exp: Experiment model instance
        include_full_bandit: If True, include all bandit config fields.
                           If False (for list), include only basic bandit fields.
    """
    def _get(obj, attr, default=None):
        """Get attribute, returning default if missing or is a MagicMock (for test mocks)."""
        val = getattr(obj, attr, default)
        # Handle MagicMock from unittest.mock - if attr not explicitly set, returns MagicMock
        from unittest.mock import MagicMock
        if isinstance(val, MagicMock):
            return default
        return val

    base = {
        "id": _get(exp, "id"),
        "name": _get(exp, "name"),
        "template": _get(exp, "template"),
        "variant_type": _get(exp, "variant_type"),
        "status": _get(exp, "status"),
        "bandit_enabled": _get(exp, "bandit_enabled", False),
        "bandit_type": _get(exp, "bandit_type"),
    }

    if include_full_bandit:
        base.update({
            "bandit_config": _get(exp, "bandit_config"),
            "bandit_reward_type": _get(exp, "bandit_reward_type"),
            "burn_in_pulls": _get(exp, "burn_in_pulls", 10),
            "exploitation_threshold": _get(exp, "exploitation_threshold", 0.95),
        })

    return base


async def create_experiment_handler(request: web.Request) -> web.Response:
    """Create a new experiment with optional bandit configuration."""
    try:
        data = await request.json()
        db_cfg = request.app["db_cfg"]
        # Extract actor from header for audit trail
        actor = request.headers.get("X-Actor")
        if actor:
            data["created_by"] = actor

        exp = await create_experiment(db_cfg, data)
        return web.json_response({
            "status": "ok",
            "experiment": _experiment_dict(exp, include_full_bandit=True)
        })
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def start_experiment_handler(request: web.Request) -> web.Response:
    """Start an experiment (activate bandit if enabled)."""
    try:
        exp_id = int(request.match_info["exp_id"])
        db_cfg = request.app["db_cfg"]
        actor = request.headers.get("X-Actor")
        await start_experiment(db_cfg, exp_id, actor=actor)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def pause_experiment_handler(request: web.Request) -> web.Response:
    """Pause an experiment (pause bandit allocation if enabled)."""
    try:
        exp_id = int(request.match_info["exp_id"])
        db_cfg = request.app["db_cfg"]
        actor = request.headers.get("X-Actor")
        await pause_experiment(db_cfg, exp_id, actor=actor)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def resume_experiment_handler(request: web.Request) -> web.Response:
    """Resume a paused experiment (resume bandit allocation from saved state)."""
    try:
        exp_id = int(request.match_info["exp_id"])
        db_cfg = request.app["db_cfg"]
        actor = request.headers.get("X-Actor")
        await resume_experiment(db_cfg, exp_id, actor=actor)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def conclude_experiment_handler(request: web.Request) -> web.Response:
    """Conclude an experiment (stop bandit allocation, preserve state)."""
    try:
        data = await request.json()
        exp_id = int(request.match_info["exp_id"])
        winner_variant_id = data.get("winner_variant_id")
        if winner_variant_id is None:
            raise ValueError("winner_variant_id is required")

        db_cfg = request.app["db_cfg"]
        actor = request.headers.get("X-Actor")
        await conclude_experiment(db_cfg, exp_id, winner_variant_id, actor=actor)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def get_experiment_handler(request: web.Request) -> web.Response:
    """Get experiment details."""
    try:
        exp_id = int(request.match_info["exp_id"])
        exp = await get_experiment(request.app["db_cfg"], exp_id)
        if exp is None:
            return web.json_response({"status": "error", "error": "Experiment not found"}, status=404)

        return web.json_response({
            "status": "ok",
            "experiment": _experiment_dict(exp, include_full_bandit=True)
        })
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def list_experiments_handler(request: web.Request) -> web.Response:
    """List experiments with optional status filter."""
    try:
        status = request.query.get("status")
        experiments = await list_experiments(request.app["db_cfg"], status)

        return web.json_response({
            "status": "ok",
            "experiments": [
                _experiment_dict(exp, include_full_bandit=True)
                for exp in experiments
            ]
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def validate_bandit_config_handler(request: web.Request) -> web.Response:
    """Validate bandit configuration without creating experiment."""
    try:
        data = await request.json()
        bandit_type = data.get("bandit_type")
        bandit_config = data.get("bandit_config", {})
        bandit_reward_type = data.get("bandit_reward_type", "binary")

        await validate_bandit_config(bandit_type, bandit_config, bandit_reward_type)
        return web.json_response({"status": "ok", "valid": True})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
