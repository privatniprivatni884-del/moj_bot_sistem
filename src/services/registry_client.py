from __future__ import annotations

import logging
import os

import aiohttp

from src.config import BotConfig, DatabaseConfig

logger = logging.getLogger(__name__)

FATHER_API_URL = "http://127.0.0.1:8001"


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
) -> bool:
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
                f"{FATHER_API_URL}/api/report",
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
) -> bool:
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        logger.warning("BOT_MASTER_KEY not set, skipping father registration")
        return False

    payload = {
        "bot_id": bot_id,
        "token_encrypted": bot_cfg.token_encrypted,
        "owner_telegram_id": bot_cfg.owner_id,
        "template": bot_cfg.template,
    }

    headers = {
        "X-API-Key": master_key,
        "Content-Type": "application/json",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{FATHER_API_URL}/api/register",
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
) -> bool:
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
                f"{FATHER_API_URL}/api/aggregate",
                json=payload,
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping analytics")
        return False


async def send_event_to_father(
    bot_id: str,
    event_type: str,
    payload: dict | None = None,
) -> bool:
    master_key = os.environ.get("BOT_MASTER_KEY", "")
    if not master_key:
        return False

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{FATHER_API_URL}/api/event",
                json={
                    "bot_id": bot_id,
                    "event_type": event_type,
                    "payload": payload or {},
                },
                headers=await _father_headers(),
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                return resp.status == 200
    except Exception:
        logger.warning("Father not available, skipping event push")
        return False
