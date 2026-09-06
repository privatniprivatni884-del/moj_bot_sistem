"""Cross-template experiment API endpoints (SI-5 v2-4 §6.1, §6.2, §11.7)."""
import logging

from aiohttp import web

from src.database import get_sessionmaker
from src.father.selfimprove.cross_template import promote_canary
from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
from src.father.selfimprove.cross_template_experiment import retract_propagated_variant
from src.father.selfimprove.guardrails import check_bridge_guardrails

logger = logging.getLogger(__name__)


async def cross_template_results_handler(request: web.Request) -> web.Response:
    """Get cross-template aggregated results for an experiment (spec §6.1)."""
    try:
        exp_id = int(request.match_info["id"])
        window_days = int(request.query.get("window_days", "7"))
        result = await aggregate_results_cross_template(
            exp_id, window_days, db_cfg=request.app.get("db_cfg")
        )
        return web.json_response({"status": "ok", "results": result})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def list_experiment_bridges_handler(request: web.Request) -> web.Response:
    """List active bridges for an experiment (spec §6.1)."""
    try:
        exp_id = int(request.match_info["id"])
        db_cfg = request.app.get("db_cfg")
        from sqlalchemy import select

        from src.models.father import CrossTemplateBridge, Experiment
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            exp = await session.get(Experiment, exp_id)
            if not exp:
                return web.json_response({"status": "error", "error": "Experiment not found"}, status=404)
            bridges = await session.execute(
                select(CrossTemplateBridge).where(
                    CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                )
            )
            rows = [{
                "id": b.id,
                "source_template": b.source_template,
                "target_template": b.target_template,
                "similarity_score": b.similarity_score,
                "status": b.status,
                "canary_percentage": b.canary_percentage,
                "current_experiments": b.current_experiments,
                "max_concurrent_experiments": b.max_concurrent_experiments,
                "current_rps": b.current_rps,
                "max_rps": b.max_rps,
            } for b in bridges.scalars().all()]
            return web.json_response({"status": "ok", "bridges": rows})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def promote_bridge_handler(request: web.Request) -> web.Response:
    """Promote bridge canary from experiment context (spec §6.1)."""
    try:
        exp_id = int(request.match_info["id"])
        bridge_id = int(request.match_info["bridge_id"])
        result = await promote_canary(request.app.get("db_cfg"), bridge_id)
        return web.json_response({"status": "ok", "experiment_id": exp_id, **result})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def retract_handler(request: web.Request) -> web.Response:
    """Retract propagated variant (spec §11.3)."""
    try:
        exp_id = int(request.match_info["id"])
        bridge_id = int(request.match_info["bridge_id"])
        data = {}
        if request.can_read_body:
            try:
                data = await request.json()
            except Exception:
                data = {}
        reason = data.get("reason", "manual_retract")
        result = await retract_propagated_variant(
            request.app.get("db_cfg"), exp_id, bridge_id, reason
        )
        return web.json_response({"status": "ok", **result})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def bridge_capacity_handler(request: web.Request) -> web.Response:
    """Bridge capacity/status (spec §11.7)."""
    try:
        bridge_id = int(request.match_info["bridge_id"])
        db_cfg = request.app.get("db_cfg")
        from src.models.father import CrossTemplateBridge
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            bridge = await session.get(CrossTemplateBridge, bridge_id)
            if not bridge:
                return web.json_response({"status": "error", "error": "Bridge not found"}, status=404)
            return web.json_response({"status": "ok", "bridge": {
                "id": bridge.id,
                "status": bridge.status,
                "current_experiments": bridge.current_experiments,
                "max_concurrent_experiments": bridge.max_concurrent_experiments,
                "current_rps": bridge.current_rps,
                "max_rps": bridge.max_rps,
                "guardrail_enabled": bridge.guardrail_enabled,
                "guardrail_paused_at": bridge.guardrail_paused_at.isoformat() if bridge.guardrail_paused_at else None,
                "guardrail_pause_reason": bridge.guardrail_pause_reason,
            }})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def bridge_guardrails_check_handler(request: web.Request) -> web.Response:
    """Manual per-bridge guardrail check (spec §11.7)."""
    try:
        bridge_id = int(request.match_info["bridge_id"])
        result = await check_bridge_guardrails(bridge_id, request.app.get("db_cfg"))
        return web.json_response({
            "status": "ok",
            "bridge_id": bridge_id,
            "paused": result.paused,
            "reason": result.reason,
        })
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def capabilities_handler(request: web.Request) -> web.Response:
    """Cross-template capabilities summary (spec §11.7)."""
    try:
        exp_id = int(request.match_info["id"])
        db_cfg = request.app.get("db_cfg")
        from src.models.father import Experiment
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            exp = await session.get(Experiment, exp_id)
            if not exp:
                return web.json_response({"status": "error", "error": "Experiment not found"}, status=404)
            return web.json_response({
                "status": "ok",
                "experiment_id": exp_id,
                "cross_template_enabled": True,
                "target_templates": exp.target_templates or [],
                "source_template": exp.source_template,
            })
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def list_cross_bot_experiments_handler(request: web.Request) -> web.Response:
    try:
        from src.database import get_sessionmaker
        from src.father.selfimprove.crossbot_experiment_api import list_cross_bot_experiments
        sm = get_sessionmaker(request.app.get("db_cfg"))
        async with sm() as session:
            rows = await list_cross_bot_experiments(session)
            return web.json_response({"status": "ok", "experiments": rows})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def create_cross_bot_experiment_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        from src.database import get_sessionmaker
        from src.father.selfimprove.crossbot_experiment_api import create_cross_bot_experiment
        sm = get_sessionmaker(request.app.get("db_cfg"))
        async with sm() as session:
            exp = await create_cross_bot_experiment(
                session,
                name=data["name"],
                template=data.get("template"),
                source_experiment_id=data.get("source_experiment_id"),
                bridge_id=data.get("bridge_id"),
                description=data.get("description"),
            )
            await session.commit()
            return web.json_response({"status": "ok", "id": exp.id, "name": exp.name})
    except KeyError as e:
        return web.json_response({"status": "error", "error": f"missing field: {e}"}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cross_bot_entries_handler(request: web.Request) -> web.Response:
    try:
        exp_id = int(request.match_info["id"])
        from src.database import get_sessionmaker
        from src.father.selfimprove.crossbot_experiment_api import get_cross_bot_entries
        sm = get_sessionmaker(request.app.get("db_cfg"))
        async with sm() as session:
            entries = await get_cross_bot_entries(session, exp_id)
            rows = [{
                "id": e.id, "experiment_id": e.experiment_id, "variant_id": e.variant_id,
                "bridge_id": e.bridge_id, "template": e.template,
                "assignment_type": e.assignment_type, "bucket": e.bucket,
                "outcome_status": e.outcome_status,
                "propagated_at": e.propagated_at.isoformat() if e.propagated_at else None,
            } for e in entries]
            return web.json_response({"status": "ok", "entries": rows})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def cross_bot_propagation_handler(request: web.Request) -> web.Response:
    try:
        exp_id = int(request.match_info["id"])
        from src.database import get_sessionmaker
        from src.father.selfimprove.crossbot_experiment_api import get_cross_bot_propagation
        sm = get_sessionmaker(request.app.get("db_cfg"))
        async with sm() as session:
            prop = await get_cross_bot_propagation(session, exp_id)
            return web.json_response({"status": "ok", "propagation": prop})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
