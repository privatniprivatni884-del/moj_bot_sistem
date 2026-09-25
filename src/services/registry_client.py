from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone

import aiohttp
from sqlalchemy import select

from src.config import DEFAULT_FATHER_API_URL, BotConfig, DatabaseConfig

logger = logging.getLogger(__name__)

# Back-compat alias (spoljni kod/testovi mogu referencirati staro ime):
FATHER_API_URL = DEFAULT_FATHER_API_URL

_pending_sm = None

EVENT_FLUSH_INTERVAL = 30
EVENT_FLUSH_BATCH = 100
EVENT_MAX_BACKOFF = 900


def _utcnow_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def init_event_queue(sm) -> None:
    global _pending_sm
    _pending_sm = sm


def _make_event_key(bot_id: str, event_type: str, payload: dict | None) -> str:
    raw = json.dumps(
        {"bot_id": bot_id, "event_type": event_type, "payload": payload or {}},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]


def _load_payload(raw: str) -> dict:
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


async def _father_headers() -> dict[str, str]:
    key = os.environ.get("BOT_MASTER_KEY", "")
    return {
        "X-API-Key": key,
        "Content-Type": "application/json",
    }


async def send_report_to_father(
    bot_id: str,
    total_appointments: int,
    new_clients: int,
    revenue: float,
    no_shows: int,
    insights: str = "",
    father_api_url: str | None = None,
) -> bool:
    base_url = father_api_url or DEFAULT_FATHER_API_URL
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        return False

    payload = {
        "bot_id": bot_id,
        "total_appointments": total_appointments,
        "new_clients": new_clients,
        "revenue": revenue,
        "no_shows": no_shows,
        "insights": insights,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/report",
                json=payload,
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping report")
        return False


async def register_with_father(
    bot_id: str,
    bot_cfg: BotConfig,
    db_cfg: DatabaseConfig,
    father_api_url: str | None = None,
) -> bool:
    if father_api_url is None:
        from src.config import load_config
        cfg = load_config("config")
        father_api_url = cfg.father.api_url
    base_url = father_api_url
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        logger.warning("BOT_MASTER_KEY not set, skipping father registration")
        return False

    payload = {
        "bot_id": bot_id,
        "token_encrypted": bot_cfg.token_encrypted,
        "owner_telegram_id": bot_cfg.owner_id,
        "template": getattr(bot_cfg, "template", ""),
    }

    headers = {
        "X-API-Key": master_key,
        "Content-Type": "application/json",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/register",
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    logger.info("Registered with Father: %s", data.get("status"))
                    return True
                else:
                    text = await resp.text()
                    logger.warning("Father registration failed (%s): %s", resp.status, text)
                    return False
    except Exception:
        logger.warning("Father not available, skipping registration")
        return False


async def send_analytics_to_father(
    bot_id: str,
    period: str,
    period_start: str,
    period_end: str,
    total_appointments: int,
    total_revenue: float,
    unique_clients: int,
    father_api_url: str | None = None,
) -> bool:
    base_url = father_api_url or DEFAULT_FATHER_API_URL
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        return False

    payload = {
        "bot_id": bot_id,
        "period": period,
        "period_start": period_start,
        "period_end": period_end,
        "total_appointments": total_appointments,
        "total_revenue": total_revenue,
        "unique_clients": unique_clients,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/aggregate",
                json=payload,
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping analytics")
        return False


async def _post_event(
    bot_id: str,
    event_type: str,
    payload: dict | None,
    event_key: str,
    father_api_url: str | None = None,
) -> bool:
    base_url = father_api_url or DEFAULT_FATHER_API_URL
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        return False

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/event",
                json={
                    "bot_id": bot_id,
                    "event_type": event_type,
                    "payload": payload or {},
                    "event_key": event_key,
                },
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping event push")
        return False


async def _flush_pending(sm) -> None:
    from src.models.child import PendingEvent

    async with sm() as session:
        result = await session.execute(
            select(PendingEvent)
            .where(
                PendingEvent.sent.is_(False),
                PendingEvent.next_attempt_at <= _utcnow_naive(),
            )
            .order_by(PendingEvent.created_at.asc())
            .limit(EVENT_FLUSH_BATCH)
        )
        pending = result.scalars().all()
        for ev in pending:
            ok = await _post_event(
                ev.bot_id, ev.event_type, _load_payload(ev.payload_json), ev.event_key
            )
            ev.attempts += 1
            delay = min(30 * (2 ** max(ev.attempts, 1)), EVENT_MAX_BACKOFF)
            ev.next_attempt_at = _utcnow_naive() + timedelta(seconds=delay)
            if ok:
                ev.sent = True
        await session.commit()
    return True


async def event_flush_loop(app) -> None:
    while True:
        try:
            await asyncio.sleep(EVENT_FLUSH_INTERVAL)
            sm = app.bot_data.get("_sessionmaker")
            if sm:
                await _flush_pending(sm)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Event flush loop failed")


async def send_event_to_father(
    bot_id: str,
    event_type: str,
    payload: dict | None = None,
    event_key: str | None = None,
) -> bool:
    key = event_key or _make_event_key(bot_id, event_type, payload)
    if _pending_sm is None:
        return await _post_event(bot_id, event_type, payload, key)

    try:
        from src.models.child import PendingEvent

        async with _pending_sm() as session:
            existing = await session.execute(
                select(PendingEvent).where(
                    PendingEvent.event_key == key, PendingEvent.sent.is_(True)
                )
            )
            if existing.scalar_one_or_none():
                return True
            session.add(
                PendingEvent(
                    bot_id=bot_id,
                    event_type=event_type,
                    payload_json=json.dumps(payload or {}, ensure_ascii=False),
                    event_key=key,
                    sent=False,
                    attempts=0,
                    next_attempt_at=_utcnow_naive(),
                )
            )
            await session.commit()
    except Exception:
        logger.exception("Failed to enqueue event, sending direct")
        return await _post_event(bot_id, event_type, payload, key)

    return await _flush_pending(_pending_sm)
