"""End-to-end integration tests for the KB review dashboard API (SI-3 v2 Tasks 13/15)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from aiohttp import web
from sqlalchemy import select

from src.config import DatabaseConfig
from src.models.father import KBQualityGateLog, KBReviewAudit, ProactiveKBQueue

API_KEY = "e2e-dashboard-key"


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")


def _make_app(app_db, db_cfg, monkeypatch) -> web.Application:
    from src.father.routes.kb_review import routes

    monkeypatch.setattr("src.father.routes.kb_review.get_sessionmaker", lambda _cfg: app_db.sm)
    app = web.Application()
    app.add_routes(routes)
    app["db_cfg"] = db_cfg
    return app


async def _seed_queue(app_db, **kwargs) -> int:
    async with app_db.sm() as session:
        item = ProactiveKBQueue(
            bot_id=kwargs.get("bot_id", "bot-e2e-dash"),
            question_text=kwargs.get("question_text", "koliko kosta bojenje?"),
            normalized_question=kwargs.get("normalized_question", "sr:price:koliko kosta bojenje"),
            intent=kwargs.get("intent", "price"),
            language=kwargs.get("language", "sr"),
            occurrence_count=kwargs.get("occurrence_count", 3),
            status=kwargs.get("status", "review"),
            confidence=kwargs.get("confidence", 0.5),
            generated_answer=kwargs.get("generated_answer", "Bojenje 1200 RSD"),
            quality_gate_result=kwargs.get("quality_gate_result", "pass"),
            quality_gate_score=kwargs.get("quality_gate_score", 0.85),
            review_sla_due=kwargs.get("review_sla_due"),
        )
        session.add(item)
        await session.commit()
    return item.id


@pytest.mark.asyncio
async def test_queue_list_pagination_and_status_filter(app_db, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(app_db, bot_id="bot-e2e-dash", status="review")
    await _seed_queue(
        app_db, bot_id="bot-e2e-dash-2", question_text="drugo pitanje?",
        normalized_question="sr:price:drugo pitanje", status="approved",
    )
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get(
            "/api/kb/queue", params={"bot_id": "bot-e2e-dash", "limit": "1"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 200
    data = await resp.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["bot_id"] == "bot-e2e-dash"
    assert data["limit"] == 1

    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp2 = await client.get(
            "/api/kb/queue", params={"status": "approved"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp2.status == 200
    data2 = await resp2.json()
    assert data2["total"] == 1
    assert data2["items"][0]["status"] == "approved"


@pytest.mark.asyncio
async def test_queue_item_detail_returns_gates_and_diff(app_db, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(app_db, bot_id="bot-e2e-dash")
    async with app_db.sm() as session:
        session.add(KBQualityGateLog(
            queue_entry_id=item_id, gate_name="completeness", gate_version="1.0",
            result="PASS", input_data={"answer_text": "Bojenje 1200 RSD", "intent": "price"},
            details={},
        ))
        await session.commit()
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get(f"/api/kb/queue/{item_id}", headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert data["item_id"] == item_id
    assert data["quality_gate_result"] == "pass"
    assert any(g["gate_name"] == "completeness" and g["result"] == "PASS" for g in data["quality_gates"])
    assert data["diff"]["old"] == "Bojenje 1200 RSD"


@pytest.mark.asyncio
async def test_review_approve_records_decision(app_db, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(app_db, bot_id="bot-e2e-dash", status="review")
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            f"/api/kb/queue/{item_id}/review",
            json={"action": "approve"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 200
    data = await resp.json()
    assert data["review_decision"] == "APPROVED"
    assert data["review_completed_at"] is not None
    async with app_db.sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one()
        assert item.review_decision == "APPROVED"
        assert item.review_completed_at is not None


@pytest.mark.asyncio
async def test_review_edit_writes_audit_row(app_db, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(app_db, bot_id="bot-e2e-dash", generated_answer="star odgovor")
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            f"/api/kb/queue/{item_id}/review",
            json={"action": "edit", "edited_answer": "Bojenje 1500 RSD", "comment": "novi cenovnik"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 200
    data = await resp.json()
    assert data["review_decision"] == "EDITED"
    assert data["review_diff"]["new"] == "Bojenje 1500 RSD"
    async with app_db.sm() as session:
        record = (await session.execute(
            select(KBReviewAudit).where(KBReviewAudit.queue_entry_id == item_id)
        )).scalar_one()
        assert record.action == "EDITED"
        assert record.new_values == {"answer": "Bojenje 1500 RSD"}
        assert record.comment == "novi cenovnik"
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one()
        assert item.generated_answer == "Bojenje 1500 RSD"


@pytest.mark.asyncio
async def test_bulk_review_approves_multiple(app_db, db_cfg, monkeypatch, aiohttp_client):
    first = await _seed_queue(app_db, bot_id="bot-e2e-dash")
    second = await _seed_queue(
        app_db, bot_id="bot-e2e-dash-2", question_text="q2?",
        normalized_question="sr:price:q2",
    )
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            "/api/kb/queue/bulk",
            json={"item_ids": [first, second], "action": "approve"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 200
    data = await resp.json()
    assert data["processed"] == 2
    async with app_db.sm() as session:
        decisions = (await session.execute(
            select(ProactiveKBQueue.review_decision).order_by(ProactiveKBQueue.id)
        )).scalars().all()
    assert decisions == ["APPROVED", "APPROVED"]


@pytest.mark.asyncio
async def test_stats_counts_and_sla(app_db, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(app_db, bot_id="bot-e2e-dash", status="review")
    await _seed_queue(
        app_db, bot_id="bot-e2e-dash-2", question_text="q2?",
        normalized_question="sr:price:q2", status="approved",
    )
    await _seed_queue(
        app_db, bot_id="bot-e2e-dash-3", question_text="q3?",
        normalized_question="sr:price:q3",
        review_sla_due=datetime.now(timezone.utc) + timedelta(hours=12),
    )
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/stats", headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert data["counts"]["review"] == 2
    assert data["counts"]["approved"] == 1
    assert data["total"] == 3
    assert data["sla"]["green"] >= 1
    assert data["sla"]["expired"] == 0


@pytest.mark.asyncio
async def test_queue_stream_emits_kb_queue_update(app_db, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(app_db, bot_id="bot-e2e-dash", status="review")
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/queue/stream", headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "text/event-stream"
    data = await asyncio.wait_for(resp.content.read(2048), timeout=5)
    assert b"event: kb_queue_update" in data
    assert b"data: " in data
    await resp.release()
    await client.close()


@pytest.mark.asyncio
async def test_queue_requires_auth(app_db, db_cfg, monkeypatch, aiohttp_client):
    app = _make_app(app_db, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    resp = await client.get("/api/kb/queue")
    assert resp.status == 401
