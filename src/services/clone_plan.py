from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import text

from src.config import DatabaseConfig
from src.database import child_session, get_engine, init_schema
from src.father.auth import _get_master_key
from src.father.validation import is_valid_bot_id

PROFILE_TABLES = ("owners", "services", "employees")
CLONE_TABLES = (
    "recurring_rules",
    "employee_schedules",
    "employee_services",
    "appointments",
    "client_history",
)
ALL_TABLES = PROFILE_TABLES + CLONE_TABLES


async def ensure_schema(db_cfg: DatabaseConfig, bot_id: str) -> None:
    """Kreira ciljnu child šemu i njene tabele ako već ne postoje."""
    from src.models.child import Base

    schema = bot_id.replace("-", "_")
    engine = get_engine(db_cfg)
    await init_schema(engine, schema)
    child_tables = [t for t in Base.metadata.tables.values() if not t.schema]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=child_tables)


async def read_columns(db_cfg: DatabaseConfig, bot_id: str) -> dict[str, list[str]]:
    async with child_session(db_cfg, bot_id) as session:
        result = await session.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = :schema ORDER BY table_name, ordinal_position"
            ),
            {"schema": bot_id.replace("-", "_")},
        )
        rows = result.all()
    grouped: dict[str, list[str]] = {}
    for table, column in rows:
        grouped.setdefault(table, []).append(column)
    return grouped


def compare_parity(source_cols: dict, target_cols: dict) -> dict:
    mismatch: dict[str, dict[str, list[str]]] = {}
    skipped: list[str] = []
    for table in ALL_TABLES:
        if table not in source_cols:
            skipped.append(table)
            continue
        if table not in target_cols:
            mismatch[table] = {"missing_in_target": list(source_cols[table])}
            continue
        source_set = set(source_cols[table])
        target_set = set(target_cols[table])
        missing = sorted(source_set - target_set)
        extra = sorted(target_set - source_set)
        if missing or extra:
            entry = {}
            if missing:
                entry["missing_in_target"] = missing
            if extra:
                entry["extra_in_target"] = extra
            mismatch[table] = entry
    return {
        "ok": not any("missing_in_target" in v for v in mismatch.values()),
        "mismatch": mismatch,
        "skipped": skipped,
    }


async def count_rows(db_cfg: DatabaseConfig, bot_id: str) -> dict[str, int]:
    schema = bot_id.replace("-", "_")
    parts = [
        f"SELECT '{table}' AS table_name, count(*) AS n "
        f'FROM "{schema}"."{table}"'
        for table in ALL_TABLES
    ]
    async with child_session(db_cfg, bot_id) as session:
        result = await session.execute(text(" UNION ALL ".join(parts)))
        return {row[0]: int(row[1]) for row in result.all()}


def expected_columns() -> dict[str, list[str]]:
    from src.models.child import Base

    out: dict[str, list[str]] = {}
    for table in ALL_TABLES:
        meta = Base.metadata.tables.get(table)
        if meta is not None:
            out[table] = [c.name for c in meta.columns]
    return out


def _now_aware() -> datetime:
    return datetime.now(tz=timezone.utc)


def _now_iso() -> str:
    # Use Z suffix instead of +00:00 to avoid URL encoding issues (+ -> space)
    return datetime.now(tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def make_plan_token(
    source_bot_id: str, target_bot_id: str, counts: dict[str, int]
) -> str:
    import logging
    logger = logging.getLogger(__name__)
    import logging; logger = logging.getLogger(__name__); logger.warning(f"make_plan_token: source={source_bot_id}, target={target_bot_id}, counts={counts}"); payload = "|".join(
        [source_bot_id, target_bot_id] + [f"{k}={counts[k]}" for k in sorted(counts)]
    )
    stamp = _now_iso()
    body = f"{payload}|{stamp}"
    import logging; logger = logging.getLogger(__name__); logger.warning(f"make_plan_token: master_key={_get_master_key()[:10]}..."); digest = hmac.new(
        _get_master_key().encode(), body.encode(), hashlib.sha256
    ).hexdigest()
    return f"{stamp}|{digest}"


def verify_plan_token(
    token: str, source_bot_id: str, target_bot_id: str, counts: dict[str, int]
) -> bool:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"verify_plan_token ENTRY v2: token={token[:20]}..., source={source_bot_id}, target={target_bot_id}, counts={counts}")
    try:
        stamp, digest = token.split("|", 1)
        # Handle Z suffix (UTC) - fromisoformat in Python 3.11+ handles Z
        stamp_for_parse = stamp
        if stamp.endswith('Z'):
            stamp_for_parse = stamp[:-1] + '+00:00'
        issued = datetime.fromisoformat(stamp_for_parse)
    except (AttributeError, TypeError, ValueError) as e:
        return False
    if _now_aware() - issued > timedelta(minutes=15):
        return False
    import logging; logger = logging.getLogger(__name__); logger.warning(f"make_plan_token: source={source_bot_id}, target={target_bot_id}, counts={counts}"); payload = "|".join(
        [source_bot_id, target_bot_id] + [f"{k}={counts[k]}" for k in sorted(counts)]
    )
    logger.warning(f"verify_plan_token: source={source_bot_id}, target={target_bot_id}, counts={counts}, stamp={stamp}, payload={payload}")
    # Use original stamp (with Z) for HMAC, same as make_plan_token
    expected = hmac.new(
        _get_master_key().encode(), f"{payload}|{stamp}".encode(), hashlib.sha256
    ).hexdigest()
    match = hmac.compare_digest(digest, expected)
    if not match:
        logger.warning(f"verify_plan_token: HMAC mismatch. source={source_bot_id}, target={target_bot_id}, counts={counts}, stamp={stamp}")
        logger.warning(f"  expected={expected}, got={digest}")
        return False
    return match


