from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

from aiohttp import web
from groq import APIError
from sqlalchemy import select
from sqlalchemy import text as sa_text

from src.database import child_session, get_sessionmaker
from src.father.auth import require_auth
from src.father.groq_client import DEFAULT_GROQ_MODEL, chat_completion
from src.father.rate_limit import FixedWindowLimiter, PerBotCircuitBreaker
from src.father.routes import routes
from src.father.selfimprove.counter import increment_question_counter
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.father.selfimprove.intent import detect_intent
from src.father.validation import is_valid_bot_id
from src.models.child import (
    BotQuestion,
    Employee,
    KnowledgeBase,
    Location,
    Owner,
    Schedule,
    Service,
)
from src.models.father import AiCostLog

logger = logging.getLogger(__name__)

FALLBACK_MODEL = DEFAULT_GROQ_MODEL
FALLBACK_RATE_PER_MIN = 60
FALLBACK_BUDGET_CALLS_PER_DAY = 50
FALLBACK_CLIENT_CALLS_PER_DAY = 10

_CB_THRESHOLD = 3
_CB_COOLDOWN = 300  # 5 minutes

_cb = PerBotCircuitBreaker(threshold=_CB_THRESHOLD, cooldown_secs=_CB_COOLDOWN)
_rate_limiter = FixedWindowLimiter(limit=FALLBACK_RATE_PER_MIN, window_secs=60)
_daily_budget = FixedWindowLimiter(limit=FALLBACK_BUDGET_CALLS_PER_DAY, window_secs=86400)
_client_limiter = FixedWindowLimiter(limit=FALLBACK_CLIENT_CALLS_PER_DAY, window_secs=86400)

# Reference to background self-improve detection tasks so the event loop
# doesn't garbage-collect them mid-run.
_detection_tasks: set[asyncio.Task] = set()


def _is_circuit_open(bot_id: str) -> bool:
    return _cb.is_open(bot_id)


def _record_failure(bot_id: str) -> None:
    _cb.record_failure(bot_id)


def _record_success(bot_id: str) -> None:
    _cb.record_success(bot_id)


def _build_business_context(services, employees, locations, schedule) -> str:
    day_names = ["ponedeljak", "utorak", "sreda", "cetvrtak", "petak", "subota", "nedelja"]
    schedule_str = (
        "; ".join(
            f"{day_names[s.day_of_week]}: {s.start_time.isoformat()}-{s.end_time.isoformat()}"
            for s in schedule
        )
        if schedule
        else "nije definisano"
    )

    return (
        f"Danasnji datum: {date.today().isoformat()}\n"
        f"Usluge: {', '.join(f'{s.name} ({s.duration_minutes}min, {s.price}EUR)' for s in services) if services else 'nema definisanih'}\n"
        f"Zaposleni: {', '.join(e.name for e in employees) if employees else 'nema'}\n"
        f"Lokacije: {', '.join(f'{loc.name} ({loc.address})' for loc in locations) if locations else 'nije definisano'}\n"
        f"Radno vreme: {schedule_str}\n"
    )


async def _query_knowledge_base(session, text: str) -> KnowledgeBase | None:
    # 1. Exact match first
    result = await session.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.question == text,
            KnowledgeBase.answered.is_(True),
        )
    )
    kb = result.scalar_one_or_none()
    if kb:
        return kb
    # 2. Fallback to ILIKE partial match
    result = await session.execute(
        select(KnowledgeBase)
        .where(
            KnowledgeBase.question.ilike(f"%{text[:50]}%"),
            KnowledgeBase.answered.is_(True),
        )
        .order_by(KnowledgeBase.usage_count.desc())
    )
    return result.scalar_one_or_none()


async def _save_to_knowledge_base(session, owner_id: int, question: str, answer: str) -> None:
    kb = KnowledgeBase(
        owner_id=owner_id,
        question=question[:500],
        answer=answer,
        keywords=",".join(question.lower().split()[:10]),
        answered=True,
    )
    session.add(kb)


async def _log_question(session, owner_id: int, text: str) -> int | None:
    bq = BotQuestion(
        owner_id=owner_id,
        question=text[:500],
        status="answered",
        source="fallback",
        asked_at=datetime.now(timezone.utc),
        answered_at=datetime.now(timezone.utc),
    )
    session.add(bq)
    await session.flush()
    return bq.id


async def _log_cost(
    session,
    model: str,
    duration_ms: int,
    success: bool,
    error_message: str | None = None,
    bot_id: str | None = None,
) -> None:
    cl = AiCostLog(
        agent_role="fallback",
        model=model,
        input_tokens=0,
        output_tokens=0,
        cost=0.0,
        duration_ms=duration_ms,
        success=success,
        error_message=error_message,
        bot_id=bot_id,
    )
    session.add(cl)


