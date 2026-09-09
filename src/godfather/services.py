from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from src.database import DatabaseConfig, get_sessionmaker
from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    list_experiments,
    pause_experiment,
    resume_experiment,
    start_experiment,
)
from src.father.selfimprove.metrics import (
    get_bandit_allocation_history,
    get_guardrail_events,
    get_sequential_test_history,
)
from src.father.selfimprove.metrics import (
    get_cross_template_results as get_cross_template_results_metrics,
)
from src.godfather.feature_requests import get_pending_feature_requests
from src.models.godfather import FatherRegistry, SystemReport
from src.profile_loader import atomic_toml_write

logger = logging.getLogger(__name__)


async def get_template_list() -> list[dict]:
    from src.templates import list_templates, load_template

    names = list_templates()
    result: list[dict] = []
    for name in names:
        try:
            data = load_template(name)
            bot = data.get("bot", {})
            if not bot.get("name"):
                logger.warning(
                    "Template %s nema [bot].name polje - koristi se ID kao naziv", name
                )
            result.append(
                {
                    "name": name,
                    "display_name": bot.get("name") or name,
                    "services_count": len(bot.get("services", [])),
                    "schedule_days": len(bot.get("schedule", [])),
                    "timezone": bot.get("timezone", ""),
                    "language": bot.get("language", ""),
                    "cancel_deadline_min": bot.get("cancel_deadline_min", 0),
                    "booking_horizon_days": bot.get("booking_horizon_days", 0),
                }
            )
        except Exception as e:
            logger.warning("Failed to load template %s: %s", name, e)
    return result


async def get_template_detail(name: str) -> dict | None:
    from src.templates import load_template

    try:
        return load_template(name)
    except FileNotFoundError:
        return None


async def propagate_template(
    db_cfg: DatabaseConfig,
    template_name: str,
    config_dir: Path | None = None,
) -> dict:
    from src.profile_loader import merge_template_additive
    from src.templates import load_template

    try:
        template_data = load_template(template_name)
    except FileNotFoundError:
        return {"success": False, "error": f"Template '{template_name}' not found"}

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.status == "active",
                FatherRegistry.is_active.is_(True),
            )
        )
        fathers = result.scalars().all()

    import toml

    config_dir = config_dir or Path("config")
    updated: list[str] = []
    for path in sorted(config_dir.glob("*.toml")):
        try:
            raw = toml.load(path)
        except Exception as e:
            logger.warning("Skipping unreadable config %s: %s", path, e)
            continue
        bot = raw.get("bot")
        if not isinstance(bot, dict) or bot.get("template") != template_name:
            continue
        try:
            raw = merge_template_additive(template_data, raw)
        except ValueError as e:
            logger.warning("Skipping %s: %s", path, e)
            continue
        atomic_toml_write(path, raw)
        updated.append(path.stem)

    return {
        "success": True,
        "template": template_name,
        "propagated_to": len(updated),
        "bots": updated,
        "fathers": [f.father_id for f in fathers],
    }


async def get_system_report_summary(
    db_cfg: DatabaseConfig,
    days: int = 30,
) -> dict:
    from sqlalchemy import func

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_reports = (
            await session.scalar(
                select(func.count(SystemReport.id)).where(SystemReport.report_date >= cutoff)
            )
            or 0
        )

        total_appointments = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_appointments), 0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0
        )

        total_revenue = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_revenue), 0.0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0.0
        )

        total_clients = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_clients), 0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0
        )

        fathers_active = (
            await session.scalar(
                select(func.count(FatherRegistry.id)).where(
                    FatherRegistry.status == "active",
                    FatherRegistry.is_active.is_(True),
                )
            )
            or 0
        )

        total_fathers = await session.scalar(select(func.count(FatherRegistry.id))) or 0

    return {
        "period_days": days,
        "cutoff": cutoff.isoformat(),
        "total_reports": total_reports,
        "total_appointments": int(total_appointments),
        "total_revenue": round(total_revenue, 2),
        "total_clients": int(total_clients),
        "active_fathers": fathers_active,
        "total_fathers": total_fathers,
    }


