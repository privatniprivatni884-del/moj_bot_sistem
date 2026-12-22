from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select, text

from scripts.create_bot import create_config, generate_bot_id
from src.config import Config, DatabaseConfig
from src.database import child_session, get_sessionmaker
from src.father.validation import is_valid_bot_id
from src.models.child import Employee, Owner, Service
from src.models.father import FATHER_SCHEMA, BotRegistry
from src.profile_loader import apply_template_to_config
from src.security import encrypt_token
from src.services.onboarding import _sync_locations, _sync_schedules
from src.templates import load_template

logger = logging.getLogger(__name__)

__all__ = [
    "create_config",
    "generate_bot_id",
    "create_bot",
    "publish_profile",
    "get_profile",
    "_pair_by_name",
]


def _pair_by_name(
    source_items: list[tuple[int, str]],
    target_objects: list,
    name_attr: str = "name",
) -> dict[str, int]:
    """Spaja izvorne (source_id, name) sa ciljnim objektima po imenu.

    Vraća mapu: str(source_id) -> target.id
    """
    target_by_name = {getattr(obj, name_attr): obj for obj in target_objects}
    result = {}
    for source_id, name in source_items:
        target_obj = target_by_name.get(name)
        if target_obj is None:
            raise ValueError(f"Nedostaje par za {name} (source_id={source_id})")
        result[str(source_id)] = target_obj.id
    return result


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


async def _validate_telegram_token(token: str) -> bool:
    """getMe validacija (fix NameError regresije iz 5e73c91, 20.12).

    Mrežna greška -> False + WARNING (token se NE loguje — curenje popravljeno).
    """
    import aiohttp

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"https://api.telegram.org/bot{token}/getMe",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return bool(data.get("ok", False))
                return False
    except Exception as exc:
        logger.warning("Token validation failed (%s)", type(exc).__name__)
        return False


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
    
    # Use father db_cfg as base, but we'll ensure child schema is set up later
    # by publish_profile which needs the correct database connection
    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host,
            port=default_cfg.database.port,
            user=default_cfg.database.user,
            password=default_cfg.database.password,
            database=default_cfg.database.database,
            db_schema=FATHER_SCHEMA,
        )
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
            await spawn_father(db_cfg, None, None, None)
        except (OrchestratorError, TypeError) as exc:
            return {"success": False, "error": str(exc), "code": 503}
        father = await pick_father(db_cfg)
        if father is None:
            return {
                "success": False,
                "error": "nema dostupnog fathera pod limitom",
                "code": 503,
            }
    father_id, father_url, father_schema = father

    # Telegram token validacija (F1.3: helper — testabilno, bez NameError, bez curenja tokena)
    if not await _validate_telegram_token(token):
        return {"success": False, "error": "neispravan Telegram token", "code": 400}

    path = create_config(
        bot_id, token, owner_id, template, config_dir,
        write_token=False,
        extra_sections={"father": {"api_url": father_url}},
    )
    encrypted = encrypt_token(token)

    async with sm() as session:
        await session.execute(
            text(
                f'INSERT INTO "{father_schema}".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, "
                "status, is_active, cross_learning_enabled, privacy_kb_propagation, "
                "privacy_schedule_mining, privacy_missing_service, cross_template_enabled, father_id) "
                "VALUES (:b, :t, :o, :tp, 'active', "
                ":a, :cl, :pk, :ps, :pm, :ct, :fid)"
            ),
            {
                "b": bot_id,
                "t": encrypted,
                "o": owner_id,
                "tp": template,
                "a": True,
                "cl": True,
                "pk": True,
                "ps": True,
                "pm": True,
                "ct": False,
                "fid": father_id,
            },
        )
        await session.commit()

    # Initialize child schema and tables (owners, services, schedule, locations)
    try:
        await publish_profile(
            bot_id=bot_id,
            owner_telegram_id=owner_id,
            template=template,
            employees=None,
            db_cfg=db_cfg,
        )
    except Exception as exc:
        logger.exception("publish_profile failed after create_bot")
        return {"success": False, "error": f"child schema init failed: {exc}", "code": 500}

    # Get template info for success message
    from src.templates import load_template
    try:
        tpl = load_template(template)
        svc_count = len(tpl.get("bot", {}).get("services", []))
    except Exception:
        svc_count = 0

    return {
        "success": True,
        "bot_id": bot_id,
        "config_path": str(path),
        "hosting": hosting,
        "message": f"Bot {bot_id} successfully created! Template: {template}, Services: {svc_count}",
    }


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


