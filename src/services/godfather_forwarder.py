from __future__ import annotations

import logging
from datetime import datetime, timezone

from aiohttp import web
from sqlalchemy import select

from src.database import get_godfather_sessionmaker, get_sessionmaker
from src.models.father import BotRegistry, DailyReport, FeatureRequest
from src.models.godfather import FatherRegistry
from src.models.godfather import FeatureRequestLog as GFFeatureRequestLog
from src.models.godfather import SystemReport as GFSystemReport
from src.services.godfather_client import (
    post_feature_request,
    post_system_report,
)

logger = logging.getLogger(__name__)

_godfather_api_url: str = "http://127.0.0.1:8002"
_godfather_api_key: str = ""


def _load_config(app: web.Application) -> None:
    global _godfather_api_url, _godfather_api_key
    from src.config import load_config

    cfg = load_config(app.get("_bot_id", "config"))
    gf = getattr(cfg, "godfather", None)
    if gf:
        _godfather_api_url = getattr(gf, "api_url", _godfather_api_url)
        _godfather_api_key = getattr(gf, "api_key", _godfather_api_key)


async def _aggregate_system_report(
    sm,
) -> dict:
    async with sm() as session:
        bot_result = await session.execute(select(BotRegistry))
        bots = bot_result.scalars().all()
        total_bots = len(bots)
        active_bots = sum(1 for b in bots if b.is_active)

        report_result = await session.execute(
            select(DailyReport).order_by(DailyReport.report_date.desc()).limit(100)
        )
        reports = report_result.scalars().all()
        total_appointments = sum(r.total_appointments for r in reports)
        total_revenue = sum(r.revenue for r in reports)

    return {
        "father_id": "father1",
        "total_bots": total_bots,
        "active_bots": active_bots,
        "total_appointments": total_appointments,
        "total_revenue": total_revenue,
        "total_clients": 0,
        "trends": "",
    }


async def _insert_system_report_db(db_cfg, data: dict) -> bool:
    try:
        gf_sm = get_godfather_sessionmaker(db_cfg)
        async with gf_sm() as session:
            father_id = data["father_id"]
            existing = await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == father_id)
            )
            reg = existing.scalar_one_or_none()
            if not reg:
                import hashlib
                import os

                master_key = os.environ.get("BOT_MASTER_KEY", "")
                reg = FatherRegistry(
                    father_id=father_id,
                    name=father_id,
                    api_key_hash=hashlib.sha256(master_key.encode()).hexdigest()
                    if master_key
                    else "",
                    status="active",
                )
                session.add(reg)
            reg.child_bot_count = data.get("total_bots", 0)
            reg.last_report_at = datetime.now(timezone.utc)
            report = GFSystemReport(
                father_id=father_id,
                report_date=datetime.now(timezone.utc),
                total_bots=data["total_bots"],
                active_bots=data["active_bots"],
                total_appointments=data["total_appointments"],
                total_revenue=data["total_revenue"],
                total_clients=data["total_clients"],
                trends=data.get("trends", ""),
            )
            session.add(report)
            await session.commit()
        return True
    except Exception:
        logger.exception("DB fallback for system report failed")
        return False


async def _insert_feature_request_db(db_cfg, data: dict) -> bool:
    try:
        gf_sm = get_godfather_sessionmaker(db_cfg)
        async with gf_sm() as session:
            fr = GFFeatureRequestLog(
                father_bot_id=data["father_id"],
                child_bot_id=data["child_id"],
                request_type=data["request_type"],
                description=data.get("description", ""),
                template=data.get("template", ""),
            )
            session.add(fr)
            await session.commit()
        return True
    except Exception:
        logger.exception("DB fallback for feature request failed")
        return False


async def forward_system_report(app: web.Application) -> dict:
    _load_config(app)
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return {"success": False, "error": "no db config"}

    sm = get_sessionmaker(db_cfg)
    data = await _aggregate_system_report(sm)

    if await post_system_report(_godfather_api_url, _godfather_api_key, data):
        return {"method": "api", "success": True}

    if await _insert_system_report_db(db_cfg, data):
        return {"method": "db", "success": True}

    return {"method": "none", "success": False, "error": "api and db both failed"}


async def forward_pending_feature_requests(
    app: web.Application,
) -> list[dict]:
    _load_config(app)
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return []

    sm = get_sessionmaker(db_cfg)
    results: list[dict] = []

    async with sm() as session:
        registry_result = await session.execute(
            select(BotRegistry.bot_id, BotRegistry.template)
        )
        templates = {row[0]: row[1] or "" for row in registry_result.all()}

        result = await session.execute(
            select(FeatureRequest).where(FeatureRequest.is_sent_to_godfather.is_(False))
        )
        pending = result.scalars().all()

        for fr in pending:
            data = {
                "father_id": "father1",
                "child_id": fr.child_bot_id,
                "request_type": fr.request_type,
                "description": fr.description,
                "template": templates.get(fr.child_bot_id, ""),
            }

            sent = await post_feature_request(_godfather_api_url, _godfather_api_key, data)
            if not sent:
                sent = await _insert_feature_request_db(db_cfg, data)

            if sent:
                fr.is_sent_to_godfather = True
                results.append({"id": fr.id, "success": True, "method": "api" if sent else "db"})
            else:
                results.append({"id": fr.id, "success": False})

        await session.commit()

    return results
