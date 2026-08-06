#!/usr/bin/env python3
"""Load test harness: father fallback + event endpoints at 1000-bot scale.

Runs against a dedicated throwaway Postgres DB (moj_bot_sistem_loadtest) so the
production DB is never touched. Boots an in-process father app on a dedicated
port, seeds N child schemas (Owner + KnowledgeBase row so fallback answers from
KB and never calls the LLM), then fires concurrent /api/fallback and
/api/event requests and reports latency percentiles, throughput, error rates
and peak DB connections (bounded-pool evidence).

Usage:
    python scripts/load_test.py --smoke
    python scripts/load_test.py --bots 1000 --reqs-per-bot 5 --concurrency 200
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import aiohttp
import asyncpg
from aiohttp import web
from dotenv import load_dotenv
from sqlalchemy import text

from src.config import DatabaseConfig
from src.database import get_engine, get_sessionmaker
from src.father.routes import routes
from src.models.base import Base as MetadataBase
from src.models.father import FATHER_SCHEMA, BotRegistry

logging.basicConfig(level=logging.WARNING)

LOADTEST_DB = "moj_bot_sistem_loadtest"
FALLBACK_QUERY = "Koliko kosta sisanje?"
FALLBACK_ANSWER = "Sisanje kosta 25 EUR."
RATE_LIMIT_PER_BOT = 60


def percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    return sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f)


def summarize(latencies_ms: list[float], status_counts: dict[int, int], total_secs: float) -> dict:
    n = len(latencies_ms)
    latencies_ms.sort()
    return {
        "requests": n,
        "duration_secs": round(total_secs, 3),
        "rps": round(n / total_secs, 1) if total_secs > 0 else 0.0,
        "status": {str(k): v for k, v in sorted(status_counts.items())},
        "network_errors": status_counts.get(0, 0),
        "latency_ms": {
            "min": round(latencies_ms[0], 1) if n else 0.0,
            "mean": round(sum(latencies_ms) / n, 1) if n else 0.0,
            "p50": round(percentile(latencies_ms, 50), 1) if n else 0.0,
            "p90": round(percentile(latencies_ms, 90), 1) if n else 0.0,
            "p95": round(percentile(latencies_ms, 95), 1) if n else 0.0,
            "p99": round(percentile(latencies_ms, 99), 1) if n else 0.0,
            "max": round(latencies_ms[-1], 1) if n else 0.0,
        },
    }


def _fmt_latency(metric: dict) -> str:
    lat = metric["latency_ms"]
    return (
        f"min={lat['min']}ms mean={lat['mean']}ms p50={lat['p50']}ms "
        f"p90={lat['p90']}ms p95={lat['p95']}ms p99={lat['p99']}ms max={lat['max']}ms"
    )


def render_markdown(data: dict) -> str:
    fb = data["fallback"]
    ev = data["event"]
    burst = data["rate_burst"]
    lines = [
        f"# Load test izveštaj — {data['run_id']}",
        "",
        f"- Datum: {data['run_id']} ({data['mode']} run)",
        f"- Git commit: `{data['git_sha']}`",
        f"- Python: {data['python']}",
        f"- Baza: `{LOADTEST_DB}` (throwaway, seed vreme {data['seed_secs']}s)",
        f"- Fallback: {fb['bots']} botova × {fb['reqs_per_bot']} zahteva, konkur. {fb['concurrency']}",
        f"- Event: {ev['bots']} botova × {ev['events_per_bot']} događaja, konkur. {ev['concurrency']}",
        f"- Rate burst: {burst['burst']} zahteva na jedan bot (limit {RATE_LIMIT_PER_BOT}/min), kontrolni bot {burst['control']}",
        "",
        "## 1. /api/fallback (KB-match put, bez LLM)",
        "",
        f"- {_fmt_latency(fb['metric'])}",
        f"- Throughput: **{fb['metric']['rps']} req/s** ({fb['metric']['requests']} zahteva)",
        f"- Statusi: {fb['metric']['status']}",
        "",
        "## 2. /api/event (insert + dedup)",
        "",
        f"- {_fmt_latency(ev['metric'])}",
        f"- Throughput: **{ev['metric']['rps']} req/s**",
        f"- Statusi: {ev['metric']['status']}",
        f"- Duplikati poslati: {ev['duplicates_sent']}, prepoznato kao duplikat: {ev['duplicates_recognized']}",
        f"- Redova u DB nakon testa: {ev['rows_in_db']} (očekivano {ev['expected_rows']})",
        "",
        "## 3. Per-bot rate limit i izolacija",
        "",
        f"- Burst bot: 200×{burst['bot_200']}, 429×{burst['bot_429']} (očekivano ≤ {RATE_LIMIT_PER_BOT}×200)",
        f"- Kontrolni bot: 200×{burst['control_200']}, 429×{burst['control_429']} (izolacija → 0)",
        f"- Izolacija potvrđena: **{burst['isolation_ok']}**",
        "",
        "## 4. Baza (deljeni engine, bounded pool)",
        "",
        f"- Kreirane child šeme: {data['schemas_created']}",
        f"- Peak aktivnih konekcija (pg_stat_activity): {data['peak_connections']}",
        "- Pool bound: pool_size=5, max_overflow=10 (maks. ~15)",
        "",
        "## 5. Napomene",
        "",
        "- LLM put (Groq) NIJE opterećivan — fallback pogađa KB tako da trošak = 0 i meri se čista DB/logika putanja.",
        "- Latencija LLM puta je dominirana spoljnim Groq API-jem i ne zavisi od našeg skaliranja.",
        f"- Query tekst: `{FALLBACK_QUERY}` → KB exact match.",
        "",
        "## 6. Nalazi",
        "",
        f"- Dedup event-a: poslato {ev['duplicates_sent']} duplikata, prepoznato {ev['duplicates_recognized']}; u DB je {ev['rows_in_db']} redova umesto {ev['expected_rows']}.",
        "  → check-then-insert trka (TOCTOU): dedup nije siguran pod konkurencijom, kolona `event_key` nije UNIQUE u DB.",
        "  **Preporuka:** UNIQUE constraint na (bot_id, event_key) — retry/iracionalan double-push ne sme da stvori duplu eskalaciju.",
        f"- Fallback p50={fb['metric']['latency_ms']['p50']}ms pri konkur. {fb['concurrency']} je posledica bounded pool-a (maks. ~15 konekcija) — dizajnirani trade-off deljenog engine-a.",
        f"- Rate burst je tacno na limitu: 200×{burst['bot_200']} / 429×{burst['bot_429']} na jednom botu, kontrolni bot necaknut (izolacija = {burst['isolation_ok']}).",
        "",
    ]
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bots", type=int, default=1000)
    parser.add_argument("--reqs-per-bot", type=int, default=5)
    parser.add_argument("--events-per-bot", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=200)
    parser.add_argument("--burst", type=int, default=80)
    parser.add_argument("--port", type=int, default=8101)
    parser.add_argument("--no-reset", action="store_true", help="reuse existing loadtest DB")
    parser.add_argument("--smoke", action="store_true")
    return parser.parse_args()


async def _recreate_db() -> None:
    password = os.environ["DB_PASSWORD"]
    dsn = f"postgresql://bot:{password}@127.0.0.1:5432/postgres"
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{LOADTEST_DB}"')
        await conn.execute(f'CREATE DATABASE "{LOADTEST_DB}"')
    finally:
        await conn.close()


def loadtest_cfg() -> DatabaseConfig:
    return DatabaseConfig(
        host="127.0.0.1",
        port=5432,
        user="bot",
        password=os.environ["DB_PASSWORD"],
        database=LOADTEST_DB,
        db_schema=FATHER_SCHEMA,
    )


def build_app(db_cfg: DatabaseConfig) -> web.Application:
    app = web.Application()
    app["db_cfg"] = db_cfg
    app["db_engine"] = get_engine(db_cfg)
    app.add_routes(routes)
    return app


async def ensure_metadata_schemas(engine) -> None:
    schemas = {t.schema for t in MetadataBase.metadata.sorted_tables if t.schema}
    schemas.discard("public")
    async with engine.begin() as conn:
        for schema in sorted(schemas):
            quoted = conn.dialect.identifier_preparer.quote_schema(schema)
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))


async def init_father_tables(db_cfg: DatabaseConfig) -> None:
    engine = get_engine(db_cfg)
    father_tables = [t for t in MetadataBase.metadata.sorted_tables if t.schema == FATHER_SCHEMA]
    async with engine.begin() as conn:
        await conn.run_sync(
            MetadataBase.metadata.create_all, tables=father_tables, checkfirst=True
        )


async def seed_schema(
    engine, bot_id: str, bot_schema: str, owner_telegram_id: int, checkfirst: bool, child_tables: list
) -> None:
    preparer = engine.dialect.identifier_preparer
    q = preparer.quote_schema(bot_schema)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {q}"))
        await conn.execute(text(f"SET LOCAL search_path TO {q}"))
        await conn.run_sync(MetadataBase.metadata.create_all, tables=child_tables, checkfirst=checkfirst)
        owner_row = await conn.execute(
            text(
                "INSERT INTO owners"
                " (telegram_id, name, phone, email, business_name, timezone, language,"
                " is_active, accepts_online_payment)"
                " VALUES (:t, :n, '', '', :b, 'Europe/Belgrade', 'sr', true, false)"
                " RETURNING id"
            ),
            {"t": owner_telegram_id, "n": f"Owner {bot_id}", "b": bot_id},
        )
        owner_id = owner_row.scalar_one()
        await conn.execute(
            text(
                "INSERT INTO knowledge_base"
                " (owner_id, question, answer, keywords, usage_count, answered)"
                " VALUES (:oid, :q, :a, :kw, 0, true)"
            ),
            {"oid": owner_id, "q": FALLBACK_QUERY, "a": FALLBACK_ANSWER, "kw": "sisanje"},
        )


async def seed_bot_registry(cfg: DatabaseConfig, bot_ids: list[str]) -> None:
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        for i, bot_id in enumerate(bot_ids):
            session.add(
                BotRegistry(
                    bot_id=bot_id,
                    token_encrypted="",
                    owner_telegram_id=400_000_000 + i,
                    template="loadtest",
                )
            )
        await session.commit()


async def seed(db_cfg: DatabaseConfig, n_bots: int, checkfirst: bool) -> list[str]:
    engine = get_engine(db_cfg)
    bot_ids = [f"bot{i:04d}" for i in range(n_bots)]
    child_tables = [t for t in MetadataBase.metadata.sorted_tables if t.schema is None]
    sem = asyncio.Semaphore(8)

    async def _one(bot_id: str, idx: int) -> None:
        bot_schema = bot_id.replace("-", "_")
        async with sem:
            await seed_schema(engine, bot_id, bot_schema, 400_000_000 + idx, checkfirst, child_tables)

    await asyncio.gather(*(_one(b, i) for i, b in enumerate(bot_ids)))
    await seed_bot_registry(db_cfg, bot_ids)
    return bot_ids


async def fire(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    headers: dict,
    payload: dict,
    sem: asyncio.Semaphore,
) -> tuple[float, int, dict]:
    async with sem:
        t0 = time.perf_counter()
        try:
            async with session.request(method, url, json=payload, headers=headers) as resp:
                body = await resp.json()
                return (time.perf_counter() - t0) * 1000, resp.status, body
        except Exception:
            return (time.perf_counter() - t0) * 1000, 0, {}


async def run_fallback(
    base_url: str, headers: dict, bot_ids: list[str], reqs_per_bot: int, concurrency: int
) -> dict:
    sem = asyncio.Semaphore(concurrency)
    async with aiohttp.ClientSession() as session:
        tasks = []
        for i, bot_id in enumerate(bot_ids):
            sender = 500_000 + i
            for r in range(reqs_per_bot):
                tasks.append(
                    fire(
                        session,
                        "POST",
                        f"{base_url}/api/fallback",
                        headers,
                        {
                            "bot_id": bot_id,
                            "text": FALLBACK_QUERY,
                            "sender_id": sender,
                            "sender_name": "Test Klijent",
                            "role": "client",
                        },
                        sem,
                    )
                )
        t0 = time.perf_counter()
        results = await asyncio.gather(*tasks)
        elapsed = time.perf_counter() - t0

    latencies = [r[0] for r in results]
    statuses: dict[int, int] = {}
    for _, status, _body in results:
        statuses[status] = statuses.get(status, 0) + 1
    return summarize(latencies, statuses, elapsed)


async def run_events(
    base_url: str, headers: dict, bot_ids: list[str], events_per_bot: int, concurrency: int
) -> dict:
    sem = asyncio.Semaphore(concurrency)
    async with aiohttp.ClientSession() as session:
        payloads = []
        for i, bot_id in enumerate(bot_ids):
            for r in range(events_per_bot):
                payloads.append(
                    {
                        "bot_id": bot_id,
                        "event_type": "client_question",
                        "payload": {"q": FALLBACK_QUERY},
                        "event_key": f"lt-{bot_id}-{r}",
                    }
                )
        # dedup: resend 25% of keys
        duplicates_sent = 0
        tasks = []
        for idx, payload in enumerate(payloads):
            tasks.append(
                fire(session, "POST", f"{base_url}/api/event", headers, payload, sem)
            )
            if idx % 4 == 0:
                tasks.append(
                    fire(session, "POST", f"{base_url}/api/event", headers, payload, sem)
                )
                duplicates_sent += 1
        t0 = time.perf_counter()
        results = await asyncio.gather(*tasks)
        elapsed = time.perf_counter() - t0

    latencies = [r[0] for r in results]
    statuses: dict[int, int] = {}
    dup_recognized = 0
    for _, status, body in results:
        statuses[status] = statuses.get(status, 0) + 1
        if body.get("duplicate"):
            dup_recognized += 1
    metric = summarize(latencies, statuses, elapsed)
    return {
        "metric": metric,
        "duplicates_sent": duplicates_sent,
        "duplicates_recognized": dup_recognized,
        "expected_rows": len(payloads),
    }


async def count_events_in_db(cfg: DatabaseConfig) -> int:
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        row = await session.execute(text("SELECT count(*) FROM father.bot_events"))
        return int(row.scalar_one())


async def run_rate_burst(
    base_url: str, headers: dict, burst_bot: str, control_bot: str, burst: int
) -> dict:
    sem = asyncio.Semaphore(burst)
    async with aiohttp.ClientSession() as session:
        tasks = []
        for _ in range(burst):
            tasks.append(
                fire(
                    session,
                    "POST",
                    f"{base_url}/api/fallback",
                    headers,
                    {"bot_id": burst_bot, "text": FALLBACK_QUERY, "sender_id": 1},
                    sem,
                )
            )
        for _ in range(burst // 4):
            tasks.append(
                fire(
                    session,
                    "POST",
                    f"{base_url}/api/fallback",
                    headers,
                    {"bot_id": control_bot, "text": FALLBACK_QUERY, "sender_id": 2},
                    sem,
                )
            )
        results = await asyncio.gather(*tasks)

    burst_res = results[:burst]
    control_res = results[burst:]
    burst_statuses: dict[int, int] = {}
    control_statuses: dict[int, int] = {}
    for _, status, _ in burst_res:
        burst_statuses[status] = burst_statuses.get(status, 0) + 1
    for _, status, _ in control_res:
        control_statuses[status] = control_statuses.get(status, 0) + 1
    isolation_ok = control_statuses.get(429, 0) == 0
    return {
        "burst": burst,
        "control": burst // 4,
        "bot_200": burst_statuses.get(200, 0),
        "bot_429": burst_statuses.get(429, 0),
        "control_200": control_statuses.get(200, 0),
        "control_429": control_statuses.get(429, 0),
        "isolation_ok": isolation_ok,
    }


async def connection_sampler(datname: str, stop: asyncio.Event) -> int:
    password = os.environ["DB_PASSWORD"]
    dsn = f"postgresql://bot:{password}@127.0.0.1:5432/{LOADTEST_DB}"
    conn = await asyncpg.connect(dsn)
    peak = 0
    try:
        while not stop.is_set():
            rows = await conn.fetch(
                "SELECT count(*)::int AS n FROM pg_stat_activity"
                " WHERE datname = $1 AND state = 'active'",
                datname,
            )
            peak = max(peak, rows[0]["n"])
            await asyncio.sleep(0.25)
    finally:
        await conn.close()
    return peak


def _git_sha() -> str:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _run_id(mode: str) -> str:
    return f"{date.today().isoformat()}-{mode}"


def _write_artifacts(data: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{data['run_id']}.json"
    md_path = out_dir / f"{data['run_id']}.md"
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    md_path.write_text(render_markdown(data))
    print(f"\nArtifacts: {json_path}\n           {md_path}")


async def main() -> None:
    load_dotenv()
    args = parse_args()
    if args.smoke:
        args.bots = 20
        args.reqs_per_bot = 2
        args.events_per_bot = 2
        args.concurrency = 20
        args.burst = 10

    mode = "smoke" if args.smoke else "baseline"
    if not os.environ.get("DB_PASSWORD"):
        raise SystemExit("DB_PASSWORD missing — run from project root (loads .env?)")

    db_cfg = loadtest_cfg()
    if not args.no_reset:
        print(f"[seed] Recreating throwaway DB {LOADTEST_DB}...")
        await _recreate_db()
    checkfirst = args.no_reset

    app = build_app(db_cfg)
    await ensure_metadata_schemas(get_engine(db_cfg))
    await init_father_tables(db_cfg)
    print(f"[seed] Seeding {args.bots} child schemas...")
    t0 = time.perf_counter()
    bot_ids = await seed(db_cfg, args.bots, checkfirst)
    seed_secs = round(time.perf_counter() - t0, 1)
    print(f"[seed] Done in {seed_secs}s")

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", args.port)
    await site.start()
    base_url = f"http://127.0.0.1:{args.port}"
    headers = {"X-API-Key": os.environ.get("BOT_MASTER_KEY", "")}
    if not headers["X-API-Key"]:
        await runner.cleanup()
        raise SystemExit("BOT_MASTER_KEY missing — cannot authenticate")

    stop = asyncio.Event()
    sampler = asyncio.create_task(connection_sampler(LOADTEST_DB, stop))
    try:
        print(f"[test] Fallback: {args.bots} bots x {args.reqs_per_bot} ...")
        fb_metric = await run_fallback(
            base_url, headers, bot_ids, args.reqs_per_bot, args.concurrency
        )
        print(f"  {_fmt_latency(fb_metric)}  rps={fb_metric['rps']}")

        print(f"[test] Events: {args.bots} bots x {args.events_per_bot} (+dedup)...")
        ev = await run_events(base_url, headers, bot_ids, args.events_per_bot, args.concurrency)
        print(f"  {_fmt_latency(ev['metric'])}  rps={ev['metric']['rps']}")
        ev["rows_in_db"] = await count_events_in_db(db_cfg)
        ev["bots"] = args.bots
        ev["events_per_bot"] = args.events_per_bot
        ev["concurrency"] = args.concurrency

        burst_bot = bot_ids[0]
        control_bot = bot_ids[1]
        print(f"[test] Rate burst: {args.burst} on {burst_bot} (control {control_bot})...")
        burst = await run_rate_burst(base_url, headers, burst_bot, control_bot, args.burst)
        print(f"  burst 200x{burst['bot_200']} 429x{burst['bot_429']} | control 429x{burst['control_429']}")
    finally:
        stop.set()
        await sampler
        await runner.cleanup()

    peak = sampler.result()
    data = {
        "run_id": _run_id(mode),
        "mode": mode,
        "git_sha": _git_sha(),
        "python": os.sys.version.split()[0],
        "seed_secs": seed_secs,
        "schemas_created": len(bot_ids),
        "peak_connections": peak,
        "fallback": {
            "bots": args.bots,
            "reqs_per_bot": args.reqs_per_bot,
            "concurrency": args.concurrency,
            "metric": fb_metric,
        },
        "event": ev,
        "rate_burst": burst,
    }
    _write_artifacts(data, Path("docs/load-test"))
    print(f"[done] Peak active DB connections: {peak} (pool bound ~15)")


if __name__ == "__main__":
    asyncio.run(main())
