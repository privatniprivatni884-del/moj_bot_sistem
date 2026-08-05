from __future__ import annotations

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