async def read_source_profile(db_cfg: DatabaseConfig, source: str | None) -> dict | None:
    """Čita profil izvornog bota; None kad nema izvora ili je nevalidan."""
    if not source or not is_valid_bot_id(source):
        return None
    async with child_session(db_cfg, source) as session:
        owner_row = (
            await session.execute(text('SELECT "id", "name", "telegram_id" FROM "owners" LIMIT 1'))
        ).first()
        if owner_row is None:
            return None
        owner_id, owner_name, owner_telegram_id = owner_row
        svc_rows = (
            await session.execute(
                text(
                    'SELECT "id", "name", "description", "duration_minutes", "price" '
                    'FROM "services" ORDER BY "id"'
                )
            )
        ).all()
        emp_rows = (
            await session.execute(
                text(
                    'SELECT "id", "name", "phone", "telegram_id" '
                    'FROM "employees" ORDER BY "id"'
                )
            )
        ).all()
        rule_ids = (
            await session.execute(
                text(
                    'SELECT r."id" FROM "recurring_rules" r '
                    'WHERE EXISTS (SELECT 1 FROM "appointments" a '
                    'WHERE a."recurring_rule_id" = r."id") ORDER BY r."id"'
                )
            )
        ).scalars().all()
    return {
        "owner_id": owner_id,
        "owner_name": owner_name,
        "owner_telegram_id": owner_telegram_id,
        "services": [
            SimpleNamespace(
                source_id=r[0],
                name=r[1],
                description=r[2],
                duration_minutes=r[3],
                price=r[4],
            )
            for r in svc_rows
        ],
        "employees": [
            {"source_id": r[0], "name": r[1], "phone": r[2], "telegram_id": r[3]}
            for r in emp_rows
        ],
        "recurring_rule_ids": [(str(i), i) for i in rule_ids],
    }


def _entities(profile: dict | None) -> dict[str, list[dict]]:
    if not profile:
        return {"owners": [], "services": [], "employees": []}
    return {
        "owners": [{"source_id": profile["owner_id"], "name": "vlasnik", "telegram_id": profile.get("owner_telegram_id")}],
        "services": [
            {"source_id": s.source_id, "name": s.name} for s in profile["services"]
        ],
        "employees": [
            {"source_id": e["source_id"], "name": e["name"], "telegram_id": e.get("telegram_id")}
            for e in profile["employees"]
        ],
    }


async def plan_clone(
    db_cfg: DatabaseConfig,
    source_bot_id: str,
    target_bot_id: str,
    owner_id: int | None = None,
    template: str | None = None,
    hosting: str | None = None,
    include_profile: bool = True,
    include_operational: bool = True,
) -> dict:
    if not is_valid_bot_id(source_bot_id) or not is_valid_bot_id(target_bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    if source_bot_id == target_bot_id:
        return {"success": False, "error": "izvor i cilj ne mogu biti isti", "code": 400}

    source_cols = await read_columns(db_cfg, source_bot_id)
    parity = compare_parity(source_cols, expected_columns())
    counts = await count_rows(db_cfg, source_bot_id)
    profile = await read_source_profile(db_cfg, source_bot_id)

    return {
        "success": True,
        "source_bot_id": source_bot_id,
        "target_bot_id": target_bot_id,
        "owner_id": owner_id,
        "template": template,
        "hosting": hosting,
        "plan_token": make_plan_token(source_bot_id, target_bot_id, counts),
        "include_profile": include_profile,
        "include_operational": include_operational,
        "operational": {table: counts.get(table, 0) for table in CLONE_TABLES},
        "profile_counts": {table: counts.get(table, 0) for table in PROFILE_TABLES},
        "structure_parity": parity,
        "owner_name": profile["owner_name"] if profile else "",
        "clone_columns": {
            table: source_cols.get(table, []) for table in CLONE_TABLES
        },
        "entities": _entities(profile),
    }
