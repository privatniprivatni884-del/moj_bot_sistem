from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from src.models.child import ImportLog, Service


def import_service_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"services_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    service_ids: list[int] = []
    for row in rows:
        svc = Service(
            owner_id=owner_id,
            name=row["name"],
            description="",
            duration_minutes=row["duration_minutes"],
            price=row["price"],
            is_active=True,
        )
        session.add(svc)
        session.flush()
        service_ids.append(svc.id)

    log.imported_services = len(service_ids)
    log.imported_service_ids = json.dumps(service_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_services(session: Session, log: ImportLog) -> int:
    if log.reverted_at is not None:
        return 0

    ids = json.loads(log.imported_service_ids) if log.imported_service_ids else []
    for sid in ids:
        svc = session.get(Service, sid)
        if svc:
            session.delete(svc)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)