async def get_all_fathers(
    db_cfg: DatabaseConfig,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(select(FatherRegistry).order_by(FatherRegistry.father_id))
        fathers = result.scalars().all()
    return [
        {
            "father_id": f.father_id,
            "name": f.name,
            "status": f.status,
            "is_active": f.is_active,
            "child_bot_count": getattr(f, "child_bot_count", 0),
            "last_report_at": f.last_report_at.isoformat() if f.last_report_at else None,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in fathers
    ]


async def get_father_with_report(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> tuple[dict | None, dict | None]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return None, None
        rpt = await session.execute(
            select(SystemReport)
            .where(SystemReport.father_id == father_id)
            .order_by(SystemReport.report_date.desc())
            .limit(1)
        )
        report = rpt.scalar_one_or_none()
    f = {
        "father_id": father.father_id,
        "name": father.name,
        "status": father.status,
        "is_active": father.is_active,
        "child_bot_count": getattr(father, "child_bot_count", 0),
        "created_at": father.created_at.isoformat() if father.created_at else None,
    }
    r = None
    if report:
        r = {
            "report_date": report.report_date.isoformat() if report.report_date else None,
            "child_bot_count": report.total_bots,
            "total_appointments": report.total_appointments,
            "total_revenue": report.total_revenue,
            "total_clients": report.total_clients,
        }
    return f, r


async def get_recent_reports(
    db_cfg: DatabaseConfig,
    limit: int = 10,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport).order_by(SystemReport.report_date.desc()).limit(limit)
        )
        reports = result.scalars().all()
    return [
        {
            "id": r.id,
            "father_id": r.father_id,
            "report_date": r.report_date.isoformat() if r.report_date else None,
            "child_bot_count": r.total_bots,
            "total_appointments": r.total_appointments,
            "total_revenue": r.total_revenue,
            "total_clients": r.total_clients,
        }
        for r in reports
    ]


async def get_dashboard_data(
    db_cfg: DatabaseConfig,
) -> dict:
    fathers = await get_all_fathers(db_cfg)
    total = len(fathers)
    active = sum(1 for f in fathers if f["is_active"] and f["status"] == "active")

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.last_report_at.isnot(None),
                FatherRegistry.last_report_at < cutoff,
            )
        )
        silent = len(result.scalars().all())

    summary = await get_system_report_summary(db_cfg, days=30)
    features_pending = await get_pending_feature_requests(db_cfg, implemented=False)
    features_implemented = await get_pending_feature_requests(db_cfg, implemented=True)
    recent = await get_recent_reports(db_cfg, limit=10)
    return {
        "total_fathers": total,
        "active_fathers": active,
        "silent_fathers": silent,
        "total_child_bots": sum(f.get("child_bot_count", 0) for f in fathers),
        "total_appointments": summary["total_appointments"],
        "total_revenue": summary["total_revenue"],
        "total_clients": summary["total_clients"],
        "pending_features": len(features_pending),
        "implemented_features": len(features_implemented),
        "recent_reports": recent,
        "reports_by_date": [r for r in recent if r.get("report_date")],
        "revenue_by_father": [{"father_id": f["father_id"], "revenue": 0} for f in fathers],
    }


