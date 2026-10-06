from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from prometheus_client import Counter, Histogram
from sqlalchemy import select, text

import src.services.clone_plan as clone_plan
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.validation import is_valid_bot_id
from src.models.father import FATHER_SCHEMA, BotRegistry
from src.services.backup import _schema_name, backup_schema
from src.services.bot_publisher import create_bot, publish_profile
from src.services.data_clone import copy_operational

logger = logging.getLogger(__name__)


def _father_scoped(cfg: DatabaseConfig) -> DatabaseConfig:
    return cfg.model_copy(update={"db_schema": FATHER_SCHEMA})


async def _fetch_registry_row(session, bot_id: str):
    result = await session.execute(select(BotRegistry).where(BotRegistry.bot_id == bot_id))
    return result.scalar_one_or_none()


async def archive_source(db_cfg: DatabaseConfig, bot_id: str) -> dict:
    """Arhivira izvorni bot: is_active=false i status='archived'."""
    sm = get_sessionmaker(_father_scoped(db_cfg))
    async with sm() as session:
        row = await _fetch_registry_row(session, bot_id)
        if row is None:
            return {"success": False, "error": "izvorni bot ne postoji", "code": 404}
        row.is_active = False
        row.status = "archived"
        await session.commit()
    return {"success": True, "bot_id": bot_id, "is_active": False, "status": "archived"}


async def set_cloned_from(
    db_cfg: DatabaseConfig, target_bot_id: str, source_bot_id: str
) -> dict:
    """Upisuje provenance izvora u bot_registry.cloned_from."""
    sm = get_sessionmaker(_father_scoped(db_cfg))
    async with sm() as session:
        row = await _fetch_registry_row(session, target_bot_id)
        if row is None:
            return {"success": False, "error": "ciljni bot ne postoji", "code": 404}
        row.cloned_from = source_bot_id
        await session.commit()
    return {"success": True, "bot_id": target_bot_id, "cloned_from": source_bot_id}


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


async def plan_clone_request(db_cfg: DatabaseConfig, form: dict) -> tuple[dict, int]:
    source, target = _payload(form)
    if not is_valid_bot_id(source) or not is_valid_bot_id(target):
        return {"success": False, "error": "neispravan bot_id", "code": 400}, 400
    if source == target:
        return {"success": False, "error": "izvor i cilj ne mogu biti isti", "code": 400}, 400
    owner_id = int(form.get("owner_id") or 0)
    if owner_id <= 0:
        raise RuntimeError("owner_id je obavezan")
    template = str(form.get("template") or "")
    hosting = str(form.get("hosting") or "client")
    include_profile = _flag(form, "include_profile")
    include_operational = _flag(form, "include_operational")
    plan = await clone_plan.plan_clone(
        db_cfg,
        source_bot_id=source,
        target_bot_id=target,
        owner_id=owner_id,
        template=template,
        hosting=hosting,
        include_profile=include_profile,
        include_operational=include_operational,
    )
    return plan, plan.get("code", 200)


async def clone_request(db_cfg: DatabaseConfig, form: dict) -> tuple[dict, int]:
    import sys
    print(f"DEBUG clone_request ENTRY: form_keys={list(form.keys())}", flush=True, file=sys.stderr)
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"clone_request ENTRY: form_keys={list(form.keys())}")
    source, target = _payload(form)
    bot_token = str(form.get("bot_token") or "")
    plan_token = str(form.get("plan_token") or "")
    owner_id = int(form.get("owner_id") or 0)
    if owner_id <= 0:
        raise RuntimeError("owner_id je obavezan")
    template = str(form.get("template") or "")
    hosting = str(form.get("hosting") or "client")
    include_profile = _flag(form, "include_profile")
    include_operational = _flag(form, "include_operational")
    archive_source_flag = _flag(form, "archive_source", default=False)
    telegram_map = _parse_telegram_map(form)

    # Učitaj counts iz forme (skrivena polja iz plana)
    counts = {}
    import logging
    logger = logging.getLogger(__name__)
    for key, val in form.items():
        if key.startswith("counts["):
            table = key[7:-1]  # "counts[table]" -> "table"
            try:
                counts[table] = int(val)
            except (ValueError, TypeError):
                pass
    logger.warning(f"clone_request counts parsed: {counts}")

