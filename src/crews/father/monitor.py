from __future__ import annotations

import asyncio
import logging

from src.crews.father.client_crew import analyze_clients
from src.crews.father.db import (
    get_clients_with_changes,
    get_owners_with_changes,
    save_insight,
)
from src.crews.father.escalation import EscalationManager
from src.crews.father.owner_crew import analyze_owner

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 60
MAX_PER_CYCLE = 10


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

            owners = await get_owners_with_changes(db_cfg)
            for owner in owners[:MAX_PER_CYCLE]:
                insight = await analyze_owner(owner, cost_tracker=cost_tracker)
                if manager.should_escalate(insight, owner):
                    from src.crews.models import EscalationRequest

                    req = EscalationRequest(
                        source_bot_id=str(owner.get("id", "")),
                        reason=insight.message,
                        severity=insight.severity,
                    )
                    await manager.push(db_cfg, req)
                elif insight.action != "nothing":
                    await save_insight(
                        db_cfg, owner.get("business_name", "unknown"), insight
                    )

            clients = await get_clients_with_changes(db_cfg)
            for client in clients[:MAX_PER_CYCLE]:
                insight = await analyze_clients(client, cost_tracker=cost_tracker)
                if insight.action != "nothing":
                    await save_insight(
                        db_cfg, client.get("client_name", "unknown"), insight
                    )

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Father AI monitor loop failed")
