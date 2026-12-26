"""Configuration management."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import List, Literal, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from src.config.defaults import OWNER_SETTINGS_DEFAULTS

# Infra "config" marker (GR-4/F3.5): load_config(INFRA_CONFIG_ID) = infra put
# (toml/env), NE bot DB-keš put. Jedini izvor literala "config" koji je bio
# ponavljan na 4 mjesta (debt-sweep Task 8).
INFRA_CONFIG_ID = "config"

logger = logging.getLogger(__name__)

# Load .env file
load_dotenv()

DEFAULT_FATHER_API_URL = "http://127.0.0.1:8001"
DEFAULT_GODFATHER_API_URL = "http://127.0.0.1:8002"
DEFAULT_FATHER_PORT = 8001
DEFAULT_GODFATHER_PORT = 8002


class DatabaseConfig(BaseModel):
    """Database connection configuration."""
    host: str = "localhost"
    port: int = 5432
    user: str = "bot"
    password: str = ""
    database: str = "moj_bot_sistem"
    db_schema: str = "public"

    @property
    def url(self) -> str:
        return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"


class ServiceItem(BaseModel):
    """Service configuration item."""
    name: str = ""
    description: str = ""
    duration_minutes: int = 0
    price: float = 0.0


class ScheduleItem(BaseModel):
    """Schedule configuration item."""
    day_of_week: int = 0
    start_time: str = "09:00"
    end_time: str = "17:00"


class ProxyConfig(BaseModel):
    """Proxy configuration for Bot API transport."""
    type: Literal["socks5", "socks5h", "http", "https"] = "socks5h"
    host: str = "127.0.0.1"
    port: int = 1080
    username: Optional[str] = None
    password: Optional[str] = None


class TransportConfig(BaseModel):
    """Transport configuration for Bot API."""
    mode: Literal["botapi"] = "botapi"
    proxy_enabled: bool = False
    enabled: bool = False
    proxy: ProxyConfig = Field(default_factory=ProxyConfig)


class BotConfig(BaseModel):
    """Bot configuration."""
    token_encrypted: str = ""
    owner_id: int = 0
    owner_telegram_id: int = 0
    template: str = "frizer"
    timezone: str = "Europe/Belgrade"
    language: str = "sr"
    # F2.1 defaulti — single source src/config/defaults.py (debt-sweep Task 8;
    # guard test: test_defaults_single_source.py).
    booking_type: str = OWNER_SETTINGS_DEFAULTS["booking_type"]  # type: ignore[assignment]
    location: str = ""
    buffer_minutes: int = OWNER_SETTINGS_DEFAULTS["buffer_minutes"]  # type: ignore[assignment]
    booking_horizon_days: int = OWNER_SETTINGS_DEFAULTS["booking_horizon_days"]  # type: ignore[assignment]
    # Ruling (F2.1 pre-flight): field ranije NIJE bio deklarisan → toml vrednost
    # (cancel_deadline_min = 120) se tiho gubila (pydantic extra=ignore), a
    # cancel.py getattr(...,0) → otkazivanje uvek dozvoljeno. Deklarisan sad.
    cancel_deadline_min: int = OWNER_SETTINGS_DEFAULTS["cancel_deadline_min"]  # type: ignore[assignment]
    services: List[ServiceItem] = Field(default_factory=list)
    schedule: List[ScheduleItem] = Field(default_factory=list)
    locations: dict[str, dict] = Field(default_factory=dict)
    # Currency configuration
    base_currency: str = OWNER_SETTINGS_DEFAULTS["base_currency"]  # type: ignore[assignment]
    display_currency: str = OWNER_SETTINGS_DEFAULTS["display_currency"]  # type: ignore[assignment]
    currency_rate: float = 1.0

    @property
    def token(self) -> str:
        """Decrypt and return the bot token.

        `token_encrypted` je AES-GCM hex (nonce + ciphertext) koji upisuje
        `create_config`. Legacy config-i mogu sadržati plaintext token — Telegram
        tokeni uvek imaju oblik `<bot_id>:<secret>`, pa `:` služi kao siguran
        diskriminator (hex ciphertext ga nikad ne sadrži).
        """
        if not os.environ.get("BOT_MASTER_KEY"):
            raise RuntimeError("BOT_MASTER_KEY not set")
        value = self.token_encrypted
        if not value:
            raise RuntimeError("bot token nije podešen (token_encrypted je prazan)")
        if ":" in value:
            return value
        from src.security import decrypt_token

        return decrypt_token(value)


class FeaturesConfig(BaseModel):
    """Feature flags for Phase 2 (default false for safe rollout)."""
    # Godfather features
    phase2_pick_father_lock: bool = False
    phase2_experiment_indexes: bool = False
    phase2_clone_idempotency: bool = False
    # Father features
    phase2_exponential_backoff: bool = False
    phase2_child_degradation: bool = False
    phase2_migration: bool = False


class FatherConfig(BaseModel):
    """Father bot configuration."""
    api_url: str = "http://127.0.0.1:8001"
    # Restart backoff configuration
    restart_max_per_window: int = 3
    restart_window_seconds: int = 600
    restart_backoff_base_seconds: int = 30
    restart_backoff_max_seconds: int = 300
    restart_backoff_multiplier: float = 2.0
    restart_jitter_pct: float = 0.15
    restart_max_lifetime: int = 10
    # Health server configuration
    health_port_base: int = 8100
    features: FeaturesConfig = Field(default_factory=FeaturesConfig)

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
    max_bots_per_father: int = 25
    warning_utilization_pct: int = 80
    father_selection: FatherSelectionConfig = Field(default_factory=FatherSelectionConfig)
    features: FeaturesConfig = Field(default_factory=FeaturesConfig)


class Config(BaseModel):
    bot: BotConfig
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    father: FatherConfig = Field(default_factory=FatherConfig)
    log_level: str = "INFO"
    godfather: GodfatherConfig = Field(default_factory=GodfatherConfig)
    transport: TransportConfig = Field(default_factory=TransportConfig)


# ---------------------------------------------------------------------------
# F2.3: bot config cache (DB-izvor). Keš PUNI se samo iz DB (set/refresh);
# toml miss put KEŠ NE puni (fallback ostaje vidljiv + nema curenja između
# testova koji koriste isti bot_id s različitim sadržajem). Infra "config"
# put i env override-ovi netaknuti (GR-4).
# ---------------------------------------------------------------------------
_BOT_CONFIG_CACHE: dict[str, Config] = {}


def set_bot_config_cache(bot_id: str, cfg: Config) -> None:
    _BOT_CONFIG_CACHE[bot_id] = cfg


def get_bot_config_cache(bot_id: str) -> Config | None:
    return _BOT_CONFIG_CACHE.get(bot_id)


def invalidate_bot_config_cache(bot_id: str) -> None:
    _BOT_CONFIG_CACHE.pop(bot_id, None)


async def refresh_bot_config_cache(
    bot_id: str, db_cfg: DatabaseConfig
) -> Config | None:
    """DB→Config assembly + keš. Vraća Config ili None (nema DB redova)."""
    from src.config.db_source import assemble_bot_config

    cfg = await assemble_bot_config(bot_id, db_cfg)
    if cfg is not None:
        set_bot_config_cache(bot_id, cfg)
    return cfg


def load_config(bot_id: str) -> Config:
    """Load configuration from TOML file."""
    import toml

    # F3.5: bot put = DB keš ONLY (hit BEZ file I/O). toml fallback je
    # UKLONJEN: miss = "DB assembly nije pokrenut" (refresh_bot_config_cache
    # puni keš u _on_startup PRE handlera). Infra "config" put i env
    # override-ovi netaknuti (GR-4/GR-11).
    if bot_id != INFRA_CONFIG_ID:
        cached = _BOT_CONFIG_CACHE.get(bot_id)
        if cached is not None:
            return cached
        raise FileNotFoundError(
            f"DB assembly nije pokrenut za bot_id={bot_id} — "
            "pozovi refresh_bot_config_cache pre load_config "
            "(F3.5: toml fallback je uklonjen)"
        )

    # Determine config file path - use current working directory's config folder
    config_dir = Path.cwd() / "config"
    config_path = config_dir / f"{bot_id}.toml"

    # Fallback to config.toml if specific bot config not found
    if not config_path.exists():
        config_path = config_dir / "config.toml"

    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found (nonexistent): {config_path}")

    raw = toml.load(config_path)

    # Handle environment variable overrides for bot
    bot_raw = dict(raw.get("bot", {}))
    if "BOT_TOKEN_ENCRYPTED" in os.environ:
        bot_raw["token_encrypted"] = os.environ["BOT_TOKEN_ENCRYPTED"]
    if "BOT_TOKEN" in os.environ:
        bot_raw["token_encrypted"] = os.environ["BOT_TOKEN"]
    if "OWNER_ID" in os.environ:
        bot_raw["owner_id"] = int(os.environ["OWNER_ID"])
    if "OWNER_TELEGRAM_ID" in os.environ:
        bot_raw["owner_telegram_id"] = int(os.environ["OWNER_TELEGRAM_ID"])

    # Handle database config
    db_raw = dict(raw.get("database", {}))
    if "DB_PASSWORD" in os.environ:
        db_raw["password"] = os.environ["DB_PASSWORD"]

    # Handle godfather config with env overrides
    godfather_raw = dict(raw.get("godfather", {}))
    # BOT_MASTER_KEY from environment
    godfather_raw["api_key"] = os.environ.get(
        "BOT_MASTER_KEY", godfather_raw.get("api_key", "")
    )
    # Godfather bot token from environment
    godfather_raw["token_encrypted"] = os.environ.get(
        "GODFATHER_BOT_TOKEN", godfather_raw.get("token_encrypted", "")
    )
    # Override godfather api_url from env if present
    if "GODFATHER_API_URL" in os.environ:
        godfather_raw["api_url"] = os.environ["GODFATHER_API_URL"]

    father_selection_raw = raw.get("father_selection", {})
    if father_selection_raw:
        godfather_raw["father_selection"] = father_selection_raw

    # Features config
    features_raw = raw.get("features", {})
    if features_raw:
        godfather_raw["features"] = features_raw
        # Also apply to father config if not already present
        if "father" in raw:
            father_raw = dict(raw.get("father", {}))
            if "features" not in father_raw:
                father_raw["features"] = features_raw
            godfather_raw["features"] = features_raw
        else:
            # If no father section, create one with features
            raw["father"] = {"features": features_raw}

    # Transport config
    transport_raw = dict(raw.get("transport", {}))
    return Config(
        bot=BotConfig(**bot_raw),
        database=DatabaseConfig(**db_raw),
        father=FatherConfig(**dict(raw.get("father", {}))),
        log_level=raw.get("log_level", "INFO"),
        godfather=GodfatherConfig(**godfather_raw),
        transport=TransportConfig(**transport_raw),
    )


# For backward compatibility
def _load_db_config(schema: str = "father") -> DatabaseConfig:
    from src.config import load_config
    default_cfg = load_config(INFRA_CONFIG_ID)
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=schema,
    )


# For backward compatibility
def _load_father_config(schema: str = "father") -> DatabaseConfig:
    return _load_db_config(schema)

# Ensure models are rebuilt for forward refs
try:
    TransportConfig.model_rebuild()
    ProxyConfig.model_rebuild()
    Config.model_rebuild()
except Exception:
    pass
