from __future__ import annotations

import os
from pathlib import Path

import toml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()  # Load .env file


class ServiceItem(BaseModel):
    name: str
    duration_minutes: int
    price: float = 0.0
    description: str = ""
    buffer_minutes: int = 0


class ScheduleItem(BaseModel):
    day_of_week: int
    start_time: str
    end_time: str


class BotConfig(BaseModel):


    token_encrypted: str
    owner_id: int
    template: str = ""
    booking_type: str = "fixed"
    proxy: str | None = None

    buffer_minutes: int = 0
    location: str = ""
    timezone: str = "Europe/Belgrade"
    language: str = "sr"
    reminder_before_hours: int = 24
    reminder_before_2_hours: int = 2
    cancel_deadline_min: int = 120
    booking_horizon_days: int = 90
    recurring_enabled: bool = False
    log_level: str = "INFO"
    base_currency: str = "EUR"
    display_currency: str = "RSD"
    currency_rate: float | None = None
    services: list[ServiceItem] = []
    schedule: list[ScheduleItem] = []
    locations: dict[str, dict] = {}

    @property
    def token(self) -> str:
        from src.security import decrypt_token

        return decrypt_token(self.token_encrypted)


class DatabaseConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 5432
    user: str = "bot"
    password: str = ""
    database: str = "moj_bot_sistem"
    db_schema: str = "public"

    @property
    def url(self) -> str:
        return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"


DEFAULT_FATHER_API_URL = "http://127.0.0.1:8001"


class FatherConfig(BaseModel):
    api_url: str = DEFAULT_FATHER_API_URL


class FatherSelectionConfig(BaseModel):
    use_select_for_update: bool = True
    skip_locked: bool = True
    lock_timeout_ms: int = 5000
    retry_attempts: int = 3
    retry_delay_ms: int = 100


class GodfatherConfig(BaseModel):
    token_encrypted: str = ""
    owner_telegram_id: int = 0
    api_url: str = "http://127.0.0.1:8002"
    api_key: str = ""
    max_bots_per_father: int = 10
    warning_utilization_pct: int = 80
    father_selection: FatherSelectionConfig = Field(default_factory=FatherSelectionConfig)


class Config(BaseModel):
    bot: BotConfig
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    father: FatherConfig = Field(default_factory=FatherConfig)
    log_level: str = "INFO"
    godfather: GodfatherConfig = Field(default_factory=GodfatherConfig)


def load_config(bot_id: str) -> Config:
    path = Path(f"config/{bot_id}.toml")
    if not path.exists():
        path = Path("config/config.toml")
    if not path.exists():
        raise FileNotFoundError(f"Config file not found for bot: {bot_id}")

    raw = toml.load(path)

    bot_data = raw.get("bot", {})
    bot_data["token_encrypted"] = os.environ.get(
        "BOT_TOKEN_ENCRYPTED",
        bot_data.get("token_encrypted") or bot_data.get("token", ""),
    )

    db_defaults = {"password": os.environ.get("DB_PASSWORD", "")}
    db_raw = {**db_defaults, **raw.get("database", {})}
    db_raw.setdefault("db_schema", bot_id.replace("-", "_"))

    godfather_raw = dict(raw.get("godfather", {}))
    godfather_raw["api_key"] = os.environ.get(
        "BOT_MASTER_KEY", godfather_raw.get("api_key", "")
    )
    godfather_raw["token_encrypted"] = os.environ.get(
        "GODFATHER_BOT_TOKEN", godfather_raw.get("token_encrypted", "")
    )

    father_selection_raw = raw.get("father_selection", {})
    if father_selection_raw:
        godfather_raw["father_selection"] = father_selection_raw

    return Config(
        bot=BotConfig(**bot_data),
        database=DatabaseConfig(**db_raw),
        father=FatherConfig(**raw.get("father", {})),
        log_level=raw.get("log_level", "INFO"),
        godfather=GodfatherConfig(**godfather_raw),
    )
