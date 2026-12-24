from __future__ import annotations

import argparse
import asyncio
import os
import sys


def generate_bot_id(template: str) -> str:
    return f"{template}-{os.urandom(4).hex()}"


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
    parser = argparse.ArgumentParser(
        description="Create a new Telegram bot (child mod = godfather thin client)"
    )

    # Mutually exclusive group: template XOR father XOR godfather
    # (--father/--godfather su DEPRECATED stubovi: parse ih prihvati, main()
    # vraća korisnu error poruku — GR-10/F3.4.)
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--template", help="Business template (e.g. frizer)")
    mode_group.add_argument(
        "--father",
        action="store_true",
        help="DEPRECATED (GR-10/F3.4): mod je uklonjen — koristite godfather Web UI / REST",
    )
    mode_group.add_argument(
        "--godfather",
        action="store_true",
        help="DEPRECATED (GR-10/F3.4): mod je uklonjen — koristite godfather Web UI / REST",
    )

    # Common args
    parser.add_argument("--owner-id", type=int, required=True, help="Your Telegram user ID")
    parser.add_argument("--token", help="Bot token from @BotFather (or set BOT_TOKEN env)")
    parser.add_argument("--bot-id", help="Custom bot ID (default: {template}-{random hex})")
    parser.add_argument("--start", action="store_true", help="Start the bot after creation")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    # GR-10 (F3.4): father/godfather modovi su uklonjeni — kreiranje je
    # jedinstveno preko godfather-a (Web UI / REST); flagovi ostaju samo da
    # help-oval error umesto argparse crash-a.
    if args.father or args.godfather:
        mode = "--father" if args.father else "--godfather"
        print(
            f"❌ {mode} mod je uklonjen (GR-10/F3.4) — koristite godfather Web UI / REST",
            file=sys.stderr,
        )
        return 1

    token = args.token or os.environ.get("BOT_TOKEN")
    if not token:
        print("ERROR: Bot token required. Use --token or set BOT_TOKEN env var.")
        return 1

    # Child mod = thin client (F1.5): guvernanost jedinstvena preko godfather
    # REST-a (spec A4); lokalni create_config put uklonjen u F3.4 (GR-10).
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
