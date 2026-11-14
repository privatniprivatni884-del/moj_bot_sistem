#!/usr/bin/env python3
"""
Update bot token in config TOML file.

Usage:
    python scripts/update_bot_token.py <bot_id> <new_token> [--restart]

Example:
    python scripts/update_bot_token.py frizer-e276ed25 "123456789:ABCdefGHIjklMNOpqrSTUvwxYZ"
    python scripts/update_bot_token.py frizer-e276ed25 "123456789:ABCdefGHIjklMNOpqrSTUvwxYZ" --restart
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import toml

# Load .env automatically
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass  # dotenv not installed, assume env is already set

# Ensure project root is in path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.security import encrypt_token


def update_token(bot_id: str, new_token: str, config_dir: Path = Path("config"), restart: bool = False) -> Path:
    config_path = config_dir / f"{bot_id}.toml"
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")

    # Encrypt new token
    encrypted = encrypt_token(new_token)

    # Load existing config, update token, preserve everything else
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = toml.load(f)

    if "bot" not in cfg:
        raise ValueError(f"Config {config_path} has no [bot] section")

    cfg["bot"]["token_encrypted"] = encrypted

    # Write back
    with open(config_path, "w", encoding="utf-8") as f:
        toml.dump(cfg, f)

    print(f"✅ Updated token_encrypted in {config_path}")
    print(f"   Encrypted length: {len(encrypted)} chars")

    if restart:
        service_name = f"child-bot@{bot_id}"
        print(f"🔄 Restarting {service_name}...")
        result = subprocess.run(
            ["systemctl", "--user", "reset-failed", service_name],
            capture_output=True, text=True
        )
        result = subprocess.run(
            ["systemctl", "--user", "restart", service_name],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            print(f"✅ Service {service_name} restarted")
        else:
            print(f"⚠️  Restart failed: {result.stderr}")
            print(f"   Run manually: systemctl --user reset-failed {service_name} && systemctl --user start {service_name}")

    return config_path


def main():
    parser = argparse.ArgumentParser(description="Update bot token in config TOML")
    parser.add_argument("bot_id", help="Bot ID (e.g., frizer-e276ed25)")
    parser.add_argument("token", help="New plaintext token from BotFather (e.g., 123456789:ABCdef...)")
    parser.add_argument("--config-dir", default="config", help="Config directory (default: config)")
    parser.add_argument("--restart", action="store_true", help="Also restart the systemd service")
    args = parser.parse_args()

    # Validate token format (basic check)
    if ":" not in args.token or not args.token.split(":")[0].isdigit():
        print("⚠️  Warning: Token doesn't look like a BotFather token (expected format: 123456789:ABC...)", file=sys.stderr)

    try:
        update_token(args.bot_id, args.token, Path(args.config_dir), args.restart)
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
