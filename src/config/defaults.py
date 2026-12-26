"""F2.1 Owner settings — JEDINI izvor defaulta (debt-sweep Task 8).

Pre Task 8 postojale su ČETIRI kopije istih defaulta (drift rizik, Review
Focus #4): BotConfig polja (src/config/__init__.py), Owner model
default=/server_default= (src/models/child.py), _setup_db ALTER DEFAULT
stringovi (src/bot/child/startup.py) i backfill_owner_settings.DEFAULT_SETTINGS
(scripts/). Sve četiri sada čitaju odavde; guard test:
tests/unit/test_defaults_single_source.py.
"""

from __future__ import annotations

# F2.1 ključevi (redosled kao u starom backfill SETTINGS_KEYS — testovi
# asertiraju tačan tuple).
SETTINGS_KEYS: tuple[str, ...] = (
    "booking_type",
    "buffer_minutes",
    "booking_horizon_days",
    "cancel_deadline_min",
    "base_currency",
    "display_currency",
)

# F2.1 defaulti — jedini izvor (BotConfig, Owner model, ALTER, backfill).
OWNER_SETTINGS_DEFAULTS: dict[str, object] = {
    "booking_type": "fixed",
    "buffer_minutes": 0,
    "booking_horizon_days": 30,
    "cancel_deadline_min": 120,
    "base_currency": "RSD",
    "display_currency": "RSD",
}
