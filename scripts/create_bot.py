from __future__ import annotations

import argparse
import asyncio
import os
import socket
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
    write_token: bool = True,
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)

    # F1.3 (spec A1): write_token=False -> token NE ide u toml (DB izvor istine)
    encrypted = encrypt_token(token) if write_token else ""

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


def _check_godfather_singleton(config_dir: Path) -> None:
    """Proveri da li [godfather] već postoji u config.toml."""
    main_config = config_dir / "config.toml"
    if main_config.exists():
        cfg = toml.load(main_config)
        if "godfather" in cfg:
            raise ValueError("godfather već postoji u config.toml (singleton)")


def _get_free_port(start: int = 8001) -> int:
    """Nađi slobodan port (reuse existing logic)."""
    port = start
    while True:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                port += 1


def _get_next_father_schema(config_dir: Path = Path("config")) -> str:
    """Nađi sledeći slobodan father schema (father1, father2, ...)."""
    existing = set()
    if config_dir.exists():
        for f in config_dir.glob("father*.toml"):
            try:
                cfg = toml.load(f)
                if "father" in cfg and "schema" in cfg["father"]:
                    existing.add(cfg["father"]["schema"])
            except Exception:
                pass

    i = 1
    while f"father{i}" in existing:
        i += 1
    return f"father{i}"


async def _insert_father_registry(bot_id: str, schema: str, port: int, db_cfg) -> None:
    """Upisuje father u FatherRegistry u godfather bazi."""
    from sqlalchemy import text

    from src.database import get_sessionmaker

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            text(
                'INSERT INTO "godfather".father_registry '
                "(father_id, api_key_hash, status, managed_by, port, schema_name) "
                "VALUES (:bid, '', 'active', 'cli', :port, :schema)"
            ),
            {"bid": bot_id, "port": port, "schema": schema},
        )
        await session.commit()


def _update_main_config_father(father_id: str, port: int) -> None:
    """Ažurira config.toml sa father api_url."""
    config_path = Path("config") / "config.toml"
    cfg = toml.load(config_path) if config_path.exists() else {}
    cfg.setdefault("father", {})["api_url"] = f"http://127.0.0.1:{port}"
    with open(config_path, "w") as f:
        toml.dump(cfg, f)


def _update_main_config_godfather(port: int) -> None:
    """Ažurira config.toml sa godfather port."""
    config_path = Path("config") / "config.toml"
    cfg = toml.load(config_path) if config_path.exists() else {}
    cfg.setdefault("godfather", {})["port"] = port
    with open(config_path, "w") as f:
        toml.dump(cfg, f)


def _godfather_url() -> str:
    """env GODFATHER_API_URL ili config [godfather] port → default 8002 (F1.5)."""
    url = os.environ.get("GODFATHER_API_URL", "").strip()
    if url:
        return url.rstrip("/")
    port = 8002
    try:
        from src.config import load_config

        port = (
            getattr(getattr(load_config("config"), "godfather", None), "port", None)
            or 8002
        )
    except Exception as exc:
        print(
            f"⚠️  GODFATHER_URL: config load nije uspeo ({exc}) — default 8002",
            file=sys.stderr,
        )
    return f"http://127.0.0.1:{port}"


async def _create_bot_via_rest(payload: dict) -> tuple[int, dict]:
    """POST {godfather}/api/bot (X-API-Key = BOT_MASTER_KEY) → (status, body)."""
    import aiohttp

    api_key = os.environ.get("BOT_MASTER_KEY", "")
    url = f"{_godfather_url()}/api/bot"
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            url, json=payload, headers={"X-API-Key": api_key}
        ) as resp:
            try:
                body = await resp.json(content_type=None)
            except Exception:
                body = {}
            return resp.status, body


