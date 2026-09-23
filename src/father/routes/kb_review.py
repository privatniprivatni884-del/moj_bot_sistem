"""KB Review API endpoints."""

from __future__ import annotations

import asyncio
import json

from aiohttp import web
from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.observability import metrics
from src.father.routes import routes
from src.father.selfimprove.kb_review import (
    build_digest,
    complete_review,
    compute_review_diff,
    get_sla_status,
    review_approve,
    review_reject,
)
from src.father.selfimprove.proactive_kb_support import _get_owner_by_bot_id
from src.models.child import KnowledgeBase
from src.models.father import KBQualityGateLog, ProactiveKBQueue


@routes.post("/api/kb-review/{item_id}")
@require_auth
async def kb_review_handler(request: web.Request) -> web.Response:
    """Handle review approve/reject actions."""
    item_id = int(request.match_info["item_id"])
    data = await request.json()
    action = data.get("action")
    edited = data.get("edited_answer")
    db_cfg = request.app["db_cfg"]

    if action == "approve":
        status = await review_approve(db_cfg, item_id, edited_answer=edited)
    elif action == "reject":
        status = await review_reject(db_cfg, item_id)
    else:
        return web.json_response({"error": "invalid action"}, status=400)
    return web.json_response({"status": status})


@routes.get("/api/kb-review/pending")
@require_auth
async def kb_review_pending(request: web.Request) -> web.Response:
    """Get all pending review items."""
    db_cfg = request.app["db_cfg"]
    digest = await build_digest(db_cfg)
    return web.json_response(digest)


@routes.get("/api/kb-review/stats")
@require_auth
async def kb_review_stats(request: web.Request) -> web.Response:
    """Get review queue statistics."""
    db_cfg = request.app["db_cfg"]
    digest = await build_digest(db_cfg)
    return web.json_response(digest["stats"])


_ACTION_DECISION = {
    "approve": "APPROVED",
    "edit": "EDITED",
    "reject": "REJECTED",
    "requeue": "REQUEUED",
}


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _queue_item_payload(item: ProactiveKBQueue) -> dict:
    return {
        "item_id": item.id,
        "bot_id": item.bot_id,
        "question_text": item.question_text,
        "normalized_question": item.normalized_question,
        "intent": item.intent,
        "language": item.language,
        "status": item.status,
        "occurrence_count": item.occurrence_count,
        "confidence": item.confidence,
        "calibrated_confidence": item.calibrated_confidence,
        "confidence_dims": item.confidence_dims,
        "generated_answer": item.generated_answer,
        "template": item.template,
        "quality_gate_result": item.quality_gate_result,
        "quality_gate_score": item.quality_gate_score,
        "review_assignee_id": item.review_assignee_id,
        "review_sla_due": _iso(item.review_sla_due),
        "review_started_at": _iso(item.review_started_at),
        "review_completed_at": _iso(item.review_completed_at),
        "review_decision": item.review_decision,
        "review_diff": item.review_diff,
        "created_at": _iso(item.created_at),
    }


async def _queue_counts(db_cfg) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (await session.execute(
            select(ProactiveKBQueue.status, func.count()).group_by(ProactiveKBQueue.status)
        )).all()
    return {status: count for status, count in rows}


