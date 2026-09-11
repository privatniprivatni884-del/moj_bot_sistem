"""Background self-improvement hooks invoked from the fallback request path.

Extracted from :mod:`src.father.routes.fallback` (TECH-1) so that the fallback
route module stays under the 400-line house limit. Holds the background
detection/spawning logic that runs after a fallback answer is delivered.
"""

from __future__ import annotations

import logging

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.counter import increment_question_counter
from src.father.selfimprove.intent import detect_intent, language_detect
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.models.father import BotRegistry

logger = logging.getLogger(__name__)


async def run_fallback_detection(bot_id: str, text: str, context: str, db_cfg) -> None:
    """Run background self-improvement detection for a fallback interaction.

    Runs detect-gap (proposal mining) plus proactive-KB counter/enqueue as a
    best-effort background task — failures are logged, never raised.
    """
    try:
        from src.father.selfimprove.detect import detect_gap
        from src.father.selfimprove.proposals import create_or_bump_proposal

        proposal = await detect_gap(bot_id, text, context)
        if proposal and proposal.matched:
            await create_or_bump_proposal(db_cfg, bot_id, proposal)

        intent = detect_intent(text)
        if intent != "other":
            language = language_detect(text)
            template = None
            try:
                sm = get_sessionmaker(db_cfg)
                async with sm() as session:
                    registry = (await session.execute(
                        select(BotRegistry).where(BotRegistry.bot_id == bot_id)
                    )).scalar_one_or_none()
                    template = registry.template if registry else None
            except Exception:
                logger.warning("Template lookup failed (bot_id=%s)", bot_id, exc_info=True)
            count = await increment_question_counter(bot_id, text, intent, language, db_cfg)
            if count > 0:
                await enqueue_proactive_kb(bot_id, text, intent, language, count, db_cfg, template=template)
    except Exception:
        logger.exception("Self-improve detection failed (bot_id=%s)", bot_id)
