from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from src.config import DatabaseConfig
from src.crews.father import rules
from src.crews.father.client_crew import analyze_clients
from src.crews.father.config import father_ai_enabled
from src.crews.father.db import (
    delete_insight,
    get_bots_with_pending_events,
    get_client_candidates,
    get_owner_data,
    get_upcoming_appointments,
    mark_events_processed,
    save_insight,
    save_insight_dedupe,
    should_analyze,
    update_analyzed_at,
)
from src.crews.father.escalation import EscalationManager
from src.crews.father.owner_crew import analyze_owner
from src.crews.models import ClientInsight, EscalationRequest, MentorInsight
from src.database import get_sessionmaker
from src.models.father import BotRegistry
from src.security import decrypt_token
from src.services.telegram_sender import send_telegram

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 60
MAX_PER_CYCLE = 10
ANALYZE_WINDOW_MINUTES = 15
CLIENT_LIMIT_PER_BOT = 20


async def _notify_owner(
    db_cfg: DatabaseConfig, bot_id: str, result: dict, owner: dict | None
) -> bool:
    try:
        if not owner or not owner.get("telegram_id"):
            return False
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            bot = (
                await session.execute(
                    select(BotRegistry).where(BotRegistry.bot_id == bot_id)
                )
            ).scalar_one_or_none()
        if not bot:
            return False
        token = decrypt_token(bot.token_encrypted)
        return bool(await send_telegram(token, owner["telegram_id"], result["message"]))
    except Exception:
        logger.exception("Owner notify failed for %s", bot_id)
        return False


async def ai_monitor_loop(app) -> None:
    manager = EscalationManager()
    from src.crews.godfather.cost_tracker import CostTracker

    cost_tracker = CostTracker(app["db_cfg"])
    use_llm = father_ai_enabled()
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

                if use_llm:
                    owner = await get_owner_data(db_cfg, bot_id)
                    if owner:
                        insight = await analyze_owner(owner, cost_tracker=cost_tracker)
                        if manager.should_escalate(insight, owner):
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
                        insight = await analyze_clients(
                            client, cost_tracker=cost_tracker
                        )
                        if insight.action != "nothing":
                            await save_insight(db_cfg, bot_id, insight)
                else:
                    owner = await get_owner_data(db_cfg, bot_id)
                    owner_tz = (owner or {}).get("timezone") or "Europe/Belgrade"
                    if owner:
                        for res in rules.check_owner_rules(owner):
                            if res["action"] == "escalate":
                                req = EscalationRequest(
                                    source_bot_id=str(owner.get("bot_id", "")),
                                    reason=res["message"],
                                    severity=res["severity"],
                                )
                                await manager.push(db_cfg, req)
                            else:
                                insight = MentorInsight(
                                    action=res["action"],
                                    message=res["message"],
                                    severity=res["severity"],
                                )
                                inserted = await save_insight_dedupe(
                                    db_cfg, bot_id, insight
                                )
                                if inserted and not await _notify_owner(
                                    db_cfg, bot_id, res, owner
                                ):
                                    await delete_insight(
                                        db_cfg, bot_id, res["action"], res["message"]
                                    )
                    clients = await get_client_candidates(db_cfg, bot_id)
                    for client in clients[:CLIENT_LIMIT_PER_BOT]:
                        for res in rules.check_client_rules(client):
                            if res["action"] == "escalate":
                                req = EscalationRequest(
                                    source_bot_id=bot_id,
                                    reason=res["message"],
                                    severity=res["severity"],
                                )
                                await manager.push(db_cfg, req)
                            else:
                                insight = ClientInsight(
                                    action=res["action"],
                                    message=res["message"],
                                    client_name=res["client_name"],
                                    severity=res["severity"],
                                )
                                await save_insight_dedupe(db_cfg, bot_id, insight)
                    upcoming = await get_upcoming_appointments(
                        db_cfg, bot_id, tz=owner_tz
                    )
                    for res in rules.check_booking_level(upcoming):
                        insight = MentorInsight(
                            action=res["action"],
                            message=res["message"],
                            severity=res["severity"],
                        )
                        inserted = await save_insight_dedupe(db_cfg, bot_id, insight)
                        if inserted and not await _notify_owner(
                            db_cfg, bot_id, res, owner
                        ):
                            await delete_insight(
                                db_cfg, bot_id, res["action"], res["message"]
                            )

                await mark_events_processed(db_cfg, bot_id)
                await update_analyzed_at(db_cfg, bot_id)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Father AI monitor loop failed")
