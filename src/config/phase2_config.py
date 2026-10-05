"""Phase 2 configuration validation with Pydantic."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field


class FatherSelectionConfig(BaseModel):
    """Configuration for father selection with FOR UPDATE SKIP LOCKED."""

    use_select_for_update: bool = True
    skip_locked: bool = True
    lock_timeout_ms: int = Field(ge=100, le=30000, default=5000)
    retry_attempts: int = Field(ge=0, le=10, default=3)
    retry_delay_ms: int = Field(ge=10, le=5000, default=100)


class BackoffConfig(BaseModel):
    """Configuration for exponential backoff with jitter."""

    restart_max_per_window: int = Field(ge=1, le=10, default=3)
    restart_window_seconds: int = Field(ge=60, le=3600, default=600)
    restart_backoff_base_seconds: int = Field(ge=1, le=300, default=30)
    restart_backoff_max_seconds: int = Field(ge=10, le=3600, default=300)
    restart_backoff_multiplier: float = Field(ge=1.0, le=5.0, default=2.0)
    restart_jitter_pct: float = Field(ge=0.0, le=0.5, default=0.15)
    restart_max_lifetime: int = Field(ge=5, le=100, default=10)


class ChildHealthConfig(BaseModel):
    """Configuration for child bot health server and graceful degradation."""

    db_connection_timeout_seconds: int = Field(ge=1, le=60, default=10)
    father_registration_timeout_seconds: int = Field(ge=1, le=30, default=5)
    health_port_base: int = Field(ge=8081, le=9000, default=8081)
    degraded_mode_features: List[str] = []


def validate_phase2_config() -> None:
    """Validate Phase 2 configuration from loaded config."""
    from src.config import load_config

    # Godfather config
    gf_cfg = load_config("godfather")
    FatherSelectionConfig(**gf_cfg.get("father_selection", {}))

    # Father config
    f_cfg = load_config("father")
    BackoffConfig(**f_cfg.get("father", {}))

    # Child health config
    ChildHealthConfig(**f_cfg.get("father.health", {}))
