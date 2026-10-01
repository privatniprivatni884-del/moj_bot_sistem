from __future__ import annotations

from pathlib import Path

import toml
from sqlalchemy import select, text

from scripts.create_bot import create_config, generate_bot_id
from src.config import Config, DatabaseConfig
from src.database import child_session, get_sessionmaker
from src.father.validation import is_valid_bot_id
from src.models.child import Employee, Owner, Service
from src.models.father import FATHER_SCHEMA, BotRegistry
from src.profile_loader import apply_template_to_config
from src.services.onboarding import _sync_locations, _sync_schedules
from src.templates import load_template

__all__ = ["create_config", "generate_bot_id", "create_bot", "publish_profile", "get_profile"]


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


def _father_scoped(cfg: DatabaseConfig) -> DatabaseConfig:
    return cfg.model_copy(update={"db_schema": FATHER_SCHEMA})


def _build_config(owner_telegram_id: int, template: str, template_data: dict) -> Config:
    cfg = {
        "bot": {
            "token_encrypted": "unused",
            "owner_id": owner_telegram_id,
        },
        "log_level": "INFO",
    }
    cfg = apply_template_to_config(template_data, cfg)
    cfg["bot"]["template"] = template
    return Config(**cfg)


async def create_bot(
    bot_id: str,
    token: str,
    owner_id: int,
    template: str,
    hosting: str,
    db_cfg: DatabaseConfig | None = None,
    config_dir: Path = Path("config"),
) -> dict:
    if not is_valid_bot_id(bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    db_cfg = db_cfg or _load_father_db_cfg()
    config_path = config_dir / f"{bot_id}.toml"
    if config_path.exists():
        return {"success": False, "error": "bot_id već postoji", "code": 409}

    sm = get_sessionmaker(_father_scoped(db_cfg))
    async with sm() as session:
        result = await session.execute(select(BotRegistry).where(BotRegistry.bot_id == bot_id))
        existing = result.scalar_one_or_none()
    if existing:
        return {"success": False, "error": "bot_id već postoji", "code": 409}

    from src.godfather.orchestrator import OrchestratorError, pick_father, spawn_father

    father = await pick_father(db_cfg)
    if father is None:
        try:
            await spawn_father(db_cfg)
        except OrchestratorError as exc:
            return {"success": False, "error": str(exc), "code": 503}
        father = await pick_father(db_cfg)
        if father is None:
            return {
                "success": False,
                "error": "nema dostupnog fathera pod limitom",
                "code": 503,
            }
    father_id, father_url, father_schema = father

    path = create_config(
        bot_id, token, owner_id, template, config_dir,
        extra_sections={"father": {"api_url": father_url}},
    )
    raw = toml.load(path)
    encrypted = raw["bot"]["token_encrypted"]

    async with sm() as session:
        await session.execute(
            text(
                f'INSERT INTO "{father_schema}".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, "
                "status, is_active, cross_learning_enabled, privacy_kb_propagation, "
                "privacy_schedule_mining, privacy_missing_service, cross_template_enabled, father_id) "
                "VALUES (:b, :t, :o, :tp, 'active', 1, 1, 1, 1, 1, 0, :fid)"
            ),
            {
                "b": bot_id,
                "t": encrypted,
                "o": owner_id,
                "tp": template,
                "fid": father_id,
            },
        )
        await session.commit()

    return {"success": True, "bot_id": bot_id, "config_path": str(path), "hosting": hosting}


async def _upsert_owner(session, cfg: Config, owner_telegram_id: int) -> Owner:
    result = await session.execute(select(Owner).where(Owner.telegram_id == owner_telegram_id))
    owner = result.scalar_one_or_none()
    if owner is None:
        owner = Owner(
            telegram_id=owner_telegram_id,
            name=f"Owner {owner_telegram_id}",
            timezone=cfg.bot.timezone,
            language=cfg.bot.language,
        )
        session.add(owner)
        await session.flush()
    return owner


async def _upsert_services(session, owner_id: int, services: list) -> int:
    result = await session.execute(select(Service.name).where(Service.owner_id == owner_id))
    existing = {row[0] for row in result.all()}
    created = 0
    for svc in services:
        if svc.name not in existing:
            session.add(
                Service(
                    owner_id=owner_id,
                    name=svc.name,
                    description=svc.description,
                    duration_minutes=svc.duration_minutes,
                    price=svc.price,
                )
            )
            created += 1
    return created


async def _upsert_employee(session, owner_id: int, emp: dict) -> Employee:
    name = emp.get("name")
    telegram_id = emp.get("telegram_id")
    result = await session.execute(
        select(Employee).where(Employee.owner_id == owner_id, Employee.name == name)
    )
    employee = result.scalar_one_or_none()
    if employee:
        if telegram_id is not None:
            employee.telegram_id = telegram_id
        employee.phone = emp.get("phone", employee.phone)
        return employee
    employee = Employee(
        owner_id=owner_id,
        name=name,
        telegram_id=telegram_id,
        phone=emp.get("phone", ""),
    )
    session.add(employee)
    await session.flush()
    return employee


async def publish_profile(
    bot_id: str,
    owner_telegram_id: int,
    template: str,
    employees: list | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> dict:
    if not is_valid_bot_id(bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    db_cfg = db_cfg or _load_father_db_cfg()
    template_data = load_template(template)
    cfg = _build_config(owner_telegram_id, template, template_data)

    async with child_session(db_cfg, bot_id) as session:
        owner = await _upsert_owner(session, cfg, owner_telegram_id)
        services_created = await _upsert_services(session, owner.id, cfg.bot.services)
        await _sync_schedules(cfg, session, owner)
        await _sync_locations(cfg, session, owner)

        employee_names: list[str] = []
        if employees:
            for emp in employees:
                employee = await _upsert_employee(session, owner.id, emp)
                employee_names.append(employee.name)
        else:
            result = await session.execute(select(Employee).where(Employee.owner_id == owner.id))
            employee_names = [e.name for e in result.scalars().all()]

        await session.commit()

    return {
        "services_created": services_created,
        "owner": owner_telegram_id,
        "employees": employee_names,
    }


async def get_profile(bot_id: str, db_cfg: DatabaseConfig | None = None) -> dict:
    if not is_valid_bot_id(bot_id):
        raise RuntimeError("neispravan bot_id")
    db_cfg = db_cfg or _load_father_db_cfg()
    async with child_session(db_cfg, bot_id) as session:
        owner = (await session.execute(select(Owner).limit(1))).scalar_one_or_none()
        employees = (
            (await session.execute(select(Employee).where(Employee.is_active.is_(True))))
            .scalars()
            .all()
        )
        services = (await session.execute(select(Service))).scalars().all()

    return {
        "owner": {"telegram_id": owner.telegram_id, "name": owner.name} if owner else None,
        "employees": [e.name for e in employees],
        "services": [
            {
                "name": s.name,
                "duration_minutes": s.duration_minutes,
                "price": s.price,
            }
            for s in services
        ],
    }
