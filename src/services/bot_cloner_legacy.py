"""Legacy put kloniranja (bez idempotency/progress/DLQ).

Izdvojeno iz `src/services/bot_cloner.py` da taj fajl ostane ispod limita od 400
linija (kućni red). Zavisnosti koje testovi patch-uju na fasadnom modulu
(`get_sessionmaker`, `_father_scoped`, `clone_plan`, `_backup_all`, `verify_clone`,
`mark_clone_failed`, `set_cloned_from`, `archive_source`) učitavaju se **lenjo iz
fasade** (`src.services.bot_cloner`), da patch i dalje važi.
"""

from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.father.validation import is_valid_bot_id

logger = logging.getLogger(__name__)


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
    from sqlalchemy import select

    from src.models.father import BotRegistry
    from src.services import bot_cloner as _facade
    from src.services.bot_publisher import create_bot, publish_profile
    from src.services.data_clone import copy_operational

    clone_plan = _facade.clone_plan

    if not is_valid_bot_id(source_bot_id) or not is_valid_bot_id(target_bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    if source_bot_id == target_bot_id:
        return {"success": False, "error": "izvor i cilj ne mogu biti isti", "code": 400}

    # Provera da li cilj već postoji u registry
    sm = _facade.get_sessionmaker(_facade._father_scoped(db_cfg))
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
        await _facade._backup_all(db_cfg, source_bot_id)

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
        verified = await _facade.verify_clone(db_cfg, target_bot_id, plan)
        if not verified.get("success"):
            await _facade.mark_clone_failed(
                db_cfg, target_bot_id, verified.get("error", "verifikacija neuspešna")
            )
            return verified

        # 8. set_cloned_from - provenance
        await _facade.set_cloned_from(db_cfg, target_bot_id, source_bot_id)

        # 9. archive_source (opciono)
        archived = {"success": False}
        if archive_source_flag:
            archived = await _facade.archive_source(db_cfg, source_bot_id)

        return {
            "success": True,
            "source_bot_id": source_bot_id,
            "target_bot_id": target_bot_id,
            "cloned_from": source_bot_id,
            "archived": archived.get("success", False),
        }

    except Exception as exc:
        logger.exception("kloniranje %s -> %s palo", source_bot_id, target_bot_id)
        await _facade.mark_clone_failed(db_cfg, target_bot_id, str(exc))
        return {
            "success": False,
            "error": f"kloniranje nije uspelo: {exc}",
            "code": 500,
            "status": "clone_failed",
        }
