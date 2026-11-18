# src/father/botops/config.py
from __future__ import annotations

from pathlib import Path
from typing import Any

import toml


def load_botops_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Load botops.toml configuration."""
    if config_dir is None:
        config_dir = Path.cwd() / "config"

    config_path = config_dir / "botops.toml"
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    return toml.load(config_path)


def get_model_router_config(config: dict) -> dict:
    """Extract model_router section with defaults."""
    return config.get("model_router", {})


def get_provider_config(config: dict, provider: str) -> dict:
    """Get provider-specific config."""
    return config.get("model_router", {}).get(provider, {})
