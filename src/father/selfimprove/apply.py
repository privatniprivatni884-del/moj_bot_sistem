from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import child_session, get_sessionmaker
from src.models.child import KnowledgeBase, Location, Owner, ScheduleOverride, Service
from src.models.father import FATHER_SCHEMA, AiDecision, AiDecisionLog

logger = logging.getLogger(__name__)

__all__ = ["apply_proposal"]


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )


async def _get_owner_id(session) -> int | None:
    result = await session.execute(select(Owner).limit(1))
    owner = result.scalar_one_or_none()
    return owner.id if owner else None


async def _record_applied(db_cfg: DatabaseConfig, decision: dict) -> None:
    decision_id = decision.get("id") or decision.get("decision_id")
    if not decision_id:
        return
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        row = await session.get(AiDecision, decision_id)
        if row is None:
            return
        previous_status = row.status
        row.status = "applied"
        row.executed_at = datetime.now(timezone.utc)
        session.add(
            AiDecisionLog(
                decision_id=decision_id,
                event_type="applied",
                previous_status=previous_status,
                new_status="applied",
                actor="agent",
            )
        )
        await session.commit()


async def apply_proposal(bot_id: str, decision: dict) -> tuple[bool, str]:
    details = decision.get("details") or "{}"
    try:
        details = json.loads(details) if isinstance(details, str) else details
    except Exception:
        details = {}
    gap_type = details.get("gap_type")

    try:
        db_cfg = _load_father_db_cfg()
        async with child_session(db_cfg, bot_id) as session:
            owner_id = await _get_owner_id(session)
            if not owner_id:
                return False, "vlasnik nije prona\u0111en"

            if gap_type == "service":
                name = details.get("name", "")
                if not name:
                    return False, "nedostaje naziv"
                if details.get("price") in (None, ""):
                    return False, "nedostaje cena"
                try:
                    price = int(float(details.get("price")))
                except (TypeError, ValueError):
                    return False, "neispravna cena"
                if details.get("duration_minutes") in (None, ""):
                    return False, "nedostaje trajanje"
                try:
                    duration_minutes = int(float(details.get("duration_minutes")))
                except (TypeError, ValueError):
                    return False, "neispravno trajanje"
                exists = await session.execute(
                    select(Service).where(
                        Service.owner_id == owner_id, Service.name == name
                    )
                )
                if exists.scalar_one_or_none():
                    return False, "usluga ve\u0107 postoji"
                session.add(
                    Service(
                        owner_id=owner_id,
                        name=name,
                        duration_minutes=duration_minutes,
                        price=price,
                    )
                )
            elif gap_type == "location":
                address = details.get("address", "")
                if not address:
                    return False, "nedostaje adresa"
                exists = await session.execute(
                    select(Location).where(Location.owner_id == owner_id)
                )
                if exists.scalars().first():
                    return False, "lokacija ve\u0107 postoji"
                session.add(
                    Location(
                        owner_id=owner_id,
                        name=details.get("name") or address or "Lokacija",
                        address=address,
                    )
                )
            elif gap_type == "schedule_override":
                day_raw = details.get("day")
                if day_raw in (None, ""):
                    return False, "nedostaje termin"
                try:
                    override_date = (
                        day_raw
                        if isinstance(day_raw, date)
                        else date.fromisoformat(str(day_raw))
                    )
                    start_raw = details.get("start")
                    end_raw = details.get("end")
                    start_time = (
                        time.fromisoformat(str(start_raw)) if start_raw else None
                    )
                    end_time = time.fromisoformat(str(end_raw)) if end_raw else None
                except (TypeError, ValueError):
                    return False, "neispravan format termina"
                exists = await session.execute(
                    select(ScheduleOverride).where(
                        ScheduleOverride.owner_id == owner_id,
                        ScheduleOverride.override_date == override_date,
                    )
                )
                if exists.scalar_one_or_none():
                    return False, "termin ve\u0107 postoji"
                session.add(
                    ScheduleOverride(
                        owner_id=owner_id,
                        override_date=override_date,
                        is_closed=False,
                        start_time=start_time,
                        end_time=end_time,
                    )
                )
            elif gap_type == "kb_answer":
                question = details.get("question", "")
                exists = await session.execute(
                    select(KnowledgeBase).where(
                        KnowledgeBase.owner_id == owner_id,
                        KnowledgeBase.question == question,
                    )
                )
                if exists.scalar_one_or_none():
                    return False, "odgovor ve\u0107 postoji"
                session.add(
                    KnowledgeBase(
                        owner_id=owner_id, question=question, answer=details.get("answer", "")
                    )
                )
            else:
                return False, f"nepoznat tip: {gap_type}"

            await session.commit()

        await _record_applied(db_cfg, decision)
    except Exception:
        logger.exception("apply_proposal failed (bot_id=%s)", bot_id)
        return False, "gre\u0161ka pri upisu"

    return True, "podatak dodat"
