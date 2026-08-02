from __future__ import annotations

import logging

import aiohttp

logger = logging.getLogger(__name__)

SYSTEM_REPORT_TIMEOUT = 3


async def _post_json(base_url: str, api_key: str, endpoint: str, data: dict) -> bool:
    url = f"{base_url.rstrip('/')}{endpoint}"
    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}
    timeout = aiohttp.ClientTimeout(total=SYSTEM_REPORT_TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=data, headers=headers) as resp:
                if resp.status == 200:
                    logger.info("Forwarded to Godfather %s: %s", endpoint, resp.status)
                    return True
                logger.warning("Godfather %s returned %s", endpoint, resp.status)
                return False
    except (TimeoutError, aiohttp.ClientError) as exc:
        logger.warning("Godfather %s failed: %s", endpoint, exc)
        return False


async def post_system_report(base_url: str, api_key: str, data: dict) -> bool:
    return await _post_json(base_url, api_key, "/api/system-report", data)


async def post_feature_request(base_url: str, api_key: str, data: dict) -> bool:
    return await _post_json(base_url, api_key, "/api/feature-request", data)
