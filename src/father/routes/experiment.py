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
            "experiment": {
                "id": exp.id,
                "name": exp.name,
                "template": exp.template,
                "variant_type": exp.variant_type,
                "status": exp.status,
                "bandit_enabled": exp.bandit_enabled,
                "bandit_type": exp.bandit_type,
                "bandit_config": exp.bandit_config,
                "bandit_reward_type": exp.bandit_reward_type,
            }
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
            "experiment": {
                "id": exp.id,
                "name": exp.name,
                "template": exp.template,
                "variant_type": exp.variant_type,
                "status": exp.status,
                "bandit_enabled": exp.bandit_enabled,
                "bandit_type": exp.bandit_type,
                "bandit_config": exp.bandit_config,
                "bandit_reward_type": exp.bandit_reward_type,
            }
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
                {
                    "id": exp.id,
                    "name": exp.name,
                    "template": exp.template,
                    "variant_type": exp.variant_type,
                    "status": exp.status,
                    "bandit_enabled": exp.bandit_enabled,
                    "bandit_type": exp.bandit_type,
                }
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
