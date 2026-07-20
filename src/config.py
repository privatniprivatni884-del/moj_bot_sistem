from __future__ import annotations

import os
from pathlib import Path

import toml
from pydantic import BaseModel


class BotConfig(BaseModel):
    token_encrypted: str
    owner_id: int
    template: str = ""
    booking_type: str = "fixed"
    buffer_minutes: int = 0
    location: str = ""
    timezone: str = "Europe/Belgrade"
    language: str = "sr"
    reminder_before_hours: int = 24
    reminder_before_2_hours: int = 2
    cancel_deadline_min: int = 120
    booking_horizon_days: int = 90

    @property
    def token(self) -> str:
        from src.security import decrypt_token
        return decrypt_token(self.token_encrypted)


class Config(BaseModel):
    bot: BotConfig
    log_level: str = "INFO"


def load_config(bot_id: str) -> Config:
    path = Path(f"config/{bot_id}.toml")
    if not path.exists():
        path = Path("config/config.toml")
    if not path.exists():
        raise FileNotFoundError(f"Config file not found for bot: {bot_id}")

    raw = toml.load(path)

    bot_data = raw.get("bot", {})
    bot_data["token_encrypted"] = os.environ.get(
        "BOT_TOKEN",
        bot_data.get("token", ""),
    )

    return Config(
        bot=BotConfig(**bot_data),
        log_level=raw.get("log_level", "INFO"),
    )