@routes.get("/api/kb/queue")
@require_auth
async def kb_dashboard_queue(request: web.Request) -> web.Response:
    """Paginated, filterable review queue."""
    db_cfg = request.app["db_cfg"]
    status = request.query.get("status")
    bot_id = request.query.get("bot_id")
    try:
        limit = min(int(request.query.get("limit", 50)), 200)
        offset = max(int(request.query.get("offset", 0)), 0)
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid limit/offset"}, status=400)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        stmt = select(ProactiveKBQueue)
        if status:
            stmt = stmt.where(ProactiveKBQueue.status == status)
        if bot_id:
            stmt = stmt.where(ProactiveKBQueue.bot_id == bot_id)
        total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        items = (await session.execute(
            stmt.order_by(ProactiveKBQueue.created_at.desc()).limit(limit).offset(offset)
        )).scalars().all()
    return web.json_response({
        "items": [_queue_item_payload(i) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    })


@routes.get("/api/kb/queue/stream")
@require_auth
async def kb_dashboard_queue_stream(request: web.Request) -> web.StreamResponse:
    """SSE endpoint broadcasting kb_queue_update events with queue counts."""
    db_cfg = request.app["db_cfg"]
    response = web.StreamResponse()
    response.headers["Content-Type"] = "text/event-stream"
    response.headers["Cache-Control"] = "no-cache"
    await response.prepare(request)
    try:
        while True:
            counts = await _queue_counts(db_cfg)
            payload = json.dumps({"counts": counts})
            await response.write(f"event: kb_queue_update\ndata: {payload}\n\n".encode())
            await asyncio.sleep(15)
    except (asyncio.CancelledError, ConnectionResetError, RuntimeError):
        pass
    return response


@routes.get("/api/kb/queue/{item_id}")
@require_auth
async def kb_dashboard_queue_item(request: web.Request) -> web.Response:
    """Item details + quality gates + diff."""
    db_cfg = request.app["db_cfg"]
    try:
        item_id = int(request.match_info["item_id"])
    except ValueError:
        return web.json_response({"error": "invalid item_id"}, status=400)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()
        if item is None:
            return web.json_response({"error": "not found"}, status=404)
        gates = (await session.execute(
            select(KBQualityGateLog).where(KBQualityGateLog.queue_entry_id == item.id)
        )).scalars().all()

    payload = _queue_item_payload(item)
    payload["quality_gates"] = [
        {
            "gate_name": g.gate_name,
            "result": g.result,
            "score": g.score,
            "threshold": g.threshold,
            "evaluated_at": _iso(g.evaluated_at),
        }
        for g in gates
    ]
    diff = item.review_diff or compute_review_diff(
        item.generated_answer, item.generated_answer, item.review_decision or "PENDING"
    )
    payload["diff"] = diff
    return web.json_response(payload)


@routes.post("/api/kb/queue/{item_id}/review")
@require_auth
async def kb_dashboard_review(request: web.Request) -> web.Response:
    """Record a review decision on a single queue item."""
    db_cfg = request.app["db_cfg"]
    try:
        item_id = int(request.match_info["item_id"])
    except ValueError:
        return web.json_response({"error": "invalid item_id"}, status=400)
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    action = data.get("action")
    decision = _ACTION_DECISION.get(action)
    if decision is None:
        return web.json_response({"error": "invalid action"}, status=400)
    comment = data.get("comment")
    edited_answer = data.get("edited_answer")

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()
        if item is None:
            return web.json_response({"error": "not found"}, status=404)

        if action == "edit":
            if not edited_answer:
                return web.json_response({"error": "edited_answer required for edit"}, status=400)
            old_answer = item.generated_answer
            complete_review(
                item, decision, session=session,
                old_answer=old_answer, new_answer=edited_answer, comment=comment,
            )
            item.generated_answer = edited_answer
            item.review_diff = compute_review_diff(old_answer, edited_answer, decision)
        elif action == "approve":
            answer = edited_answer or item.generated_answer or ""
            owner = await _get_owner_by_bot_id(item.bot_id, session)
            if owner and answer:
                session.add(KnowledgeBase(
                    owner_id=owner.id, question=item.question_text, answer=answer,
                    answered=True, proactive_source=True, confidence=item.confidence,
                    template=item.template, source_question_id=item.id,
                ))
            item.status = "approved"
            item.reviewed_by = "dashboard"
            item.reviewed_at = func.now()
            complete_review(
                item, decision, session=session,
                old_answer=item.generated_answer, new_answer=answer, comment=comment,
            )
        else:
            complete_review(item, decision, session=session, comment=comment)
        await session.commit()
    return web.json_response(_queue_item_payload(item))


@routes.post("/api/kb/queue/bulk")
@require_auth
async def kb_dashboard_bulk(request: web.Request) -> web.Response:
    """Apply a bulk action across multiple queue items."""
    db_cfg = request.app["db_cfg"]
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    action = data.get("action")
    decision = _ACTION_DECISION.get(action)
    item_ids = data.get("item_ids") or []
    if decision is None or not item_ids:
        return web.json_response({"error": "invalid action or item_ids"}, status=400)
    comment = data.get("comment")
    edited_answer = data.get("edited_answer")

    sm = get_sessionmaker(db_cfg)
    results = []
    async with sm() as session:
        for raw_id in item_ids:
            try:
                item_id = int(raw_id)
            except (TypeError, ValueError):
                results.append({"item_id": raw_id, "status": "invalid"})
                continue
            item = (await session.execute(
                select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
            )).scalar_one_or_none()
            if item is None:
                results.append({"item_id": item_id, "status": "not_found"})
                continue
            if action == "edit":
                if not edited_answer:
                    return web.json_response({"error": "edited_answer required for edit"}, status=400)
                old_answer = item.generated_answer
                complete_review(
                    item, decision, session=session,
                    old_answer=old_answer, new_answer=edited_answer, comment=comment,
                )
                item.generated_answer = edited_answer
                item.review_diff = compute_review_diff(old_answer, edited_answer, decision)
            else:
                complete_review(item, decision, session=session, comment=comment)
            results.append({"item_id": item_id, "status": decision})
        await session.commit()
    return web.json_response({"processed": len(results), "results": results})


@routes.get("/api/kb/stats")
@require_auth
async def kb_dashboard_stats(request: web.Request) -> web.Response:
    """Counts by status + SLA compliance."""
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (await session.execute(
            select(ProactiveKBQueue.status, func.count()).group_by(ProactiveKBQueue.status)
        )).all()
        counts = {status: count for status, count in rows}
        if metrics.metric_enabled():
            metrics.queue_depth.labels(queue_name="kb_review").set(sum(counts.values()))
        sla_items = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.review_sla_due.isnot(None))
        )).scalars().all()
    sla = {"green": 0, "yellow": 0, "red": 0, "expired": 0}
    for item in sla_items:
        key = get_sla_status(item.review_sla_due)
        sla[key] = sla.get(key, 0) + 1
    return web.json_response({
        "counts": counts,
        "total": sum(counts.values()),
        "sla": sla,
    })
