from __future__ import annotations

import asyncio
import logging

from src.crews.father.client_crew import analyze_clients
from src.crews.father.db import (
    get_bots_with_pending_events,
    get_client_candidates,
    get_owner_data,
    mark_events_processed,
    save_insight,
    should_analyze,
    update_analyzed_at,
)
from src.crews.father.escalation import EscalationManager
from src.crews.father.owner_crew import analyze_owner

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 60
MAX_PER_CYCLE = 10
ANALYZE_WINDOW_MINUTES = 15
CLIENT_LIMIT_PER_BOT = 20


async def ai_monitor_loop(app) -> None:
    manager = EscalationManager()
    from src.crews.godfather.cost_tracker import CostTracker

    cost_tracker = CostTracker(app["db_cfg"])
    while True:
        try:
            await asyncio.sleep(CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue

            bots = await get_bots_with_pending_events(db_cfg)
            for bot_id in bots[:MAX_PER_CYCLE]:
                if not await should_analyze(
                    db_cfg, bot_id, window_minutes=ANALYZE_WINDOW_MINUTES
                ):
                    continue

                owner = await get_owner_data(db_cfg, bot_id)
                if owner:
                    insight = await analyze_owner(owner, cost_tracker=cost_tracker)
                    if manager.should_escalate(insight, owner):
                        from src.crews.models import EscalationRequest

                        req = EscalationRequest(
                            source_bot_id=str(owner.get("bot_id", "")),
                            reason=insight.message,
                            severity=insight.severity,
                        )
                        await manager.push(db_cfg, req)
                    elif insight.action != "nothing":
                        await save_insight(db_cfg, bot_id, insight)

                clients = await get_client_candidates(db_cfg, bot_id)
                for client in clients[:CLIENT_LIMIT_PER_BOT]:
                    insight = await analyze_clients(client, cost_tracker=cost_tracker)
                    if insight.action != "nothing":
                        await save_insight(db_cfg, bot_id, insight)

                await mark_events_processed(db_cfg, bot_id)
                await update_analyzed_at(db_cfg, bot_id)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Father AI monitor loop failed")
