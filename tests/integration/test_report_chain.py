from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select

import src.config as config_mod
from src.godfather.routes.bots import routes as bots_routes
from src.godfather.telegram.handlers import cmd_reports
from src.models.father import BotRegistry, DailyReport
from src.models.godfather import FatherRegistry, SystemReport
from src.services.godfather_forwarder import forward_system_report
from tests.integration.conftest import MASTER_KEY_HEX, SqliteDbCfg, make_child_cfg


def _cfg_for(db_path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{db_path}",
    )


@pytest_asyncio.fixture
async def gf_server(app_db):
    # Seed mora u DVE transakcije: pisanje kroz dva ATTACH alias-a istog
    # sqlite fajla (father + godfather) u jednoj transakciji daje
    # "database is locked" (lock konflikt između alias handle-ova).
    async with app_db.sm() as session:
        session.add(
            BotRegistry(
                bot_id="frizer-01",
                token_encrypted="",
                owner_telegram_id=111,
                status="active",
                is_active=True,
            )
        )
        for rev, appt in ((2500.0, 3), (2500.0, 5)):
            session.add(
                DailyReport(
                    bot_id="frizer-01",
                    report_date=datetime.now(timezone.utc),
                    total_appointments=appt,
                    revenue=rev,
                )
            )
        await session.commit()

    async with app_db.sm() as session:
        session.add(FatherRegistry(father_id="father1", api_key_hash="", status="active"))
        await session.commit()

    gf_cfg = _cfg_for(app_db.path, "godfather")
    app_db.register(gf_cfg)
    # forward_system_report agregira kroz get_sessionmaker(father-cfg); registruj
    # father ključ na shared engine, inače dobije nov engine bez ATTACH šema.
    app_db.register(_cfg_for(app_db.path, "father"))

    app = web.Application()
    app.add_routes(bots_routes)
    app["db_cfg"] = gf_cfg
    client = TestClient(TestServer(app))
    await client.start_server()
    yield SimpleNamespace(client=client, sm=app_db.sm, gf_cfg=gf_cfg, path=app_db.path)
    await client.close()


@pytest.mark.asyncio
async def test_report_chain_api_and_404(gf_server, monkeypatch):
    headers = {"X-API-Key": MASTER_KEY_HEX}

    resp = await gf_server.client.post(
        "/api/system-report", json={"father_id": "ghost"}, headers=headers
    )
    assert resp.status == 404

    father_side_cfg = make_child_cfg(gf_server.path)
    father_side_cfg.godfather.api_url = str(gf_server.client.make_url("/")).rstrip("/")
    father_side_cfg.godfather.api_key = MASTER_KEY_HEX
    monkeypatch.setattr(config_mod, "load_config", lambda bot_id: father_side_cfg)

    fake_app = {"_bot_id": "frizer-01", "db_cfg": _cfg_for(gf_server.path, "father")}
    result = await forward_system_report(fake_app)

    assert result == {"method": "api", "success": True}

    async with gf_server.sm() as session:
        reports = (await session.execute(select(SystemReport))).scalars().all()
    assert len(reports) == 1
    r = reports[0]
    assert r.father_id == "father1"
    assert r.total_bots == 1
    assert r.active_bots == 1
    assert r.total_revenue == 5000.0
    assert r.total_appointments == 8


@pytest.mark.asyncio
async def test_cmd_reports_reads_report_from_gf_db(gf_server):
    async with gf_server.sm() as session:
        session.add(
            SystemReport(
                father_id="father1",
                report_date=datetime.now(timezone.utc),
                total_bots=2,
                active_bots=2,
                total_appointments=7,
                total_revenue=9000.0,
                total_clients=15,
                trends="rast",
            )
        )
        await session.commit()

    update = AsyncMock()
    update.effective_user.id = 42
    context = AsyncMock()
    context.application.bot_data = {"db_cfg": gf_server.gf_cfg, "owner_id": 42}
    context.args = []

    await cmd_reports(update, context)

    text = update.message.reply_text.call_args.args[0]
    digits = "".join(ch for ch in text if ch.isdigit())
    assert "9000" in digits
    assert "REPORT" in text.upper()