async def _upsert_services(session, owner_id: int, services: list) -> tuple[list[Service], int]:
    """Upsert services and return (list of all target Service objects, count of newly created)."""
    result = await session.execute(select(Service).where(Service.owner_id == owner_id))
    existing_by_name = {svc.name: svc for svc in result.scalars().all()}
    target_services = []
    created = 0
    for svc in services:
        if svc.name not in existing_by_name:
            new_svc = Service(
                owner_id=owner_id,
                name=svc.name,
                description=svc.description,
                duration_minutes=svc.duration_minutes,
                price=svc.price,
            )
            session.add(new_svc)
            await session.flush()
            existing_by_name[svc.name] = new_svc
            created += 1
        target_services.append(existing_by_name[svc.name])
    return target_services, created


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
    source: str | None = None,
) -> dict:
    if not is_valid_bot_id(bot_id):
        return {"success": False, "error": "neispravan bot_id", "code": 400}
    db_cfg = db_cfg or _load_father_db_cfg()
    template_data = load_template(template)
    cfg = _build_config(owner_telegram_id, template, template_data)

    # Read source profile if cloning
    source_profile = None
    if source:
        from src.services.clone_plan import read_source_profile
        source_profile = await read_source_profile(db_cfg, source)
        if source_profile is None:
            return {"success": False, "error": "izvorni bot ne postoji ili je nevalidan", "code": 400}

    # Ensure bot schema AND its tables exist. `init_schema` pravi samo šemu;
    # `child_session` zatim prebacuje `search_path` na nju, pa bi prvi INSERT
    # u `owners` pao sa UndefinedTable.
    from src.services.clone_plan import ensure_schema

    await ensure_schema(db_cfg, bot_id)

    async with child_session(db_cfg, bot_id) as session:
        owner = await _upsert_owner(session, cfg, owner_telegram_id)
        target_services, services_created = await _upsert_services(session, owner.id, cfg.bot.services)
        await _sync_schedules(cfg, session, owner)
        await _sync_locations(cfg, session, owner)

        # Upsert employees and collect target employees
        target_employees = []
        if employees:
            for emp in employees:
                employee = await _upsert_employee(session, owner.id, emp)
                target_employees.append(employee)
        else:
            result = await session.execute(select(Employee).where(Employee.owner_id == owner.id))
            target_employees = list(result.scalars().all())

        await session.commit()

    # Build id_map if cloning from source
    id_map = None
    if source_profile:
        id_map = {}
        # Owner mapping (always single owner per bot)
        id_map["owners"] = {str(source_profile["owner_id"]): owner.id}
        # Services mapping by name
        source_services = [(s.source_id, s.name) for s in source_profile["services"]]
        id_map["services"] = _pair_by_name(source_services, target_services)
        # Employees mapping by name
        source_employees = [(e["source_id"], e["name"]) for e in source_profile["employees"]]
        id_map["employees"] = _pair_by_name(source_employees, target_employees)
        # Recurring rules (verbatim ID mapping)
        id_map["recurring_rules"] = {str(sid): tid for sid, tid in source_profile["recurring_rule_ids"]}

    result = {
        "services_created": services_created,
        "owner": owner_telegram_id,
        "employees": [e.name for e in target_employees],
    }
    if id_map:
        result["id_map"] = id_map
    return result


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
