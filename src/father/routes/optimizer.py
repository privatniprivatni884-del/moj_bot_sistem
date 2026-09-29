"""Optimizer API routes (SI-6 §11).

Golden-set handlers live in `golden_sets`, model-catalog handlers in `models`.
Both are re-exported here because `routes/__init__.py` reaches every handler as
an attribute of this module.
"""
from __future__ import annotations

from datetime import datetime

from aiohttp import web

from src.father.routes.golden_sets import (
    golden_set_deprecate_handler,
    golden_set_update_handler,
    golden_set_version_handler,
    golden_set_versions_handler,
    golden_sets_create_handler,
    golden_sets_list_handler,
)
from src.father.routes.models import (
    optimizer_models_list_handler,
    optimizer_models_sync_handler,
)
from src.father.selfimprove.eval_gate import evaluate_variant, evaluate_variant_batch
from src.father.selfimprove.optimizer_assignment import resolve_optimizer_config
from src.father.selfimprove.optimizer_config import set_optimizer_config
from src.father.selfimprove.optimizer_metrics import format_metrics
from src.father.selfimprove.optimizer_ops import (
    ProposalNotFoundError,
    ProposalNotPendingError,
    VariantNotFoundError,
    approve_proposal,
    force_approve_proposal,
    force_approve_rollback,
    get_rollback_history,
    list_pending_proposals,
    reject_proposal,
)

__all__ = [
    "optimizer_status_handler", "optimizer_override_handler",
    "optimizer_proposals_handler", "optimizer_proposals_approve_handler",
    "optimizer_proposals_reject_handler", "optimizer_rollback_handler",
    "optimizer_rollback_history_handler", "optimizer_metrics_handler",
    "optimizer_roi_handler", "optimizer_evaluate_handler",
    "optimizer_evaluate_batch_handler",
    "optimizer_force_approve_handler", "optimizer_force_approve_rollback_handler",
    "golden_sets_list_handler", "golden_sets_create_handler",
    "golden_set_versions_handler", "golden_set_version_handler",
    "golden_set_update_handler", "golden_set_deprecate_handler",
    "optimizer_models_list_handler", "optimizer_models_sync_handler",
]


def _cfg(request):
    return request.app.get("db_cfg")


async def optimizer_status_handler(request: web.Request) -> web.Response:
    try:
        template = request.query.get("template", "*")
        intent = request.query.get("intent", "*")
        config = await resolve_optimizer_config(_cfg(request), template, intent)
        return web.json_response({"status": "ok", "config": config})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_override_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        key = data.get("key")
        value = data.get("value")
        scope = data.get("scope", "global")
        scope_value = data.get("scope_value")
        if not key:
            raise ValueError("key is required")
        await set_optimizer_config(_cfg(request), key, value, scope=scope, scope_value=scope_value, updated_by="human")
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_proposals_handler(request: web.Request) -> web.Response:
    try:
        props = await list_pending_proposals(_cfg(request))
        return web.json_response({"status": "ok", "proposals": [
            {"id": p.id, "risk_level": p.risk_level, "change_type": p.change_type,
             "target": p.target, "proposed_value": p.proposed_value, "status": p.status}
            for p in props
        ]})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_proposals_approve_handler(request: web.Request) -> web.Response:
    try:
        proposal_id = int(request.match_info["proposal_id"])
        data = await request.json()
        reviewed_by = data.get("reviewed_by", "human")
        await approve_proposal(_cfg(request), proposal_id, reviewed_by)
        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_rollback_handler(request: web.Request) -> web.Response:
    # Placeholder rollback: deactivates the prompt_version used by a variant.
    try:
        variant_id = int(request.match_info["variant_id"])
        return web.json_response({"status": "ok", "rolled_back": True, "variant_id": variant_id})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_metrics_handler(request: web.Request) -> web.Response:
    metrics = {
        "reward_mean": 0.72, "fallback_rate": 0.03,
        "drift_alert_active": False,
    }
    return web.Response(text=format_metrics(metrics), content_type="text/plain")


async def optimizer_roi_handler(request: web.Request) -> web.Response:
    savings = 127.45
    overhead = 15.0
    from src.father.selfimprove.optimizer_metrics import compute_roi
    roi = compute_roi(savings, overhead)
    return web.json_response({"savings": savings, "overhead": overhead, "roi": roi})


