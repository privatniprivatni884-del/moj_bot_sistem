"""Pomoćne funkcije za kloniranje botova.

Izdvojeno iz `src/services/bot_cloner.py` da taj fajl ostane ispod limita od 400
linija (kućni red). `bot_cloner.py` ostaje fasada: re-eksportuje ove funkcije, a
`clone_bot` ih poziva preko svojih modulskih imena — zato `patch(...)` na
`src.services.bot_cloner.<ime>` i dalje važi.

Funkcije koje koriste imena pod patch-em (`backup_schema`, `get_sessionmaker`,
`_father_scoped`, `clone_plan`) učitavaju ih **lenjo iz fasade**
(`src.services.bot_cloner`), da patch na fasadu ne bi bio zaobiđen.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

from sqlalchemy import select

from src.config import DatabaseConfig
from src.models.father import FATHER_SCHEMA, BotRegistry

logger = logging.getLogger(__name__)


def _flag(form: dict, key: str, default: bool = True) -> bool:
    """Parsira checkbox vrednost iz forme."""
    raw = form.get(key)
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.lower() not in ("0", "false", "off", "no", "")
    return bool(raw)


def _payload(form: dict) -> tuple[str, str]:
    return (
        str(form.get("source_bot_id") or "").strip(),
        str(form.get("target_bot_id") or "").strip(),
    )


def _parse_telegram_map(form: dict) -> dict | None:
    """
    Parsira telegram_map iz form data.
    aiohttp šalje: telegram_map[owners][1]=123 -> {'owners': {'1': '123'}}
    Vraća dict sa int ključevima i int vrednostima, ili None.
    """
    tm = form.get("telegram_map")
    if not tm:
        return None
    out = {}
    for entity_type, mapping in tm.items():
        if isinstance(mapping, dict):
            out[entity_type] = {}
            for k, v in mapping.items():
                try:
                    out[entity_type][int(k)] = int(v)
                except (ValueError, TypeError):
                    pass
    return out if out else None


async def _rollback_step(db_cfg: DatabaseConfig, step_name: str, step_data, target_bot_id: str):
    """Rollback a completed step during compensation."""
    from src.services import bot_cloner as _facade

    sm = _facade.get_sessionmaker(_facade._father_scoped(db_cfg))

    if step_name == "create_bot":
        # Delete bot registry entry
        async with sm() as session:
            await session.execute(
                "DELETE FROM father.bot_registry WHERE bot_id = :bid",
                {"bid": target_bot_id},
            )
            await session.commit()

    elif step_name == "ensure_schema":
        # Drop child schema
        from src.database import get_engine

        engine = get_engine(db_cfg)
        async with engine.begin() as conn:
            await conn.execute(f'DROP SCHEMA IF EXISTS "{target_bot_id}" CASCADE')

    elif step_name == "publish_profile":
        # Delete profile tables data
        tables = ["services", "employees", "categories", "locations"]
        async with sm() as session:
            for table in tables:
                await session.execute(f'DELETE FROM "{target_bot_id}"."{table}"')
            await session.commit()

    elif step_name == "copy_operational":
        # Delete operational tables data
        tables = [
            "appointments",
            "recurring_rules",
            "employee_schedules",
            "employee_services",
            "client_history",
        ]
        async with sm() as session:
            for table in tables:
                await session.execute(f'DELETE FROM "{target_bot_id}"."{table}"')
            await session.commit()


async def list_clone_sources(db_cfg: DatabaseConfig | None) -> list[dict]:
    """Aktivni botovi koji mogu biti izvor; čita se iz `father` šeme, ne iz ciljne."""
    if not db_cfg:
        return []
    from src.services import bot_cloner as _facade

    sm = _facade.get_sessionmaker(_facade._father_scoped(db_cfg))
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.bot_id, BotRegistry.template, BotRegistry.cloned_from)
            .where(BotRegistry.is_active.is_(True), BotRegistry.status == "active")
            .order_by(BotRegistry.bot_id)
        )
        return [
            {"bot_id": r[0], "template": r[1], "cloned_from": r[2]}
            for r in result.all()
        ]


async def verify_clone(db_cfg: DatabaseConfig, target_bot_id: str, plan: dict) -> dict:
    """
    Read-only verifikacija da ciljna šema ima iste broj redove po tabeli
    kao što plan navodi u plan['operational'].

    Vraća: {"success": True} | {"success": False, "error": ..., "code": 409, "mismatch": {...}}
    """
    from src.services import bot_cloner as _facade

    expected = plan.get("operational", {})
    if not expected:
        return {"success": False, "error": "plan nema operational sekciju", "code": 409}

    actual = await _facade.clone_plan.count_rows(db_cfg, target_bot_id)
    mismatch = {}
    for table, exp_count in expected.items():
        act_count = actual.get(table, 0)
        if act_count != exp_count:
            mismatch[table] = {"expected": exp_count, "actual": act_count}

    if mismatch:
        return {
            "success": False,
            "error": "verifikacija klona neuspešna: brojevi redova se ne slažu",
            "code": 409,
            "mismatch": mismatch,
        }
    return {"success": True}


async def _backup_all(db_cfg: DatabaseConfig, source_bot_id: str) -> None:
    from src.services import bot_cloner as _facade
    from src.services.backup import _schema_name

    await asyncio.to_thread(
        _facade.backup_schema, db_cfg, _schema_name(source_bot_id), "clone_src"
    )
    await asyncio.to_thread(_facade.backup_schema, db_cfg, FATHER_SCHEMA, "clone_registry")


async def mark_clone_failed(db_cfg: DatabaseConfig, bot_id: str, error: str) -> dict:
    from src.services import bot_cloner as _facade

    logger.warning("klon %s neuspeo: %s", bot_id, error)
    sm = _facade.get_sessionmaker(_facade._father_scoped(db_cfg))
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(
                BotRegistry.bot_id == bot_id,
                BotRegistry.status == "active",
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            return {"success": False, "error": "registar ne postoji ili nije aktivan"}
        row.status = "clone_failed"
        await session.commit()
    return {"success": True, "bot_id": bot_id, "status": "clone_failed"}


# Idempotency and progress tracking


async def _get_redis_client():
    """Get Redis client for idempotency and progress tracking."""
    try:
        import redis.asyncio as redis

        return redis.from_url("redis://localhost:6379/0", decode_responses=True)
    except Exception:
        return None


async def _check_idempotency(redis_client, idempotency_key: str):
    """Check if clone request with idempotency key already processed."""
    if not redis_client or not idempotency_key:
        return None
    cached = await redis_client.get(f"clone:idem:{idempotency_key}")
    if cached:
        return json.loads(cached)
    return None


async def _store_idempotency(redis_client, idempotency_key: str, result: dict, ttl: int = 86400):
    """Store clone result for idempotency."""
    if redis_client and idempotency_key:
        await redis_client.setex(f"clone:idem:{idempotency_key}", ttl, json.dumps(result))


async def _store_progress(redis_client, clone_id: str, progress: dict, ttl: int = 3600):
    """Store clone progress."""
    if redis_client and clone_id:
        await redis_client.hset(
            f"clone:progress:{clone_id}",
            mapping={
                k: json.dumps(v) if not isinstance(v, str) else v
                for k, v in progress.items()
            },
        )
        await redis_client.expire(f"clone:progress:{clone_id}", ttl)


async def _get_progress(redis_client, clone_id: str):
    """Get clone progress."""
    if not redis_client or not clone_id:
        return None
    data = await redis_client.hgetall(f"clone:progress:{clone_id}")
    if data:
        return {
            k: json.loads(v) if v.startswith("{") or v.startswith("[") else v
            for k, v in data.items()
        }
    return None


async def _publish_dlq(redis_client, clone_id: str, error: dict):
    """Publish failed clone to DLQ."""
    if redis_client:
        await redis_client.lpush(
            "clone:dlq",
            json.dumps(
                {
                    "clone_id": clone_id,
                    "error": error,
                    "timestamp": time.time(),
                }
            ),
        )
