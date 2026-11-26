"""Utility functions for KB review."""

from __future__ import annotations

import logging

from src.father.selfimprove.kb_review import format_review_queue
from src.models.father import ProactiveKBQueue

logger = logging.getLogger(__name__)

_KB_STATUSES = ("review", "auto_written", "pending", "failed", "all")


def _digest_text_for(digest: dict) -> str:
    """Format digest dictionary into human-readable text."""
    stats = digest.get("stats", {})
    lines = [
        "\U0001F4CB Dnevni pregled KB predloga",
        f"auto: {stats.get('auto_written', 0)} | review: {stats.get('review_pending', 0)} "
        f"| odobreno: {stats.get('approved', 0)} | odbijeno: {stats.get('rejected', 0)} "
        f"| failed: {stats.get('failed', 0)}",
    ]
    text, count = format_review_queue(digest.get("review_queue", []))
    if count:
        lines.append(text)
    cross_bot = digest.get("cross_bot_review_queue", [])
    if cross_bot:
        lines.append("\n\U0001F517 Cross-bot review:")
        for it in cross_bot:
            lines.append(
                f"{it.get('bot_id', '?')} | \"{it.get('question', '')}\" | "
                f"{it.get('intent', '')} | conf {it.get('confidence', 0.0):.2f}\n"
                f"   \U0001F4AC {it.get('generated_answer', '')}"
            )
    return "\n".join(lines)


def _is_owner(update, context) -> bool:
    """Check if the user is the owner."""
    try:
        from src.godfather.telegram.auth import require_owner
        require_owner(update, context)
        return True
    except Exception:
        logger.warning("Non-owner attempted kb_review", exc_info=True)
        return False


def _parse_kb_review_args(args) -> tuple[str, str | None, int, int]:
    """Parse command arguments for kb_review command."""
    status, bot_id, limit, page = "review", None, 10, 1
    if not isinstance(args, list):
        return status, bot_id, limit, page
    for arg in args:
        token = (arg or "").lower()
        if token in _KB_STATUSES:
            status = token
        elif token.startswith("limit="):
            try:
                limit = int(token.split("=", 1)[1])
            except (ValueError, IndexError):
                pass
        elif token.startswith("page="):
            try:
                page = max(1, int(token.split("=", 1)[1]))
            except (ValueError, IndexError):
                pass
        else:
            bot_id = arg
    return status, bot_id, max(1, min(limit, 50)), page


def _queue_item_dict(item: ProactiveKBQueue) -> dict:
    """Convert ProactiveKBQueue model to dictionary."""
    return {
        "item_id": item.id,
        "bot_id": item.bot_id,
        "question": item.question_text,
        "intent": item.intent,
        "language": item.language,
        "confidence": item.confidence,
        "generated_answer": item.generated_answer,
        "template": item.template,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }
