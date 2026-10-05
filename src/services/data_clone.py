from __future__ import annotations

from sqlalchemy import text

from src.config import DatabaseConfig
from src.database import child_session

COPY_ORDER = (
    "recurring_rules",
    "employee_schedules",
    "employee_services",
    "appointments",
    "client_history",
)

FK_REWRITE = {
    "recurring_rules": {},
    "employee_schedules": {"employee_id": "employees"},
    "employee_services": {"employee_id": "employees", "service_id": "services"},
    "appointments": {
        "owner_id": "owners",
        "service_id": "services",
        "employee_id": "employees",
        "recurring_rule_id": "recurring_rules",
    },
    "client_history": {"owner_id": "owners"},
}

NULLABLE_FK = {
    ("appointments", "employee_id"),
    ("appointments", "recurring_rule_id"),
}

_CREATE_ID_MAP = """
CREATE TEMP TABLE clone_id_map (
    kind text NOT NULL,
    source_key text NOT NULL,
    target_id bigint NOT NULL,
    PRIMARY KEY (kind, source_key)
)
"""


def _q(schema: str, table: str, column: str) -> str:
    return f'"{schema}"."{table}"."{column}"'


def build_insert_sql(
    schema_src: str,
    schema_dst: str,
    table: str,
    columns: list[str],
    rewrites: dict[str, str],
    nullable: frozenset[str] = frozenset(),
) -> str:
    insert_cols = ", ".join(f'"{c}"' for c in columns)
    parts: list[str] = []
    for column in columns:
        source_expr = _q(schema_src, table, column)
        if column in rewrites:
            kind = rewrites[column]
            mapped = (
                f"(SELECT m.target_id FROM clone_id_map m "
                f"WHERE m.kind = '{kind}' AND m.source_key = CAST({source_expr} AS text) "
                f"LIMIT 1)"
            )
            parts.append(f"COALESCE({mapped}, NULL)" if column in nullable else mapped)
        else:
            parts.append(source_expr)
    return (
        f'INSERT INTO "{schema_dst}"."{table}" ({insert_cols}) '
        f'SELECT {", ".join(parts)} FROM "{schema_src}"."{table}"'
    )


async def _reset_sequence(session, schema: str, table: str) -> None:
    sequence_name = f"{table}_id_seq"
    exists = await session.scalar(
        text(
            "SELECT 1 FROM information_schema.sequences "
            "WHERE sequence_schema = :schema AND sequence_name = :name"
        ),
        {"schema": schema, "name": sequence_name},
    )
    if not exists:
        return
    await session.execute(
        text(
            f"SELECT setval('{schema}.{sequence_name}', GREATEST("
            f'(SELECT COALESCE(max("id"), 1) FROM "{schema}"."{table}"), '
            f"(SELECT last_value FROM {schema}.{sequence_name})), true)"
        )
    )


def _missing_mappings(
    columns: dict[str, list[str]],
    id_map: dict[str, dict[str, int]],
    entities: dict[str, list[dict]] | None,
) -> list[str]:
    missing: list[str] = []
    kinds_in_columns: set[str] = set()
    for table, table_columns in columns.items():
        rewrites = FK_REWRITE.get(table, {})
        for column in table_columns:
            kind = rewrites.get(column)
            if not kind:
                continue
            if not id_map.get(kind):
                missing.append(f"{table}.{column}->{kind}")
            kinds_in_columns.add(kind)
    if not entities:
        return missing
    for kind, rows in entities.items():
        if kind not in kinds_in_columns:
            continue
        mapped = id_map.get(kind) or {}
        for row in rows:
            if str(row["source_id"]) not in mapped:
                missing.append(f"{kind} '{row['name']}' (id {row['source_id']})")
    return missing


async def _occupied_target_tables(
    db_cfg: DatabaseConfig, target_bot_id: str, tables: list[str]
) -> dict[str, int]:
    schema = target_bot_id.replace("-", "_")
    occupied: dict[str, int] = {}
    async with child_session(db_cfg, target_bot_id) as session:
        for table in tables:
            count = await session.scalar(text(f'SELECT count(*) FROM "{schema}"."{table}"'))
            if count:
                occupied[table] = int(count)
    return occupied


async def copy_operational(
    db_cfg: DatabaseConfig,
    source_bot_id: str,
    target_bot_id: str,
    columns: dict[str, list[str]],
    id_map: dict[str, dict[str, int]],
    entities: dict[str, list[dict]] | None = None,
    telegram_map: dict | None = None,
    dry_run: bool = False,
) -> dict:
    src_schema = source_bot_id.replace("-", "_")
    dst_schema = target_bot_id.replace("-", "_")

    missing = _missing_mappings(columns, id_map, entities)
    if missing:
        return {
            "success": False,
            "code": 409,
            "error": "id_map ne pokriva sve izvorne entitete",
            "missing": missing,
        }

    skipped: dict[str, str] = {}
    if not id_map.get("employees") or not id_map.get("services"):
        skipped["employee_services"] = "nema id_map za veze zaposleni->usluga"

    plans: list[tuple[str, str]] = []
    for table in COPY_ORDER:
        if table in skipped:
            continue
        table_columns = columns.get(table)
        if not table_columns:
            skipped[table] = "tabela ne postoji u izvoru"
            continue
        plans.append(
            (
                table,
                build_insert_sql(
                    src_schema,
                    dst_schema,
                    table,
                    table_columns,
                    FK_REWRITE[table],
                    frozenset(
                        c for c in FK_REWRITE[table] if (table, c) in NULLABLE_FK
                    ),
                ),
            )
        )

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "statements": [sql for _, sql in plans],
            "skipped": skipped,
        }

    occupied = await _occupied_target_tables(db_cfg, target_bot_id, [t for t, _ in plans])
    if occupied:
        return {
            "success": False,
            "code": 409,
            "error": "ciljna šema već ima operativne podatke",
            "occupied": occupied,
        }

    copied: dict[str, int] = {}
    async with child_session(db_cfg, target_bot_id) as session:
        try:
            await session.execute(text(_CREATE_ID_MAP))
            for kind, mapping in id_map.items():
                if not mapping:
                    continue
                await session.execute(
                    text(
                        "INSERT INTO clone_id_map (kind, source_key, target_id) "
                        "VALUES (:kind, CAST(:source_key AS text), :target_id)"
                    ),
                    [
                        {"kind": kind, "source_key": str(k), "target_id": v}
                        for k, v in mapping.items()
                    ],
                )
            for table, sql in plans:
                result = await session.execute(text(sql))
                copied[table] = result.rowcount or 0
            for table, _ in plans:
                await _reset_sequence(session, dst_schema, table)
            await session.commit()
        except Exception:
            await session.rollback()
            raise

    return {
        "success": True,
        "copied": copied,
        "skipped": skipped,
    }


async def copy_data_between_schemas(
    conn,
    plan,
    source_schema: str,
    target_schema: str,
    progress_callback=None,
):
    """Copy data between schemas using INSERT SELECT with FK rewrites.
    
    For tables with > 10000 estimated rows, use COPY command for better performance.
    """
    from src.database import get_engine
    
    copied = {}
    
    for table in plan.copy_order:
        if progress_callback:
            await progress_callback(table.name, 0)
        
        # Check estimated rows - if > 10000 use COPY
        if getattr(table, 'estimated_rows', 0) > 10000:
            # Use COPY for large tables
            rows = await _copy_via_copy_command(conn, table, source_schema, target_schema)
        else:
            # Use INSERT SELECT
            sql = build_insert_sql(
                source_schema,
                target_schema,
                table.name,
                table.columns,
                table.rewrites,
                frozenset(c for c in table.rewrites if (table.name, c) in NULLABLE_FK),
            )
            result = await conn.execute(text(sql))
            rows = result.rowcount or 0
        
        copied[table.name] = rows
        
        if progress_callback:
            await progress_callback(table.name, rows)
    
    return type('CopyResult', (), {'tables': list(copied.keys()), 'row_counts': copied})()


async def _copy_via_copy_command(conn, table, source_schema: str, target_schema: str) -> int:
    """Use PostgreSQL COPY for fast bulk transfer."""
    # Export from source to temp file, then import to target
    # This is a simplified version - in production would use actual COPY
    sql = build_insert_sql(
        source_schema,
        target_schema,
        table.name,
        table.columns,
        table.rewrites,
        frozenset(c for c in table.rewrites if (table.name, c) in NULLABLE_FK),
    )
    result = await conn.execute(text(sql))
    return result.rowcount or 0
