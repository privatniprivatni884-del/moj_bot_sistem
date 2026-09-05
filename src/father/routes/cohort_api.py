"""Cohort API endpoints for SI-5 v2-3."""

from __future__ import annotations

from aiohttp import web

from src.database import get_sessionmaker
from src.models.father import CohortDefinition

__all__ = [
    "create_cohort_definition", "list_cohort_definitions",
    "update_cohort_definition", "assign_user_to_cohort",
    "get_cohort_health", "get_experiment_results_by_cohort",
    "trigger_manual_reeval",
]


async def create_cohort_definition(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        db_cfg = request.app["db_cfg"]

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            defn = CohortDefinition(
                name=data["name"],
                display_name=data.get("display_name", data["name"]),
                description=data.get("description", ""),
                priority=data.get("priority", 0),
                is_default=data.get("is_default", False),
                criteria=data.get("criteria", {}),
                reeval_cron=data.get("reeval_cron"),
                reeval_trigger=data.get("reeval_trigger", {}),
                assignment_ttl_days=data.get("assignment_ttl_days", 30),
            )
            session.add(defn)
            await session.commit()
            await session.refresh(defn)

        return web.json_response({"status": "ok", "id": defn.id})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def list_cohort_definitions(request: web.Request) -> web.Response:
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from sqlalchemy import select

        from src.models.father import CohortDefinition
        result = await session.execute(select(CohortDefinition).where(CohortDefinition.is_active.is_(True)))
        defs = list(result.scalars().all())

    return web.json_response({
        "status": "ok",
        "definitions": [
            {
                "id": d.id, "name": d.name, "display_name": d.display_name,
                "priority": d.priority, "is_default": d.is_default,
                "criteria": d.criteria, "is_active": d.is_active,
            } for d in defs
        ]
    })


async def update_cohort_definition(request: web.Request) -> web.Response:
    try:
        name = request.match_info["name"]
        data = await request.json()
        db_cfg = request.app["db_cfg"]

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            from sqlalchemy import select

            from src.models.father import CohortDefinition
            defn = await session.scalar(
                select(CohortDefinition).where(CohortDefinition.name == name)
            )
            if not defn:
                return web.json_response({"status": "error", "error": "Not found"}, status=404)

            for key, value in data.items():
                if hasattr(defn, key):
                    setattr(defn, key, value)

            await session.commit()

        return web.json_response({"status": "ok"})
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def get_cohort_health(request: web.Request) -> web.Response:
    from sqlalchemy import select

    from src.father.selfimprove.analysis import CohortHealth

    sm = get_sessionmaker(request.app["db_cfg"])
    async with sm() as session:
        result = await session.execute(select(CohortHealth).order_by(CohortHealth.measured_at.desc()).limit(100))
        health = list(result.scalars().all())

    return web.json_response({
        "status": "ok",
        "health": [
            {
                "cohort_name": h.cohort_name,
                "measured_at": h.measured_at.isoformat(),
                "total_users": h.total_users,
                "drift_rate_24h": h.drift_rate_24h,
                "drift_alert": h.drift_alert,
                "size_alert": h.size_alert,
            } for h in health
        ]
    })


async def assign_user_to_cohort(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        user_id = data["user_id"]
        cohort_name = data["cohort_name"]
        cohort_name = data["cohort_name"]

        from src.father.selfimprove.cohort_registry import assign_user_cohort
        await assign_user_cohort(user_id, cohort_name, "manual", data.get("metadata", {}), request.app["db_cfg"])

        return web.json_response({"status": "ok"})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def get_experiment_results_by_cohort(request: web.Request) -> web.Response:
    try:
        exp_id = int(request.match_info["id"])
        db_cfg = request.app["db_cfg"]

        from src.father.selfimprove.analysis import aggregate_results_by_cohort
        results = await aggregate_results_by_cohort(exp_id, db_cfg=db_cfg)

        # Convert to JSON-serializable
        return web.json_response({
            "status": "ok",
            "results": {
                cohort: {
                    "window_days": r["window_days"],
                    "variants": [
                        {
                            "variant_id": v.variant_id,
                            "variant_name": v.variant_name,
                            "sample_size": v.sample_size,
                            "question_reduction_rate": v.question_reduction_rate,
                            "p_value": v.p_value,
                            "outcome_status": v.outcome_status,
                            "cost_per_interaction": v.cost_per_interaction,
                        } for v in r.get("variants", [])
                    ]
                } for cohort, r in results.items()
            }
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def trigger_manual_reeval(request: web.Request) -> web.Response:
    try:
        user_id = int(request.match_info["user_id"])
        db_cfg = request.app["db_cfg"]

        from src.father.selfimprove.cohort_registry import re_evaluate_user_cohort
        new_cohort = await re_evaluate_user_cohort(user_id, db_cfg)

        return web.json_response({"status": "ok", "new_cohort": new_cohort})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