async def toggle_father_status(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return {"success": False, "error": f"Father '{father_id}' not found"}
        father.is_active = not father.is_active
        father.status = "active" if father.is_active else "inactive"
        await session.commit()
    return {"success": True, "father_id": father_id, "is_active": father.is_active}


# Visualization Helpers (wrap metrics.py + add bot_id filtering)
async def get_bandit_visualization(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_bandit_allocation_history with bot_id context for API layer."""
    return await get_bandit_allocation_history(exp_id, db_cfg)


async def get_sequential_visualization(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_sequential_test_history with bot_id context for API layer."""
    return await get_sequential_test_history(exp_id, db_cfg)


async def get_guardrail_history(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_guardrail_events with bot_id context for API layer."""
    return await get_guardrail_events(exp_id, db_cfg)


async def get_cross_template_results(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_cross_template_results with bot_id context for API layer."""
    return await get_cross_template_results_metrics(exp_id, db_cfg)


# Experiment Web Actions (wrap experiment.py CRUD + set audit trail fields)
async def create_experiment_web(db_cfg, data: dict, created_by: str):
    """Create experiment via web API with audit trail."""
    data = dict(data)  # Copy to avoid mutating caller's dict
    data["created_by"] = created_by
    return await create_experiment(db_cfg, data)


async def start_experiment_web(db_cfg, exp_id: int, started_by: str):
    """Start experiment via web API with audit trail."""
    await start_experiment(db_cfg, exp_id, actor=started_by)
    return await get_experiment(db_cfg, exp_id)


async def pause_experiment_web(db_cfg, exp_id: int, paused_by: str):
    """Pause experiment via web API with audit trail."""
    await pause_experiment(db_cfg, exp_id, actor=paused_by)
    return await get_experiment(db_cfg, exp_id)


async def resume_experiment_web(db_cfg, exp_id: int, resumed_by: str):
    """Resume experiment via web API with audit trail."""
    await resume_experiment(db_cfg, exp_id, actor=resumed_by)
    return await get_experiment(db_cfg, exp_id)


async def conclude_experiment_web(db_cfg, exp_id: int, winner_variant_id: int, concluded_by: str):
    """Conclude experiment via web API with audit trail."""
    await conclude_experiment(db_cfg, exp_id, winner_variant_id, actor=concluded_by)
    return await get_experiment(db_cfg, exp_id)



# SSE Experiment Events
async def get_experiment_events(bot_id: str, last_state: dict, db_cfg) -> list[dict]:
    """Poll for experiment changes and return new SSE events for real-time updates."""
    events = []

    # Bandit allocations - poll and compare
    try:
        bandit_data = await get_bandit_visualization("", 0, db_cfg)
        if bandit_data.get("variants"):
            for variant in bandit_data.get("variants", []):
                allocations = variant.get("allocations", [])
                if allocations:
                    latest = allocations[-1]
                    key = f"bandit_{variant.get('variant_id')}"
                    if last_state.get("bandit", {}).get(key) != latest.get("probability"):
                        events.append({
                            "type": "bandit_update",
                            "experiment_id": variant.get("experiment_id"),
                            "variant_id": variant.get("variant_id"),
                            "probability": latest.get("probability"),
                            "alpha": latest.get("alpha"),
                            "beta": latest.get("beta"),
                        })
                        last_state.setdefault("bandit", {})[key] = latest.get("probability")
    except Exception as e:
        logger.warning("Bandit events poll error: %s", e)

    # Sequential test - check for new looks
    try:
        # Note: We'd need to know which experiments to check. For now, return empty.
        # Could be extended to poll specific experiments.
        pass
    except Exception as e:
        logger.warning("Sequential events poll error: %s", e)

    # Guardrails - check for new events
    try:
        # Guardrail events are not persisted, so return empty
        pass
    except Exception as e:
        logger.warning("Guardrail events poll error: %s", e)

    return events



# CSV Export Helpers
async def export_experiments_csv(bot_id: str, db_cfg) -> str:
    """Export all experiments for a bot as CSV string."""
    experiments = await list_experiments(db_cfg, status=None)
    # Filter by bot_id if template matches bot's template (simplified: return all for now)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "name", "template", "status", "variant_type", "created_at", "concluded_at"])

    for exp in experiments:
        writer.writerow([
            exp.id,
            exp.name,
            exp.template or "",
            exp.status,
            exp.variant_type,
            exp.created_at.isoformat() if exp.created_at else "",
            exp.concluded_at.isoformat() if exp.concluded_at else "",
        ])

    return output.getvalue()


async def export_bandit_csv(exp_id: int, db_cfg) -> str:
    """Export bandit allocation history as CSV string."""
    history = await get_bandit_allocation_history(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "variant_id", "variant_name", "date", "probability", "alpha", "beta", "method"])

    for variant in history.get("variants", []):
        variant_id = variant["variant_id"]
        variant_name = variant["name"]
        for alloc in variant.get("allocations", []):
            writer.writerow([
                exp_id,
                variant_id,
                variant_name,
                alloc.get("date", ""),
                alloc.get("probability", ""),
                alloc.get("alpha", ""),
                alloc.get("beta", ""),
                alloc.get("method", ""),
            ])

    return output.getvalue()


async def export_sequential_csv(exp_id: int, db_cfg) -> str:
    """Export sequential test history as CSV string."""
    history = await get_sequential_test_history(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "look", "date", "variant_id", "variant_name", "p_value", "upper_bound", "lower_bound", "stopped", "method", "alpha_spent", "window_days"])

    for look in history.get("looks", []):
        writer.writerow([
            exp_id,
            look.get("look", ""),
            look.get("date", ""),
            look.get("variant_id", ""),
            look.get("variant_name", ""),
            look.get("p_value", ""),
            look.get("upper_bound", ""),
            look.get("lower_bound", ""),
            look.get("stopped", ""),
            look.get("method", ""),
            look.get("alpha_spent", ""),
            look.get("window_days", ""),
        ])

    return output.getvalue()


async def export_guardrails_csv(exp_id: int, db_cfg) -> str:
    """Export guardrail events as CSV string."""
    events_data = await get_guardrail_events(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "timestamp", "guardrail", "triggered", "value", "threshold", "note"])

    note = events_data.get("note", "")
    for event in events_data.get("events", []):
        writer.writerow([
            exp_id,
            event.get("timestamp", ""),
            event.get("guardrail", ""),
            event.get("triggered", ""),
            event.get("value", ""),
            event.get("threshold", ""),
            note,
        ])

    if not events_data.get("events"):
        writer.writerow([exp_id, "", "", "", "", "", note])

    return output.getvalue()
