from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.child import ImportLog, Promotion, PromotionService, Service


def import_promotion_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"promotions_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    known = {
        s.name.strip().lower(): s
        for s in session.execute(
            select(Service).where(Service.owner_id == owner_id, Service.is_active)
        ).scalars().all()
    }

    promo_ids: list[int] = []
    for row in rows:
        promo = Promotion(
            owner_id=owner_id,
            title=row["title"],
            description="",
            start_date=row["start_date"],
            end_date=row["end_date"],
            discount_type=row["discount_type"],
            discount_value=row["discount_value"],
            is_active=True,
        )
        session.add(promo)
        session.flush()
        promo_ids.append(promo.id)
        for svc_name in row["services"]:
            svc = known.get(svc_name.strip().lower())
            if svc:
                session.add(PromotionService(promotion_id=promo.id, service_id=svc.id))

    log.imported_promotions = len(promo_ids)
    log.imported_promotion_ids = json.dumps(promo_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_promotions(session: Session, log: ImportLog) -> int:
    ids = json.loads(log.imported_promotion_ids) if log.imported_promotion_ids else []
    for pid in ids:
        session.execute(PromotionService.__table__.delete().where(PromotionService.promotion_id == pid))
        promo = session.get(Promotion, pid)
        if promo:
            session.delete(promo)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)