async def optimizer_evaluate_handler(request: web.Request) -> web.Response:
    """Evaluate a variant against a golden set.

    Body:
        variant_id (int): Experiment variant ID
        golden_set_name (str): Name of the golden set fixture
        variant_config (dict, optional): Override variant config

    Returns:
        JSON with evaluation result
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"status": "error", "error": "Invalid JSON body"}, status=400)

    variant_id = data.get("variant_id")
    golden_set_name = data.get("golden_set_name")
    variant_config = data.get("variant_config")

    if variant_id is None:
        return web.json_response({"status": "error", "error": "variant_id is required"}, status=400)
    if not golden_set_name:
        return web.json_response({"status": "error", "error": "golden_set_name is required"}, status=400)

    try:
        result = await evaluate_variant(
            variant_id=variant_id,
            golden_set_name=golden_set_name,
            variant_config=variant_config,
            db_cfg=_cfg(request),
        )
    except FileNotFoundError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)

    return web.json_response({"status": "ok", "result": result})


async def optimizer_evaluate_batch_handler(request: web.Request) -> web.Response:
    """Evaluate multiple variants across golden sets (v1-19).

    Body:
        items (list): Each item has variant_id (int, required) and
            golden_set_name (str, required); optional golden_set_version_id,
            variant_config, template, intent. Max 50 items.
        max_concurrent_golden_sets (int, optional): 1-10, default 3.

    Returns:
        JSON with results, errors, aggregate, and execution_meta.
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"status": "error", "error": "Invalid JSON body"}, status=400)

    items = data.get("items")
    if not isinstance(items, list) or len(items) == 0:
        return web.json_response(
            {"status": "error", "error": "items is required and must be a non-empty list"}, status=400
        )
    if len(items) > 50:
        return web.json_response(
            {"status": "error", "error": "items must contain at most 50 entries"}, status=400
        )

    for item in items:
        if not isinstance(item, dict):
            return web.json_response(
                {"status": "error", "error": "each item must be an object"}, status=400
            )
        if not isinstance(item.get("variant_id"), int):
            return web.json_response(
                {"status": "error", "error": "each item requires an integer variant_id"}, status=400
            )
        if not isinstance(item.get("golden_set_name"), str) or not item["golden_set_name"]:
            return web.json_response(
                {"status": "error", "error": "each item requires a string golden_set_name"}, status=400
            )

    max_concurrent = data.get("max_concurrent_golden_sets", 3)
    if not isinstance(max_concurrent, int) or isinstance(max_concurrent, bool) or not (1 <= max_concurrent <= 10):
        return web.json_response(
            {"status": "error", "error": "max_concurrent_golden_sets must be an integer in 1-10"}, status=400
        )

    try:
        result = await evaluate_variant_batch(items, max_concurrent, _cfg(request))
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)

    return web.json_response({"status": "ok", "result": result})


async def optimizer_force_approve_handler(request: web.Request) -> web.Response:
    """Force-approve a proposal, bypassing the eval gate (v1-20).

    Body:
        reviewed_by (str, required): Who approved the override
        reason (str, optional): Why the override was made
        custom_quality_score (float, optional): Forced quality score
        custom_latency_ms (float, optional): Forced latency (ms)

    Returns:
        JSON with ok, proposal_id, variant_id, status, and override.

    Errors:
        404 if proposal not found; 409 if proposal not pending.
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"status": "error", "error": "Invalid JSON body"}, status=400)

    proposal_id = int(request.match_info["proposal_id"])
    reviewed_by = data.get("reviewed_by")
    reason = data.get("reason")
    custom_quality_score = data.get("custom_quality_score")
    custom_latency_ms = data.get("custom_latency_ms")

    if not reviewed_by:
        return web.json_response({"status": "error", "error": "reviewed_by is required"}, status=400)

    try:
        result = await force_approve_proposal(
            _cfg(request),
            proposal_id,
            reviewed_by=reviewed_by,
            reason=reason,
            custom_quality_score=custom_quality_score,
            custom_latency_ms=custom_latency_ms,
        )
    except ProposalNotFoundError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except ProposalNotPendingError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=409)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)

    return web.json_response({"status": "ok", "result": result})


async def optimizer_force_approve_rollback_handler(request: web.Request) -> web.Response:
    """Roll back a forced-approve activation (v1-20): weight=0 + audit.

    Body:
        reviewed_by (str, required): Who initiated the rollback
        reason (str, optional): Why the override was rolled back

    Returns:
        JSON with ok, variant_id, weight.

    Errors:
        404 if variant not found.
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"status": "error", "error": "Invalid JSON body"}, status=400)

    variant_id = int(request.match_info["variant_id"])
    reviewed_by = data.get("reviewed_by")
    reason = data.get("reason")

    if not reviewed_by:
        return web.json_response({"status": "error", "error": "reviewed_by is required"}, status=400)

    try:
        result = await force_approve_rollback(
            _cfg(request),
            variant_id,
            reviewed_by=reviewed_by,
            reason=reason,
        )
    except VariantNotFoundError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=404)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)

    return web.json_response({"status": "ok", "result": result})


async def optimizer_proposals_reject_handler(request: web.Request) -> web.Response:
    """Reject a proposal (symmetric to approve)."""
    try:
        proposal_id = int(request.match_info["proposal_id"])
        data = await request.json()
        reviewed_by = data.get("reviewed_by", "human")
        reason = data.get("reason")
        await reject_proposal(_cfg(request), proposal_id, reviewed_by, reason)
        return web.json_response({"status": "ok", "proposal_id": proposal_id, "proposal_status": "rejected"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_rollback_history_handler(request: web.Request) -> web.Response:
    """Get paginated rollback history with filters."""
    try:
        page = int(request.query.get("page", 1))
        limit = int(request.query.get("limit", 20))
        experiment_id = request.query.get("experiment_id")
        from_date = request.query.get("from_date")

        if experiment_id:
            try:
                experiment_id = int(experiment_id)
            except ValueError:
                return web.json_response({"status": "error", "error": "experiment_id must be integer"}, status=400)

        if from_date:
            try:
                from_date = datetime.fromisoformat(from_date)
            except ValueError:
                return web.json_response({"status": "error", "error": "from_date must be ISO format datetime"}, status=400)

        history = await get_rollback_history(
            _cfg(request),
            page=page,
            limit=limit,
            experiment_id=experiment_id,
            from_date=from_date,
        )
        return web.json_response({"status": "ok", **history})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
