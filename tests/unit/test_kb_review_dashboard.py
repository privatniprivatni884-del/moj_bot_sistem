"""KB review dashboard API route tests (SI-3 v2 Task 9)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from aiohttp import web
from sqlalchemy import select

from src.config import DatabaseConfig
from src.models.father import KBReviewAudit, ProactiveKBQueue

API_KEY = "valid-key"


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


async def _seed_queue(sm, **kwargs) -> int:
    async with sm() as session:
        item = ProactiveKBQueue(
            bot_id=kwargs.get("bot_id", "bot-1"),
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


def _make_app(sm, db_cfg, monkeypatch) -> web.Application:
    from src.father.routes.kb_review import routes

    monkeypatch.setattr("src.father.routes.kb_review.get_sessionmaker", lambda _cfg: sm)
    app = web.Application()
    app.add_routes(routes)
    app["db_cfg"] = db_cfg
    return app


async def test_get_queue(sm, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/queue", headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert "items" in data
    assert data["total"] == 1
    assert data["items"][0]["bot_id"] == "bot-1"
    assert data["items"][0]["status"] == "review"


async def test_get_queue_requires_auth(sm, db_cfg, monkeypatch, aiohttp_client):
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    resp = await client.get("/api/kb/queue")
    assert resp.status == 401


async def test_get_queue_status_filter(sm, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(sm, bot_id="bot-1", status="review")
    await _seed_queue(sm, bot_id="bot-2", question_text="drugo pitanje?",
                       normalized_question="sr:price:drugo pitanje", status="approved")
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/queue", params={"status": "approved"},
                                headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert data["total"] == 1
    assert data["items"][0]["bot_id"] == "bot-2"


async def test_get_queue_bot_filter_and_limit(sm, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(sm, bot_id="bot-1")
    await _seed_queue(sm, bot_id="bot-1", question_text="q2?",
                       normalized_question="sr:price:q2", occurrence_count=2)
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/queue", params={"bot_id": "bot-1", "limit": "1"},
                                headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert data["total"] == 2
    assert len(data["items"]) == 1
    assert data["limit"] == 1


async def test_get_queue_item_detail(sm, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get(f"/api/kb/queue/{item_id}", headers={"X-API-Key": API_KEY})
    assert resp.status == 200
    data = await resp.json()
    assert data["item_id"] == item_id
    assert data["quality_gate_result"] == "pass"
    assert "quality_gates" in data
    assert data["diff"]["old"] == "Bojenje 1200 RSD"


async def test_get_queue_item_not_found(sm, db_cfg, monkeypatch, aiohttp_client):
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.get("/api/kb/queue/999", headers={"X-API-Key": API_KEY})
    assert resp.status == 404


async def test_review_edit_writes_audit(sm, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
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
    assert data["review_completed_at"] is not None
    assert data["review_diff"]["new"] == "Bojenje 1500 RSD"
    async with sm() as session:
        record = (await session.execute(
            select(KBReviewAudit).where(KBReviewAudit.queue_entry_id == item_id)
        )).scalar_one()
        assert record.action == "EDITED"
        assert record.new_values == {"answer": "Bojenje 1500 RSD"}
        assert record.comment == "novi cenovnik"


async def test_review_approve(sm, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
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


async def test_review_reject_and_requeue(sm, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            f"/api/kb/queue/{item_id}/review",
            json={"action": "reject"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 200
    assert (await resp.json())["review_decision"] == "REJECTED"


async def test_review_invalid_action(sm, db_cfg, monkeypatch, aiohttp_client):
    item_id = await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            f"/api/kb/queue/{item_id}/review",
            json={"action": "nonsense"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 400


async def test_bulk_actions(sm, db_cfg, monkeypatch, aiohttp_client):
    first = await _seed_queue(sm, bot_id="bot-1")
    second = await _seed_queue(sm, bot_id="bot-2", question_text="q2?",
                               normalized_question="sr:price:q2")
    app = _make_app(sm, db_cfg, monkeypatch)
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
    async with sm() as session:
        decisions = (await session.execute(
            select(ProactiveKBQueue.review_decision).order_by(ProactiveKBQueue.id)
        )).scalars().all()
    assert decisions == ["APPROVED", "APPROVED"]


async def test_bulk_invalid(sm, db_cfg, monkeypatch, aiohttp_client):
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    with patch.dict("os.environ", {"BOT_MASTER_KEY": API_KEY}):
        resp = await client.post(
            "/api/kb/queue/bulk",
            json={"item_ids": [1], "action": "nonsense"},
            headers={"X-API-Key": API_KEY},
        )
    assert resp.status == 400


async def test_stats_counts_and_sla(sm, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(sm, status="review")
    await _seed_queue(sm, status="approved", bot_id="bot-2", question_text="q2?",
                      normalized_question="sr:price:q2")
    await _seed_queue(
        sm, status="review", bot_id="bot-3", question_text="q3?",
        normalized_question="sr:price:q3",
        review_sla_due=datetime.now(timezone.utc) + timedelta(hours=12),
    )
    app = _make_app(sm, db_cfg, monkeypatch)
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


def test_stream_route_registered_not_shadowed():
    from src.father.routes.kb_review import routes

    registered = [(rd.method, rd.path) for rd in routes]
    assert ("GET", "/api/kb/queue/stream") in registered
    assert ("GET", "/api/kb/queue/{item_id}") in registered
    stream_index = registered.index(("GET", "/api/kb/queue/stream"))
    detail_index = registered.index(("GET", "/api/kb/queue/{item_id}"))
    assert stream_index < detail_index


async def test_sse_endpoint(sm, db_cfg, monkeypatch, aiohttp_client):
    await _seed_queue(sm)
    app = _make_app(sm, db_cfg, monkeypatch)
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


async def test_sse_endpoint_requires_auth(sm, db_cfg, monkeypatch, aiohttp_client):
    app = _make_app(sm, db_cfg, monkeypatch)
    client = await aiohttp_client(app)
    resp = await client.get("/api/kb/queue/stream")
    assert resp.status == 401


@pytest.fixture
def jinja_env():
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader

    templates_dir = Path(__file__).parent.parent.parent / "src" / "godfather" / "templates"
    return Environment(loader=FileSystemLoader(str(templates_dir)), enable_async=True)


async def test_tab_renders(sm, db_cfg, monkeypatch) -> None:
    """Godfather dashboard context (get_dashboard_data) includes KB queue stats."""
    await _seed_queue(sm, bot_id="bot-1", status="review")
    await _seed_queue(
        sm, bot_id="bot-2", status="approved",
        question_text="drugo pitanje?", normalized_question="sr:price:drugo pitanje",
    )

    from src.godfather.services import get_dashboard_data

    monkeypatch.setattr("src.godfather.services_reports.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.godfather.feature_requests.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.godfather.services_kb_review.get_sessionmaker", lambda _cfg: sm)

    ctx = await get_dashboard_data(db_cfg)
    assert "kb_queue_stats" in ctx
    assert ctx["kb_queue_stats"]["total"] == 2
    assert ctx["kb_queue_stats"]["counts"]["review"] == 1
    assert ctx["kb_queue_stats"]["counts"]["approved"] == 1


@pytest.mark.asyncio
async def test_kb_review_partial_renders(jinja_env) -> None:
    """kb_review_partial.html renders the queue table + modal include."""
    template = jinja_env.get_template("kb_review_partial.html")
    rendered = await template.render_async(
        {
            "bot_id": "test-bot",
            "items": [
                {
                    "item_id": 1,
                    "bot_id": "test-bot",
                    "question_text": "koliko kosta bojenje?",
                    "intent": "price",
                    "confidence": 0.85,
                    "quality_gate_result": "pass",
                    "status": "review",
                    "review_assignee_id": None,
                    "review_sla_due": None,
                    "sla_status": "green",
                }
            ],
            "total": 1,
            "limit": 50,
            "offset": 0,
            "page_params": "limit=50",
            "stats": {
                "counts": {"review": 1, "approved": 0},
                "total": 1,
                "sla": {"green": 1, "yellow": 0, "red": 0, "expired": 0},
            },
            "statuses": ["pending", "review", "approved", "rejected", "failed"],
            "bots": ["test-bot"],
            "filter_status": None,
            "filter_bot_id": None,
        }
    )
    assert 'id="kb-queue-table"' in rendered
    assert "koliko kosta bojenje?" in rendered
    assert "price" in rendered
    assert 'id="kb-review-modal"' in rendered
