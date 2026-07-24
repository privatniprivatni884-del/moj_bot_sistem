from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from aiohttp import web
from sqlalchemy import select

from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.models.godfather import FatherRegistry, SystemReport

routes = web.RouteTableDef()


@routes.get("/api/fathers")
@require_auth
async def list_fathers(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).order_by(FatherRegistry.created_at.desc())
        )
        fathers = result.scalars().all()

    data = [
        {
            "father_id": f.father_id,
            "name": f.name,
            "status": f.status,
            "is_active": f.is_active,
            "child_bot_count": f.child_bot_count,
            "last_report_at": f.last_report_at.isoformat() if f.last_report_at else None,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in fathers
    ]

    return web.json_response({"fathers": data, "count": len(data)})


@routes.post("/api/register-father")
@require_auth
async def register_father(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    father_id = data.get("father_id", "").strip()
    name = data.get("name", "").strip()
    api_key = data.get("api_key", "").strip()

    if not father_id or not api_key:
        return web.json_response(
            {"error": "missing required fields: father_id, api_key"}, status=400
        )

    api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()

        if father:
            father.api_key_hash = api_key_hash
            father.name = name
            father.status = "active"
            father.is_active = True
            father.last_report_at = datetime.now(timezone.utc)
        else:
            father = FatherRegistry(
                father_id=father_id,
                name=name,
                api_key_hash=api_key_hash,
                status="active",
                last_report_at=datetime.now(timezone.utc),
            )
            session.add(father)

        await session.commit()

    return web.json_response({"status": "registered", "father_id": father_id})


@routes.post("/api/system-report")
@require_auth
async def receive_system_report(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    father_id = data.get("father_id", "").strip()
    if not father_id:
        return web.json_response({"error": "missing father_id"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        father = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        if not father.scalar_one_or_none():
            return web.json_response({"error": "father not registered"}, status=404)

        report = SystemReport(
            father_id=father_id,
            report_date=datetime.now(timezone.utc),
            total_bots=data.get("total_bots", 0),
            active_bots=data.get("active_bots", 0),
            total_appointments=data.get("total_appointments", 0),
            total_revenue=data.get("total_revenue", 0.0),
            total_clients=data.get("total_clients", 0),
            trends=data.get("trends", ""),
        )
        session.add(report)

        father_reg = father.scalar_one()
        father_reg.last_report_at = datetime.now(timezone.utc)
        await session.commit()

    return web.json_response({"status": "report_received", "father_id": father_id})


@routes.post("/api/fathers/{father_id}/toggle")
@require_auth
async def toggle_father(request: web.Request) -> web.Response:
    father_id = request.match_info.get("father_id", "").strip()
    if not father_id:
        return web.json_response({"error": "missing father_id"}, status=400)

    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    new_status = data.get("status", "").strip().lower()
    if new_status not in ("active", "inactive", "suspended"):
        return web.json_response({"error": "invalid status"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return web.json_response({"error": "father not found"}, status=404)

        father.status = new_status
        father.is_active = new_status == "active"
        await session.commit()

    return web.json_response(
        {
            "status": "updated",
            "father_id": father_id,
            "new_status": new_status,
        }
    )
