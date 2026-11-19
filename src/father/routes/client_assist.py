# src/father/routes/client_assist.py
from __future__ import annotations

import logging
from typing import Optional

from aiohttp import web

from src.father.botops.client_assist import ClientAssist
from src.father.botops.model_router import ModelRouter
from src.father.routes import routes

logger = logging.getLogger(__name__)


def _get_client_assist(app: web.Application) -> ClientAssist:
    """Get or create ClientAssist instance from app context."""
    if not hasattr(app, "_client_assist"):
        model_router: ModelRouter = app.get("botops_model_router")
        if not model_router:
            raise RuntimeError("ModelRouter not initialized in app context")
        botops_config = app.get("botops_config", {})
        client_assist_config = botops_config.get("client_assist", {})
        app._client_assist = ClientAssist(model_router, client_assist_config)
    return app._client_assist


def _require_client_auth(request: web.Request) -> Optional[str]:
    """Validate client portal authentication.

    For now, we'll use a simple API key approach.
    In production, this would validate JWT tokens or session cookies.
    """
    # Check for client portal API key in headers
    api_key = request.headers.get("X-Client-API-Key") or request.headers.get("Authorization")
    if not api_key:
        return None

    # For now, accept any non-empty key (in production, validate against DB)
    if api_key.startswith("Bearer "):
        api_key = api_key[7:]

    if not api_key or len(api_key) < 10:
        return None

    return api_key


@routes.post("/api/client-assist/ask")
async def client_assist_ask(request: web.Request) -> web.Response:
    """Process client question and return guided steps with action buttons."""
    try:
        # Validate client authentication
        client_token = _require_client_auth(request)
        if not client_token:
            return web.json_response(
                {"error": "Client authentication required. Provide X-Client-API-Key header."},
                status=401
            )

        client_assist = _get_client_assist(request.app)

        data = await request.json()

        client_id = data.get("client_id")
        bot_id = data.get("bot_id")
        question = data.get("question")
        context = data.get("context", {})

        if not client_id or not bot_id or not question:
            return web.json_response(
                {"error": "client_id, bot_id, and question are required"},
                status=400
            )

        response = await client_assist.process_question(
            client_id=client_id,
            bot_id=bot_id,
            question=question,
            context=context,
        )

        return web.json_response({
            "session_id": response.session_id,
            "escalation_path": response.escalation_path,
            "steps": [
                {
                    "order": step.order,
                    "text": step.text,
                    "action_button": step.action_button,
                    "auto_fix": step.auto_fix,
                }
                for step in response.steps
            ],
        })

    except Exception as e:
        logger.exception("Error in client assist")
        return web.json_response({"error": str(e)}, status=500)
