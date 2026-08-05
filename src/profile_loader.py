from __future__ import annotations

import os
import tempfile
from pathlib import Path

import toml

_MERGEABLE_SCALARS = (
    "booking_type",
    "buffer_minutes",
    "location",
    "timezone",
    "language",
    "reminder_before_hours",
    "reminder_before_2_hours",
    "cancel_deadline_min",
    "booking_horizon_days",
    "recurring_enabled",
    "base_currency",
    "display_currency",
    "currency_rate",
)


def _map_locations(items: list) -> dict:
    locations: dict = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("name"):
            msg = "Each template location must have a name"
            raise ValueError(msg)
        locations[item["name"]] = dict(item)
    return locations


def apply_template_to_config(template_data: dict, cfg: dict) -> dict:
    """Merge business template structure into a bot config dict.

    Services, schedule and locations are copied whole. Scalar business
    settings are filled from the template only when not already set by the
    caller (CLI wins). The token and owner are never taken from the template.
    """
    bot_src = template_data.get("bot")
    if not isinstance(bot_src, dict):
        msg = "Template must contain a [bot] section"
        raise ValueError(msg)
    services = bot_src.get("services")
    if not isinstance(services, list):
        msg = "Template must define [[bot.services]]"
        raise ValueError(msg)
    schedule = bot_src.get("schedule")
    if not isinstance(schedule, list):
        msg = "Template must define [[bot.schedule]]"
        raise ValueError(msg)

    bot_cfg = cfg.setdefault("bot", {})

    bot_cfg["services"] = list(services)
    bot_cfg["schedule"] = list(schedule)
    if "locations" in bot_src:
        bot_cfg["locations"] = _map_locations(bot_src["locations"])

    for key in _MERGEABLE_SCALARS:
        if key in bot_src and key not in bot_cfg:
            bot_cfg[key] = bot_src[key]

    return cfg


def atomic_toml_write(path: Path, raw: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf-8"
    )
    try:
        toml.dump(raw, tmp)
        tmp.flush()
        os.replace(tmp.name, path)
    except Exception:
        os.unlink(tmp.name)
        raise
    finally:
        tmp.close()


def _service_key(item: dict) -> str:
    return str(item.get("name", "")).strip()


def _schedule_key(item: dict) -> tuple:
    return (
        item.get("day_of_week"),
        item.get("start_time"),
        item.get("end_time"),
    )


def merge_template_additive(template_data: dict, cfg: dict) -> dict:
    """Merge template structure into an existing config without overwriting.

    Services, schedule and locations already present in the config are kept;
    template entries are appended only when not already there. Scalar settings
    are filled only when not already set.
    """
    bot_src = template_data.get("bot")
    if not isinstance(bot_src, dict):
        msg = "Template must contain a [bot] section"
        raise ValueError(msg)

    bot_cfg = cfg.setdefault("bot", {})

    existing_services = bot_cfg.setdefault("services", [])
    existing_names = {_service_key(s) for s in existing_services}
    for svc in bot_src.get("services", []):
        if _service_key(svc) not in existing_names:
            existing_services.append(dict(svc))
            existing_names.add(_service_key(svc))

    existing_schedule = bot_cfg.setdefault("schedule", [])
    existing_days = {_schedule_key(s) for s in existing_schedule}
    for day in bot_src.get("schedule", []):
        if _schedule_key(day) not in existing_days:
            existing_schedule.append(dict(day))
            existing_days.add(_schedule_key(day))

    if "locations" in bot_src:
        existing_locations = bot_cfg.setdefault("locations", {})
        for item in bot_src["locations"]:
            if not isinstance(item, dict) or not item.get("name"):
                msg = "Each template location must have a name"
                raise ValueError(msg)
            name = item["name"]
            if name not in existing_locations:
                existing_locations[name] = dict(item)

    for key in _MERGEABLE_SCALARS:
        if key in bot_src and key not in bot_cfg:
            bot_cfg[key] = bot_src[key]

    return cfg