_ROLE_PROMPTS = {
    "owner": (
        "Ti si asistent za VLASNIKA malog biznisa koji koristi Telegram bot.\n"
        "Odgovori kratko i konkretno o podesavanjima, rasporedu, izvestajima, uslugama.\n"
        "Ako korisnik zeli da nesto podesi ili promeni, objasni kako (komanda ili korak)."
    ),
    "employee": (
        "Ti si asistent za RADNIKA (zaposlenog) koji koristi Telegram bot za svoj raspored i usluge.\n"
        "Odgovori o rasporedu, uslugama i terminima zaposlenog.\n"
        "Ako korisnik zeli da nesto uradi, objasni kako (komanda ili korak)."
    ),
    "client": (
        "Ti si asistent za KLIJENTA koji zeli da zakaze termin kod malog biznisa.\n"
        "Odgovori o cenama, uslugama, radnom vremenu i lokaciji koristeci tacne podatke.\n"
        "Ako klijent zeli da zakaze, objasni kako (meni ili komanda)."
    ),
}


def _suggestion_instructions(help_enabled: bool) -> str:
    if not help_enabled:
        return ""
    return (
        "5. SVAKI odgovor mora da zavrsi SUGESTIJOM sledece akcije "
        "(npr. '/help', '/setup', 'zakazi preko menija', ili konkretan korak).\n"
    )


async def _ask_llm(
    bot_id: str, text: str, context: str, role: str = "client", help_enabled: bool = True
) -> dict:
    role_section = _ROLE_PROMPTS.get(role, _ROLE_PROMPTS["client"])
    instructions = _suggestion_instructions(help_enabled)
    system_prompt = (
        "Ti si asistent za biznis chat bot. Odgovaras na SRPSKOM.\n"
        f"{role_section}\n"
        "Instrukcije:\n"
        "1. Ako je pitanje vezano za poslovanje (cene, usluge, radno vreme, lokacija) i podaci postoje -> odgovori tacnim podacima\n"
        "2. Ako je pitanje opste (datum, vreme, pozdrav) -> odgovori prirodno\n"
        "3. Ako ne znas odgovor -> vrati: 'Nemam te informacije, potrudicu se da ih za vas dobavim!'\n"
        "4. Ako je pitanje van domena -> 'To pitanje je van mog domena. Mozda vam mogu pomoci oko zakazivanja termina?'\n"
        f"{instructions}"
        f"\nKontekst bota (bot_id: {bot_id}):\n{context}"
    )
    answer_label = "odgovor sa sugestijom" if help_enabled else "odgovor"
    user_msg = (
        f'Korisnik pita: "{text}"\n\n'
        f'Odgovori u JSON formatu: {{"type": "answer"|"unknown"|"out_of_domain", "text": "{answer_label}"}}'
    )

    raw = await chat_completion(system_prompt, user_msg, temperature=0.3)
    try:
        result = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        result = {
            "type": "unknown",
            "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!",
        }

    return result


def _maybe_append_suggestion(text: str, role: str, help_enabled: bool) -> str:
    if not help_enabled:
        return text
    if re.search(r"\n?\s*(slede[cć]a akcija:|sugestij)", text, re.IGNORECASE):
        return text
    suggestion = {
        "owner": "\n\nSlede\u0107a akcija: /setup ili /help",
        "employee": "\n\nSlede\u0107a akcija: proverite svoj raspored preko menija",
        "client": "\n\nSlede\u0107a akcija: /help ili zakazivanje preko menija",
    }.get(role, "\n\nSlede\u0107a akcija: /help")
    return f"{text}{suggestion}"


def _strip_suggestion(text: str) -> str:
    # Remove trailing "Sledeća akcija: ..." (or "...sugestija...") block
    return re.sub(r"\n\s*Slede[cć]a akcija:[^\n]*$", "", text).rstrip()


@asynccontextmanager
async def _child_session(request: web.Request, bot_id: str):
    father_cfg = request.app["db_cfg"]
    async with child_session(father_cfg, bot_id) as session:
        yield session


async def _run_detection(bot_id: str, text: str, context: str, db_cfg) -> None:
    try:
        from src.father.selfimprove.detect import detect_gap
        from src.father.selfimprove.proposals import create_or_bump_proposal

        proposal = await detect_gap(bot_id, text, context)
        if proposal and proposal.matched:
            await create_or_bump_proposal(db_cfg, bot_id, proposal)

        # NEW: increment proactive KB counter and enqueue if threshold reached
        intent = detect_intent(text)
        if intent != "other":
            language = "sr"  # TODO: detect from context or default
            count = await increment_question_counter(bot_id, text, intent, language, db_cfg)
            if count > 0:
                await enqueue_proactive_kb(bot_id, text, intent, language, count, db_cfg)
    except Exception:
        logger.exception("Self-improve detection failed (bot_id=%s)", bot_id)