def _child_start_hint(bot_id: str | None) -> str:
    """--start posle remote kreiranja: ručni postupak (nema systemd-a; GR-9)."""
    bot_id = bot_id or "child"
    return (
        "Ručni start (nema systemd-a; ROLLBACK dokument DOPUNA 3):\n"
        "  cd /home/dju/moj_bot_sistem && set -a && . ./.env && set +a && unset BOT_TOKEN\n"
        f"  nohup python3 -m src.bot.child.main {bot_id} > /tmp/child-{bot_id}.log 2>&1 &"
    )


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

    config_dir = Path("config")

    if args.father:
        # Father flow
        print(
            "⚠️ DEPRECATION: --father mod se ukida u F3.4 — "
            "kreiranje father-a preko godfather Web UI (create_father) / REST",
            file=sys.stderr,
        )
        father_id = args.father_id or "father1"
        port = args.port or 8001
        schema = args.schema or _get_next_father_schema(config_dir)

        # Check if father_id exists in config dir
        config_path = config_dir / f"{father_id}.toml"
        if config_path.exists():
            print(f"ERROR: Father '{father_id}' config already exists")
            return 1

        # Create config
        config_path = create_father_config(
            bot_id=father_id,
            token=token,
            owner_id=args.owner_id,
            port=port,
            schema=schema,
            config_dir=config_dir,
        )
        print(f"Father config created: {config_path}")

        # DB insert - use existing event loop if running, otherwise create new
        from src.config import load_config
        db_cfg = load_config("config").database
        try:
            asyncio.get_running_loop()  # noqa: F841
            # Running in async context - schedule the coroutine
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, _insert_father_registry(father_id, schema, port, db_cfg))
                future.result()
        except RuntimeError:
            # No running loop - safe to use asyncio.run
            asyncio.run(_insert_father_registry(father_id, schema, port, db_cfg))
        print(f"Father '{father_id}' registered in Godfather DB")

        # Update main config.toml with father api_url
        _update_main_config_father(father_id, port)

        if args.start:
            print(f"Starting father {father_id} on port {port}...")
            from src.bot.father import main as father_main
            return father_main([f"--father-id={father_id}", f"--port={port}", f"--schema={schema}"])

        return 0

    elif args.godfather:
        # Godfather flow
        print(
            "⚠️ DEPRECATION: --godfather mod se ukida u F3.4 — "
            "kreiranje godfather-a preko godfather Web UI / REST",
            file=sys.stderr,
        )
        port = args.port or 8002

        # Singleton check
        try:
            _check_godfather_singleton(config_dir)
        except ValueError as e:
            print(f"ERROR: {e}")
            return 1

        config_path = create_godfather_config(
            bot_id="godfather",
            token=token,
            owner_id=args.owner_id,
            port=port,
            config_dir=config_dir,
        )
        print(f"Godfather config created: {config_path}")

        # Update main config.toml
        _update_main_config_godfather(port)

        if args.start:
            print("Starting godfather...")
            from src.bot.godfather import main as godfather_main
            return godfather_main()

        return 0

    else:
        # Child mod = thin client (F1.5): guvernanost jedinstvena preko
        # godfather REST-a (spec A4); lokalni create_config put ostaje samo
        # za father/godfather modove (uklanjaju se u F3.4).
        payload = {
            "token": token,
            "owner_id": args.owner_id,
            "template": args.template,
            "hosting": "client",
        }
        if args.bot_id:
            payload["bot_id"] = args.bot_id
        try:
            status, body = asyncio.run(_create_bot_via_rest(payload))
        except Exception as exc:
            print(
                f"❌ godfather nije dostupan ({type(exc).__name__}: {exc}) — "
                "proveri da li godfather radi (:8002) ili postavi GODFATHER_API_URL",
                file=sys.stderr,
            )
            return 1
        if status == 201 and body.get("success"):
            print(f"✅ {body.get('message', 'Bot kreiran')}")
            if args.start:
                print(_child_start_hint(body.get("bot_id") or args.bot_id))
            return 0
        print(f"❌ Greška ({status}): {body.get('error', body)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
