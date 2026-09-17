from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select

from src.database import DatabaseConfig, get_sessionmaker
from src.models.godfather import FatherRegistry
from src.profile_loader import atomic_toml_write

logger = logging.getLogger(__name__)


async def get_template_list() -> list[dict]:
    from src.templates import list_templates, load_template

    names = list_templates()
    result: list[dict] = []
    for name in names:
        try:
            data = load_template(name)
            bot = data.get("bot", {})
            if not bot.get("name"):
                logger.warning(
                    "Template %s nema [bot].name polje - koristi se ID kao naziv", name
                )
            result.append(
                {
                    "name": name,
                    "display_name": bot.get("name") or name,
                    "services_count": len(bot.get("services", [])),
                    "schedule_days": len(bot.get("schedule", [])),
                    "timezone": bot.get("timezone", ""),
                    "language": bot.get("language", ""),
                    "cancel_deadline_min": bot.get("cancel_deadline_min", 0),
                    "booking_horizon_days": bot.get("booking_horizon_days", 0),
                }
            )
        except Exception as e:
            logger.warning("Failed to load template %s: %s", name, e)
    return result


async def get_template_detail(name: str) -> dict | None:
    from src.templates import load_template

    try:
        return load_template(name)
    except FileNotFoundError:
        return None


async def propagate_template(
    db_cfg: DatabaseConfig,
    template_name: str,
    config_dir: Path | None = None,
) -> dict:
    from src.profile_loader import merge_template_additive
    from src.templates import load_template

    try:
        template_data = load_template(template_name)
    except FileNotFoundError:
        return {"success": False, "error": f"Template '{template_name}' not found"}

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.status == "active",
                FatherRegistry.is_active.is_(True),
            )
        )
        fathers = result.scalars().all()

    import toml

    config_dir = config_dir or Path("config")
    updated: list[str] = []
    for path in sorted(config_dir.glob("*.toml")):
        try:
            raw = toml.load(path)
        except Exception as e:
            logger.warning("Skipping unreadable config %s: %s", path, e)
            continue
        bot = raw.get("bot")
        if not isinstance(bot, dict) or bot.get("template") != template_name:
            continue
        try:
            raw = merge_template_additive(template_data, raw)
        except ValueError as e:
            logger.warning("Skipping %s: %s", path, e)
            continue
        atomic_toml_write(path, raw)
        updated.append(path.stem)

    return {
        "success": True,
        "template": template_name,
        "propagated_to": len(updated),
        "bots": updated,
        "fathers": [f.father_id for f in fathers],
    }
