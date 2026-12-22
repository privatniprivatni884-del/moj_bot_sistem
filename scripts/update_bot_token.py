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
import asyncio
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

from src.config import load_config
from src.security import encrypt_token


async def update_token_in_db(bot_id: str, new_token: str, db_cfg) -> None:
    """DB-first token update (F1.4; spec A1): father.bot_registry.

    Red ne postoji -> ValueError (kreiranje je preko create_bot/godfather).
    """
    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.models.father import BotRegistry

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bot = (
            await session.execute(
                select(BotRegistry).where(BotRegistry.bot_id == bot_id)
            )
        ).scalar_one_or_none()
        if bot is None:
            raise ValueError(
                f"bot '{bot_id}' nije u registry-u — "
                "kreiranje je preko create_bot/godfather"
            )
        bot.token_encrypted = encrypt_token(new_token)
        await session.commit()


def _systemd_available() -> bool:
    """DA li systemd user session živi (GR-9: na ovoj mašini obično NE živi)."""
    result = subprocess.run(
        ["systemctl", "--user", "is-system-running"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def _manual_restart_hint(bot_id: str) -> str:
    return (
        "Ručni postupak (nema systemd-a; ROLLBACK dokument DOPUNA 2/3):\n"
        f"  pkill -f 'python3 -m src.bot.child.main {bot_id}'\n"
        "  cd /home/dju/moj_bot_sistem && set -a && . ./.env && set +a && unset BOT_TOKEN\n"
        f"  nohup python3 -m src.bot.child.main {bot_id} > /tmp/child-{bot_id}.log 2>&1 &"
    )


def _handle_restart(bot_id: str) -> None:
    """--restart: systemd putanja ili ručni postupak (GR-9)."""
    if not _systemd_available():
        print("⚠️  Systemd nije dostupan —")
        print(_manual_restart_hint(bot_id))
        return
    service_name = f"child-bot@{bot_id}"
    print(f"🔄 Restarting {service_name}...")
    subprocess.run(
        ["systemctl", "--user", "reset-failed", service_name],
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        ["systemctl", "--user", "restart", service_name],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        print(f"✅ Service {service_name} restarted")
    else:
        print(f"⚠️  Restart failed: {result.stderr}")
        print(f"   Run manually: systemctl --user reset-failed {service_name} && systemctl --user start {service_name}")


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
        # DB-first (spec A1): father.bot_registry je izvor istine (F1.4)
        db_cfg = load_config("config").database
        asyncio.run(update_token_in_db(args.bot_id, args.token, db_cfg))
        print(f"✅ Token ažuriran u DB (father.bot_registry) za {args.bot_id}")

        # Transition: toml se dodiruje SAMO ako još postoji (F3.5 uklanja ovu granu)
        config_path = Path(args.config_dir) / f"{args.bot_id}.toml"
        if config_path.exists():
            update_token(args.bot_id, args.token, Path(args.config_dir))

        if args.restart:
            _handle_restart(args.bot_id)
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
