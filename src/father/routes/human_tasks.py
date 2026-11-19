# src/father/routes/human_tasks.py
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from aiohttp import web
from aiohttp_sse import sse_response

from src.father.auth import require_auth
from src.father.botops.human_queue import HumanQueue
from src.father.routes import routes
from src.models.father.human_queue_models import HumanTask, TaskPriority, TaskStatus

logger = logging.getLogger(__name__)


def _task_to_dict(task: HumanTask) -> dict:
    return {
        "id": task.id,
        "bot_id": task.bot_id,
        "title": task.title,
        "description": task.description,
        "priority": task.priority.value,
        "status": task.status.value,
        "source": task.source,
        "source_ref": task.source_ref,
        "assignee_id": task.assignee_id,
        "assignee_type": task.assignee_type,
        "payload": task.payload,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "resolved_at": task.resolved_at.isoformat() if task.resolved_at else None,
        "closed_at": task.closed_at.isoformat() if task.closed_at else None,
    }


@routes.get("/api/human-tasks")
@require_auth
async def list_human_tasks(request: web.Request) -> web.Response:
    """List human tasks with optional filters."""
    try:
        human_queue: HumanQueue = request.app.get("human_queue")
        if not human_queue:
            return web.json_response({"error": "Human queue not initialized"}, status=503)

        bot_id = request.query.get("bot_id")
        status = request.query.get("status")
        assignee_id = request.query.get("assignee_id")
        limit = int(request.query.get("limit", "50"))

        task_status = TaskStatus(status) if status else None
        assignee_id_int = int(assignee_id) if assignee_id else None

        tasks = await human_queue.get_tasks(
            bot_id=bot_id,
            status=task_status,
            assignee_id=assignee_id_int,
            limit=limit,
        )

        return web.json_response({
            "tasks": [_task_to_dict(t) for t in tasks],
            "total": len(tasks),
        })
    except ValueError as e:
        return web.json_response({"error": f"Invalid parameter: {e}"}, status=400)
    except Exception as e:
        logger.exception("Error listing human tasks")
        return web.json_response({"error": str(e)}, status=500)


@routes.post("/api/human-tasks")
@require_auth
async def create_human_task(request: web.Request) -> web.Response:
    """Create a new human task manually."""
    try:
        human_queue: HumanQueue = request.app.get("human_queue")
        if not human_queue:
            return web.json_response({"error": "Human queue not initialized"}, status=503)

        data = await request.json()

        bot_id = data.get("bot_id")
        title = data.get("title")
        description = data.get("description")
        priority = TaskPriority(data.get("priority", "medium"))
        source = data.get("source", "manual")
        source_ref = data.get("source_ref")
        payload = data.get("payload")

        if not bot_id or not title:
            return web.json_response(
                {"error": "bot_id and title are required"}, status=400
            )

        task = await human_queue.create_task(
            bot_id=bot_id,
            title=title,
            description=description,
            priority=priority,
            source=source,
            source_ref=source_ref,
            payload=payload,
        )

        return web.json_response(_task_to_dict(task), status=201)
    except ValueError as e:
        return web.json_response({"error": f"Invalid parameter: {e}"}, status=400)
    except Exception as e:
        logger.exception("Error creating human task")
        return web.json_response({"error": str(e)}, status=500)


@routes.patch("/api/human-tasks/{task_id}")
@require_auth
async def update_human_task(request: web.Request) -> web.Response:
    """Update human task (status, assignee, etc.)."""
    try:
        human_queue: HumanQueue = request.app.get("human_queue")
        if not human_queue:
            return web.json_response({"error": "Human queue not initialized"}, status=503)

        task_id = int(request.match_info["task_id"])
        data = await request.json()

        if "status" in data:
            status = TaskStatus(data["status"])
            task = await human_queue.update_status(task_id, status)
            if not task:
                return web.json_response({"error": "Task not found"}, status=404)
            return web.json_response(_task_to_dict(task))

        if "assignee_id" in data and "assignee_type" in data:
            assignee_id = int(data["assignee_id"])
            assignee_type = data["assignee_type"]
            task = await human_queue.assign_task(task_id, assignee_id, assignee_type)
            if not task:
                return web.json_response({"error": "Task not found"}, status=404)
            return web.json_response(_task_to_dict(task))

        return web.json_response({"error": "No valid update fields provided"}, status=400)

    except ValueError as e:
        return web.json_response({"error": f"Invalid parameter: {e}"}, status=400)
    except Exception as e:
        logger.exception("Error updating human task")
        return web.json_response({"error": str(e)}, status=500)


@routes.get("/api/human-tasks/stream")
async def human_tasks_sse(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events stream for real-time human task updates."""
    human_queue: HumanQueue = request.app.get("human_queue")
    if not human_queue:
        return web.Response(status=503)

    # Get initial filters from query params
    bot_id = request.query.get("bot_id")
    status = request.query.get("status")

    async with sse_response(request) as resp:
        # Send initial snapshot
        tasks = await human_queue.get_tasks(bot_id=bot_id, limit=100)
        if status:
            task_status = TaskStatus(status)
            tasks = [t for t in tasks if t.status == task_status]

        await resp.send(json.dumps({"type": "snapshot", "tasks": [_task_to_dict(t) for t in tasks]}))

        # Keep connection alive and send updates
        # In production, this would use a pub/sub mechanism
        # For now, we'll send periodic heartbeats
        try:
            while True:
                await asyncio.sleep(30)
                await resp.send(json.dumps({"type": "heartbeat", "timestamp": datetime.now(timezone.utc).isoformat()}))
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning("SSE connection error: %s", e)

    return resp
