from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import toml

from src.profile_loader import apply_template_to_config
from src.security import encrypt_token
from src.templates import load_template


def generate_bot_id(template: str) -> str:
    return f"{template}-{os.urandom(4).hex()}"


def create_config(
    bot_id: str,
    token: str,
    owner_id: int,
    template: str,
    config_dir: Path = Path("config"),
    extra_sections: dict | None = None,
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)

    encrypted = encrypt_token(token)

    template_data = load_template(template)
    cfg = {
        "bot": {
            "token_encrypted": encrypted,
            "owner_id": owner_id,
        },
        "log_level": "INFO",
    }
    cfg = apply_template_to_config(template_data, cfg)
    cfg["bot"]["template"] = template
    for section, values in (extra_sections or {}).items():
        cfg.setdefault(section, {}).update(values)

    path = config_dir / f"{bot_id}.toml"
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(cfg, f)

    return path


def create_father_config(
    bot_id: str,
    token: str,
    owner_id: int,
    port: int = 8001,
    schema: str = "father1",
    config_dir: Path = Path("config"),
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)

    encrypted = encrypt_token(token)

    cfg = {
        "bot": {
            "token_encrypted": encrypted,
            "owner_id": owner_id,
        },
        "father": {
            "api_url": f"http://127.0.0.1:{port}",
            "port": port,
            "schema": schema,
        },
    }

    path = config_dir / f"{bot_id}.toml"
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(cfg, f)

    return path


def create_godfather_config(
    bot_id: str,
    token: str,
    owner_id: int,
    port: int = 8002,
    config_dir: Path = Path("config"),
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)

    encrypted = encrypt_token(token)

    cfg = {
        "bot": {
            "token_encrypted": encrypted,
            "owner_id": owner_id,
        },
        "godfather": {
            "token_encrypted": encrypted,
            "owner_telegram_id": owner_id,
            "api_key": "",
        },
    }

    path = config_dir / f"{bot_id}.toml"
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(cfg, f)

    return path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a new Telegram bot")

    # Mutually exclusive group: template XOR father XOR godfather
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--template", help="Business template (e.g. frizer)")
    mode_group.add_argument("--father", action="store_true", help="Create father instance")
    mode_group.add_argument("--godfather", action="store_true", help="Create godfather instance")

    # Common args
    parser.add_argument("--owner-id", type=int, required=True, help="Your Telegram user ID")
    parser.add_argument("--token", help="Bot token from @BotFather (or set BOT_TOKEN env)")
    parser.add_argument("--bot-id", help="Custom bot ID (default: {template}-{random hex})")

# Father-specific
    parser.add_argument("--father-id", help="Father instance ID (default: father1)")
    parser.add_argument("--port", type=int, help="Port (father: 8001, godfather: 8002)")
    parser.add_argument("--schema", help="DB schema (father: father1, father2, ...)")

    # Common
    parser.add_argument("--start", action="store_true", help="Start the bot after creation")

    args = parser.parse_args(argv)

    # Set default ports based on mode
    if args.father and args.port is None:
        args.port = 8001
    elif args.godfather and args.port is None:
        args.port = 8002

    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    token = args.token or os.environ.get("BOT_TOKEN")
    if not token:
        print("ERROR: Bot token required. Use --token or set BOT_TOKEN env var.")
        return 1

    bot_id = args.bot_id or generate_bot_id(args.template)

    try:
        config_path = create_config(
            bot_id=bot_id,
            token=token,
            owner_id=args.owner_id,
            template=args.template,
        )
    except Exception as e:
        print(f"ERROR: Failed to create config: {e}")
        return 1

    print("Bot created successfully!")
    print(f"  ID:     {bot_id}")
    print(f"  Config: {config_path}")
    print()

    if args.start:
        from src.bot.child import main as bot_main

        print(f"Starting bot {bot_id}...")
        bot_main(bot_id)

    return 0


if __name__ == "__main__":
    sys.exit(main())
