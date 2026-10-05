"""Local SQLite event queue with rotation for child bot."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, func

from src.models.child import PendingEvent

# Queue configuration constants
MAX_QUEUE_SIZE = 10000
WATERMARK_PCT = 80
DROP_OLDEST_PCT = 10
WATERMARK_THRESHOLD = MAX_QUEUE_SIZE * WATERMARK_PCT // 100
DROP_COUNT = MAX_QUEUE_SIZE * DROP_OLDEST_PCT // 100

EVENT_FLUSH_INTERVAL = 30
EVENT_FLUSH_BATCH = 100
EVENT_MAX_BACKOFF = 900


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _make_event_key(bot_id: str, event_type: str, payload: dict | None) -> str:
    """Generate deterministic event key for deduplication."""
    raw = json.dumps(
        {"bot_id": bot_id, "event_type": event_type, "payload": payload or {}},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]


async def enqueue_event(
    sessionmaker,
    bot_id: str,
    event_type: str,
    payload: dict | None = None,
    event_key: str | None = None,
) -> bool:
    """Enqueue an event to the local SQLite queue.
    
    Returns True if enqueued (or already exists), False on critical failure.
    """
    key = event_key or _make_event_key(bot_id, event_type, payload)
    
    try:
        async with sessionmaker() as session:
            # Check queue size before adding (first check)
            count_result = await session.execute(
                select(func.count(PendingEvent.id))
            )
            current_size = count_result.scalar() or 0
            
            if current_size >= MAX_QUEUE_SIZE:
                # Queue full, trigger rotation
                await _rotate_queue(session)
                # Re-check after rotation
                count_result = await session.execute(
                    select(func.count(PendingEvent.id))
                )
                current_size = count_result.scalar() or 0
                if current_size >= MAX_QUEUE_SIZE:
                    # Still full after rotation, drop oldest
                    await _drop_oldest(session, DROP_COUNT)
            
            # Check for existing sent event with same key
            existing = await session.execute(
                select(PendingEvent).where(
                    PendingEvent.event_key == key,
                    PendingEvent.sent.is_(True),
                )
            )
            if existing.scalar_one_or_none():
                return True  # Already sent, skip
            
            # Add new event
            event = PendingEvent(
                bot_id=bot_id,
                event_type=event_type,
                payload_json=json.dumps(payload or {}, ensure_ascii=False),
                event_key=key,
                sent=False,
                attempts=0,
                next_attempt_at=_utcnow_naive(),
            )
            session.add(event)
            await session.commit()
            
        return True
    except Exception:
        # On any error, return False to indicate failure
        return False


async def _rotate_queue(session) -> bool:
    """Rotate queue by dropping oldest 10% of events.
    
    Returns True if rotation was performed.
    """
    # Count current queue size
    count_result = await session.execute(select(func.count(PendingEvent.id)))
    current_size = count_result.scalar() or 0
    
    if current_size < WATERMARK_THRESHOLD:
        return False
    
    # Calculate how many to drop (10% of max size)
    drop_count = DROP_COUNT
    
    # Delete oldest events (by created_at ASC) - use subquery for SQLite compatibility
    subq = (
        select(PendingEvent.id)
        .where(PendingEvent.sent.is_(False))
        .order_by(PendingEvent.created_at.asc())
        .limit(drop_count)
        .scalar_subquery()
    )
    stmt = delete(PendingEvent).where(PendingEvent.id.in_(subq))
    result = await session.execute(stmt)
    await session.commit()
    
    return result.rowcount > 0


async def _drop_oldest(session, count: int) -> int:
    """Drop the oldest N unsent events. Returns number dropped."""
    subq = (
        select(PendingEvent.id)
        .where(PendingEvent.sent.is_(False))
        .order_by(PendingEvent.created_at.asc())
        .limit(count)
        .scalar_subquery()
    )
    stmt = delete(PendingEvent).where(PendingEvent.id.in_(subq))
    result = await session.execute(stmt)
    await session.commit()
    return result.rowcount


async def maybe_rotate_queue(sessionmaker) -> bool:
    """Check if queue rotation is needed and perform it.
    
    Called periodically to maintain queue size.
    Returns True if rotation was performed.
    """
    try:
        async with sessionmaker() as session:
            return await _rotate_queue(session)
    except Exception:
        return False


async def _post_event(
    bot_id: str,
    event_type: str,
    payload: dict | None,
    event_key: str,
    father_api_url: str | None = None,
) -> bool:
    """Post event directly to father (fallback when queue unavailable)."""
    # Import here to avoid circular imports
    from src.services.registry_client import _post_event as registry_post_event
    return await registry_post_event(bot_id, event_type, payload, event_key, father_api_url)


async def flush_pending_events(
    sessionmaker,
    batch_size: int = EVENT_FLUSH_BATCH,
    father_api_url: str | None = None,
) -> int:
    """Flush pending events to father.
    
    Returns number of events successfully sent.
    """
    sent_count = 0
    
    try:
        async with sessionmaker() as session:
            # Get pending events due for retry
            now = _utcnow_naive()
            result = await session.execute(
                select(PendingEvent)
                .where(
                    PendingEvent.sent.is_(False),
                    PendingEvent.next_attempt_at <= now,
                )
                .order_by(PendingEvent.created_at.asc())
                .limit(batch_size)
            )
            pending_events = result.scalars().all()
            
            for ev in pending_events:
                ok = await _post_event(
                    ev.bot_id,
                    ev.event_type,
                    json.loads(ev.payload_json) if ev.payload_json else {},
                    ev.event_key,
                    father_api_url,
                )
                ev.attempts += 1
                
                if ok:
                    ev.sent = True
                    sent_count += 1
                else:
                    # Exponential backoff
                    delay = min(30 * (2 ** max(ev.attempts, 1)), EVENT_MAX_BACKOFF)
                    ev.next_attempt_at = _utcnow_naive() + timedelta(seconds=delay)
            
            await session.commit()
    except Exception:
        pass  # Log error in production
    
    return sent_count


async def event_flush_loop(app) -> None:
    """Background task to periodically flush pending events to father."""
    import asyncio
    
    while True:
        try:
            await asyncio.sleep(EVENT_FLUSH_INTERVAL)
            sm = app.bot_data.get("_sessionmaker")
            if sm:
                await flush_pending_events(sm)
        except asyncio.CancelledError:
            break
        except Exception:
            # Log error in production
            pass