# Verify plan_token with ALL counts (both operational and profile), as that's what the token was created with
    if not bot_token:
        raise RuntimeError("bot_token je obavezan")
    if not plan_token:
        raise RuntimeError("plan_token je obavezan")
    if not clone_plan.verify_plan_token(plan_token, form.get("source_bot_id") or "", target, counts):
        raise RuntimeError("neispravan plan_token")

    # Extract idempotency key and clone_id from headers/form
    idempotency_key = form.get("idempotency_key") or form.get("Idempotency-Key")
    clone_id = form.get("clone_id")

    try:
        result = await clone_bot(
            db_cfg,
            source_bot_id=form.get("source_bot_id") or "",
            target_bot_id=target,
            bot_token=bot_token,
            plan_token=plan_token,
            owner_id=owner_id,
            template=template,
            hosting=hosting,
            include_profile=include_profile,
            include_operational=include_operational,
            archive_source_flag=archive_source_flag,
            telegram_map=telegram_map,
            idempotency_key=idempotency_key,
            clone_id=clone_id,
        )
        return result, result.get("code", 200)
    except RuntimeError as exc:
        error_result = {
            "success": False,
            "error": str(exc),
            "code": 500,
            "status": "clone_failed",
        }
        return error_result, 500



async def _legacy_clone(
    db_cfg: DatabaseConfig,
    source_bot_id: str,
    target_bot_id: str,
    bot_token: str,
    plan_token: str,
    owner_id: int,
    template: str,
    hosting: str = "client",
    include_profile: bool = True,
    include_operational: bool = True,
    archive_source_flag: bool = False,
    telegram_map: dict | None = None,
) -> dict:
    """Legacy clone without idempotency, progress tracking, DLQ."""
    from src.services.bot_publisher import create_bot, publish_profile
    import src.services.clone_plan as clone_plan
    from src.services.data_clone import copy_operational
    from src.services.backup import _schema_name, backup_schema
    from src.models.father import FATHER_SCHEMA, BotRegistry
    from src.services.father_feature_requests import upsert_feature_request
    from src.services.godfather_forwarder import forward_pending_feature_requests, forward_system_report
    from src.services.monthly_report import monthly_report_loop
    from sqlalchemy import select

    if not is_valid_bot_id(source_bot_id) or not is_valid_bot_id(target_bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    if source_bot_id == target_bot_id:
        return {"success": False, "error": "izvor i cilj ne mogu biti isti", "code": 400}

    # Provera da li cilj već postoji u registry
    sm = get_sessionmaker(_father_scoped(db_cfg))
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(
                BotRegistry.bot_id == target_bot_id,
                BotRegistry.status == "active",
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            return {
                "success": False,
                "error": f"bot_id {target_bot_id} već postoji u registry",
                "code": 409,
            }

    try:
        # 1. create_bot - kreira config fajl i registry red
        created = await create_bot(
            target_bot_id,
            bot_token,
            owner_id,
            template,
            hosting,
            db_cfg,
        )
        if not created.get("success"):
            return created

        # 2. ensure_schema - kreira child šemu
        await clone_plan.ensure_schema(db_cfg, target_bot_id)

        # 3. backup - izvor + father registry
        await _backup_all(db_cfg, source_bot_id)

        # 4. plan_clone - read-only plan sa gate pariteta
        plan = await clone_plan.plan_clone(
            db_cfg,
            source_bot_id=source_bot_id,
            target_bot_id=target_bot_id,
            owner_id=owner_id,
            template=template,
            hosting=hosting,
            include_profile=include_profile,
            include_operational=include_operational,
        )
        if not plan.get("success"):
            return plan
        if not plan.get("structure_parity", {}).get("ok"):
            return {
                "success": False,
                "error": f"paritet strukture neuspeo: {plan['structure_parity'].get('mismatch')}",
                "code": 409,
                "structure_parity": plan["structure_parity"],
            }

        # 5. publish_profile - kopira profile podatke, vraća id_map
        employees_data = plan.get("entities", {}).get("employees", [])
        published = await publish_profile(
            bot_id=target_bot_id,
            owner_telegram_id=owner_id,
            template=template,
            employees=employees_data,
            db_cfg=db_cfg,
            source=source_bot_id,
        )
        if not published.get("success"):
            return published
        id_map = published.get("id_map", {})

        # 6. copy_operational - kopira operativne podatke sa id_map
        if include_operational:
            columns = plan.get("clone_columns", {})
            entities = plan.get("entities")
            copied = await copy_operational(
                db_cfg,
                source_bot_id,
                target_bot_id,
                columns,
                id_map,
                entities=entities,
                telegram_map=telegram_map,
            )
            if not copied.get("success"):
                return copied

        # 7. verify_clone - read-only provera broj redova po tabeli (DGR-57)
        verified = await verify_clone(db_cfg, target_bot_id, plan)
        if not verified.get("success"):
            await mark_clone_failed(db_cfg, target_bot_id, verified.get("error", "verifikacija neuspešna"))
            return verified

        # 8. set_cloned_from - provenance
        await set_cloned_from(db_cfg, target_bot_id, source_bot_id)

        # 9. archive_source (opciono)
        archived = {"success": False}
        if archive_source_flag:
            archived = await archive_source(db_cfg, source_bot_id)

        return {
            "success": True,
            "source_bot_id": source_bot_id,
            "target_bot_id": target_bot_id,
            "cloned_from": source_bot_id,
            "archived": archived.get("success", False),
        }

    except Exception as exc:
        logger.exception("kloniranje %s -> %s palo", source_bot_id, target_bot_id)
        await mark_clone_failed(db_cfg, target_bot_id, str(exc))
        return {
            "success": False,
            "error": f"kloniranje nije uspelo: {exc}",
            "code": 500,
            "status": "clone_failed",
        }



async def clone_bot(
    db_cfg: DatabaseConfig,
    source_bot_id: str,
    target_bot_id: str,
    bot_token: str,
    plan_token: str,
    owner_id: int,
    template: str,
    hosting: str = "client",
    include_profile: bool = True,
    include_operational: bool = True,
    archive_source_flag: bool = False,
    telegram_map: dict | None = None,
    idempotency_key: str = None,
    clone_id: str = None,
) -> dict:
    """Clone a bot with idempotency, progress tracking, and compensation."""

    # Check feature flag for clone idempotency
    from src.godfather.orchestrator.helpers import _gf_cfg
    cfg = _gf_cfg()
    if not cfg.godfather.features.phase2_clone_idempotency:
        # Fallback to legacy clone without idempotency, progress, DLQ
        return await _legacy_clone(
            db_cfg, source_bot_id, target_bot_id, bot_token, plan_token,
            owner_id, template, hosting, include_profile, include_operational,
            archive_source_flag, telegram_map
        )

    redis_client = await _get_redis_client()
    start_time = time.time()

    # Generate clone_id if not provided
    if not clone_id:
        clone_id = str(uuid.uuid4())[:8]

    # Check idempotency
    if idempotency_key:
        cached = await _check_idempotency(redis_client, idempotency_key)
        if cached:
            logger.info("Idempotent clone request for %s -> %s", source_bot_id, target_bot_id)
            return cached

    # Track progress
    async def update_progress(phase: str, status: str, detail: str = ""):
        await _store_progress(redis_client, clone_id, {
            "clone_id": clone_id,
            "phase": phase,
            "status": status,
            "detail": detail,
            "timestamp": time.time(),
        })

    # Track metrics
    def record_metric(phase: str, success: bool):
        clone_duration_seconds.labels(phase=phase, template=template).observe(time.time() - start_time)
        clone_request_total.labels(result="success" if success else "failed", template=template).inc()

    await update_progress("init", "started", "Initializing clone")

    if not is_valid_bot_id(source_bot_id) or not is_valid_bot_id(target_bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    if source_bot_id == target_bot_id:
        return {"success": False, "error": "izvor i cilj ne mogu biti isti", "code": 400}

    # Provera da li cilj već postoji u registry
    sm = get_sessionmaker(_father_scoped(db_cfg))
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(
                BotRegistry.bot_id == target_bot_id,
                BotRegistry.status == "active",
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            raise RuntimeError(f"bot_id {target_bot_id} već postoji u registry")

    completed_steps = []  # For compensation rollback

    try:
        # 1. create_bot - kreira config fajl i registry red
        await update_progress("create_bot", "started", "Creating bot config and registry")
        created = await create_bot(
            target_bot_id, bot_token, owner_id, template, hosting, db_cfg,
        )
        if not created.get("success"):
            raise RuntimeError(f"create_bot failed: {created.get('error', 'unknown')}")
        completed_steps.append(("create_bot", target_bot_id))
        await update_progress("create_bot", "completed", "Bot config created")

        # 2. ensure_schema - kreira child šemu
        await update_progress("ensure_schema", "started", "Creating child schema")
        await clone_plan.ensure_schema(db_cfg, target_bot_id)
        completed_steps.append(("ensure_schema", target_bot_id))
        await update_progress("ensure_schema", "completed", "Schema created")

        # 3. backup - izvor + father registry
        await update_progress("backup", "started", "Backing up source")
        await _backup_all(db_cfg, source_bot_id)
        await update_progress("backup", "completed", "Backup completed")

        # 4. plan_clone - read-only plan sa gate pariteta
        await update_progress("plan_clone", "started", "Generating clone plan")
        plan = await clone_plan.plan_clone(
            db_cfg,
            source_bot_id=source_bot_id,
            target_bot_id=target_bot_id,
            owner_id=owner_id,
            template=template,
            hosting=hosting,
            include_profile=include_profile,
            include_operational=include_operational,
        )
        if not plan.get("success"):
            raise RuntimeError(f"plan_clone failed: {plan.get('error', 'unknown')}")
        if not plan.get("structure_parity", {}).get("ok"):
            raise RuntimeError(f"paritet strukture neuspeo: {plan['structure_parity'].get('mismatch')}")
        await update_progress("plan_clone", "completed", "Plan generated")

        # 5. publish_profile - kopira profile podatke, vraća id_map
        await update_progress("publish_profile", "started", "Publishing profile data")
        employees_data = plan.get("entities", {}).get("employees", [])
        published = await publish_profile(
            bot_id=target_bot_id,
            owner_telegram_id=owner_id,
            template=template,
            employees=employees_data,
            db_cfg=db_cfg,
            source=source_bot_id,
        )
        if not published.get("success"):
            raise RuntimeError(f"publish_profile failed: {published.get('error', 'unknown')}")
        id_map = published.get("id_map", {})
        completed_steps.append(("publish_profile", id_map))
        await update_progress("publish_profile", "completed", "Profile published")

        # 6. copy_operational - kopira operativne podatke sa id_map
        if include_operational:
            await update_progress("copy_operational", "started", "Copying operational data")
            columns = plan.get("clone_columns", {})
            entities = plan.get("entities")
            copied = await copy_operational(
                db_cfg, source_bot_id, target_bot_id, columns, id_map,
                entities=entities, telegram_map=telegram_map,
            )
            if not copied.get("success"):
                raise RuntimeError(f"copy_operational failed: {copied.get('error', 'unknown')}")
            await update_progress("copy_operational", "completed", "Operational data copied")
        # 6b. verify_clone - read-only provera broj redova po tabeli
        await update_progress("verify_clone", "started", "Verifying clone")
        verified = await verify_clone(db_cfg, target_bot_id, plan)
        if not verified.get("success"):
            await mark_clone_failed(db_cfg, target_bot_id, verified.get("error", "verifikacija neuspešna"))
            raise RuntimeError(f"verify_clone failed: {verified.get('error', 'unknown')}")
        await update_progress("verify_clone", "completed", "Clone verified")

        # 7. set_cloned_from - provenance
        await set_cloned_from(db_cfg, target_bot_id, source_bot_id)

        # 8. archive_source (opciono)
        archived = {"success": False}
        if archive_source_flag:
            await update_progress("archive_source", "started", "Archiving source")
            archived = await archive_source(db_cfg, source_bot_id)
            await update_progress("archive_source", "completed", "Source archived")

        result = {
            "success": True,
            "source_bot_id": source_bot_id,
            "target_bot_id": target_bot_id,
            "cloned_from": source_bot_id,
            "archived": archived.get("success", False),
            "clone_id": clone_id,
        }

        # Store for idempotency
        if idempotency_key:
            await _store_idempotency(redis_client, idempotency_key, result)

        # Record success metrics
        record_metric("total", True)

        await update_progress("complete", "success", "Clone completed successfully")
        return result

    except Exception as exc:
        logger.exception("kloniranje %s -> %s palo", source_bot_id, target_bot_id)

        # Compensation: rollback completed steps in reverse order
        await update_progress("compensation", "started", f"Rolling back due to: {exc}")
        for step_name, step_data in reversed(completed_steps):
            try:
                await _rollback_step(db_cfg, step_name, step_data, target_bot_id)
            except Exception as rollback_exc:
                logger.error("Rollback %s failed: %s", step_name, rollback_exc)

        await mark_clone_failed(db_cfg, target_bot_id, str(exc))

        error_result = {
            "success": False,
            "error": f"kloniranje nije uspelo: {exc}",
            "code": 500,
            "status": "clone_failed",
            "clone_id": clone_id,
        }

        # Store error in DLQ
        await _publish_dlq(redis_client, clone_id, error_result)

        # Record failure metrics
        record_metric("total", False)

        await update_progress("failed", "error", str(exc))
        return error_result


async def _rollback_step(db_cfg: DatabaseConfig, step_name: str, step_data, target_bot_id: str):
    """Rollback a completed step during compensation."""
    sm = get_sessionmaker(_father_scoped(db_cfg))

    if step_name == "create_bot":
        # Delete bot registry entry
        async with sm() as session:
            await session.execute(
                "DELETE FROM father.bot_registry WHERE bot_id = :bid",
                {"bid": target_bot_id}
            )
            await session.commit()

    elif step_name == "ensure_schema":
        # Drop child schema
        from src.database import get_engine
        engine = get_engine(db_cfg)
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{target_bot_id}" CASCADE'))

    elif step_name == "publish_profile":
        # Delete profile tables data
        tables = ["services", "employees", "categories", "locations"]
        async with sm() as session:
            for table in tables:
                await session.execute(
                    f'DELETE FROM "{target_bot_id}"."{table}"'
                )
            await session.commit()

    elif step_name == "copy_operational":
        # Delete operational tables data
        tables = ["appointments", "recurring_rules", "employee_schedules",
                  "employee_services", "client_history"]
        async with sm() as session:
            for table in tables:
                await session.execute(
                    f'DELETE FROM "{target_bot_id}"."{table}"'
                )
            await session.commit()



async def list_clone_sources(db_cfg: DatabaseConfig | None) -> list[dict]:
    """Aktivni botovi koji mogu biti izvor; čita se iz `father` šeme, ne iz ciljne."""
    if not db_cfg:
        return []
    from src.database import get_sessionmaker
    from src.models.father import BotRegistry
    from src.services.bot_publisher import _father_scoped

    sm = get_sessionmaker(_father_scoped(db_cfg))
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


async def verify_clone(
    db_cfg: DatabaseConfig, target_bot_id: str, plan: dict
) -> dict:
    """
    Read-only verifikacija da ciljna šema ima iste broj redove po tabeli
    kao što plan navodi u plan['operational'].

    Vraća: {"success": True} | {"success": False, "error": ..., "code": 409, "mismatch": {...}}
    """
    expected = plan.get("operational", {})
    if not expected:
        return {"success": False, "error": "plan nema operational sekciju", "code": 409}

    actual = await clone_plan.count_rows(db_cfg, target_bot_id)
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
    await asyncio.to_thread(backup_schema, db_cfg, _schema_name(source_bot_id), "clone_src")
    await asyncio.to_thread(backup_schema, db_cfg, FATHER_SCHEMA, "clone_registry")


async def mark_clone_failed(db_cfg: DatabaseConfig, bot_id: str, error: str) -> dict:
    logger.warning("klon %s neuspeo: %s", bot_id, error)
    sm = get_sessionmaker(_father_scoped(db_cfg))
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
        await redis_client.hset(f"clone:progress:{clone_id}", mapping={
            k: json.dumps(v) if not isinstance(v, str) else v
            for k, v in progress.items()
        })
        await redis_client.expire(f"clone:progress:{clone_id}", ttl)


async def _get_progress(redis_client, clone_id: str):
    """Get clone progress."""
    if not redis_client or not clone_id:
        return None
    data = await redis_client.hgetall(f"clone:progress:{clone_id}")
    if data:
        return {k: json.loads(v) if v.startswith('{') or v.startswith('[') else v
                for k, v in data.items()}
    return None


async def _publish_dlq(redis_client, clone_id: str, error: dict):
    """Publish failed clone to DLQ."""
    if redis_client:
        await redis_client.lpush("clone:dlq", json.dumps({
            "clone_id": clone_id,
            "error": error,
            "timestamp": time.time(),
        }))


# SLO Metrics
clone_request_total = Counter('clone_request_total', 'Total clone requests', ['result', 'template'])
clone_duration_seconds = Histogram('clone_duration_seconds', 'Clone duration', ['phase', 'template'])
clone_queue_wait_seconds = Histogram('clone_queue_wait_seconds', 'Queue wait time')