@routes.post("/api/fallback")
@require_auth
async def fallback_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    bot_id = data.get("bot_id")
    text = data.get("text", "")
    role = data.get("role", "client")
    help_enabled = data.get("help_enabled", True)

    if not bot_id or not text:
        return web.json_response({"error": "bot_id and text required"}, status=400)

    if not is_valid_bot_id(bot_id):
        return web.json_response({"error": "invalid bot_id"}, status=400)

    sender_id = data.get("sender_id")

    if not _rate_limiter.allow(bot_id):
        return web.json_response({"error": "rate limit exceeded for bot"}, status=429)

    if _is_circuit_open(bot_id):
        logger.info("Circuit breaker open — skipping LLM for %s", bot_id)
        return web.json_response(
            {
                "type": "unknown",
                "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
                "escalate": True,
            }
        )

    if sender_id is not None and not _client_limiter.allow((bot_id, sender_id)):
        return web.json_response(
            {
                "type": "unknown",
                "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
            }
        )

    father_sm = get_sessionmaker(request.app["db_cfg"])
    budget_left = _daily_budget.remaining(bot_id)
    call_llm = budget_left > 0

    async with _child_session(request, bot_id) as session:
        await session.execute(sa_text("SELECT 1"))  # warm connection

        services = (await session.execute(select(Service))).scalars().all()
        employees = (
            (await session.execute(select(Employee).where(Employee.is_active))).scalars().all()
        )
        locations = (await session.execute(select(Location))).scalars().all()
        schedule = (await session.execute(select(Schedule))).scalars().all()
        context = _build_business_context(services, employees, locations, schedule)

        owner = (await session.execute(select(Owner).limit(1))).scalar_one_or_none()

        # KB exact/ILIKE lookup
        kb_match = await _query_knowledge_base(session, text)
        if kb_match:
            kb_match.usage_count += 1
            await session.commit()
            kb_answer = _strip_suggestion(kb_match.answer) if not help_enabled else kb_match.answer
            return web.json_response(
                {
                    "type": "answer",
                    "text": _maybe_append_suggestion(kb_answer, role, help_enabled),
                }
            )

        if not call_llm:
            logger.info("LLM budget exhausted for %s", bot_id)
            return web.json_response(
                {
                    "type": "unknown",
                    "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!",
                    "escalate": True,
                    "context": context,
                }
            )

        t0 = time.time()
        try:
            llm_result = await _ask_llm(bot_id, text, context, role=role, help_enabled=help_enabled)
            duration_ms = int((time.time() - t0) * 1000)
            _daily_budget.allow(bot_id)
            _record_success(bot_id)
        except APIError as exc:
            duration_ms = int((time.time() - t0) * 1000)
            _record_failure(bot_id)
            logger.warning("Groq API error for %s: %s", bot_id, exc)
            async with father_sm() as fs:
                await _log_cost(fs, FALLBACK_MODEL, duration_ms, False, str(exc), bot_id=bot_id)
                await fs.commit()
            return web.json_response(
                {
                    "type": "unknown",
                    "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
                    "escalate": True,
                    "context": context,
                }
            )

        answer_type = llm_result.get("type", "unknown")
        answer_text = llm_result.get("text", "Nemam te informacije...")
        escalate = answer_type in ("unknown", "out_of_domain")

        # Log to child_bot_questions (answered only — child logs pending escalations)
        if owner and answer_type == "answer":
            await _log_question(session, owner.id, text)

        # Cache successful answers in KB
        if answer_type == "answer" and owner:
            await _save_to_knowledge_base(session, owner.id, text, answer_text)

        await session.commit()

    # Self-improving: detekcija u pozadini — klijent odmah dobija odgovor,
    # bez čekanja na LLM round-trip detekcije. Samo za unknown (NE out_of_domain).
    if answer_type == "unknown":
        task = asyncio.create_task(_run_detection(bot_id, text, context, request.app["db_cfg"]))
        _detection_tasks.add(task)
        task.add_done_callback(_detection_tasks.discard)

    # Log cost in father schema
    async with father_sm() as fs:
        await _log_cost(fs, FALLBACK_MODEL, duration_ms, True, bot_id=bot_id)
        await fs.commit()

    answer_text = _maybe_append_suggestion(answer_text, role, help_enabled)
    if not help_enabled:
        answer_text = _strip_suggestion(answer_text)

    return web.json_response(
        {
            "type": answer_type,
            "text": answer_text,
            "escalate": escalate,
            "context": context if escalate else "",
        }
    )
