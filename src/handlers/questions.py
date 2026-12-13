from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.models.child import BotAnswer, BotQuestion, KnowledgeBase, Owner
from src.services.question_utils import normalize_question
from src.services.registry_client import send_event_to_father

logger = logging.getLogger(__name__)

MAX_ESCALATIONS_PER_CLIENT_DAY = 3
MAX_OPEN_QUESTIONS_PER_BOT = 5
REPLY_SESSION_TIMEOUT_SECONDS = 600

_REPLY_RE = re.compile(r"^q:reply:(\d+):(single|group)$")
_KB_RE = re.compile(r"^q:kb:(\d+)$")


def _owner_id_from(context) -> int | None:
    return context.bot_data.get("_owner_id")


def _sm_from(context):
    return context.bot_data.get("_sessionmaker")


async def _load_owner(session, owner_telegram_id: int) -> Owner | None:
    result = await session.execute(select(Owner).where(Owner.telegram_id == owner_telegram_id))
    return result.scalar_one_or_none()


def _members_of(question: BotQuestion) -> list[dict]:
    try:
        members = json.loads(question.member_json or "[]")
        if isinstance(members, list):
            return [m for m in members if isinstance(m, dict) and m.get("telegram_id")]
    except Exception:
        pass
    if question.client_telegram_id:
        return [{"telegram_id": question.client_telegram_id, "name": question.client_name or ""}]
    return []


async def _send_client_question_event(context, question: BotQuestion) -> None:
    bot_id = context.bot_data.get("_bot_id", "config")
    try:
        await send_event_to_father(
            bot_id,
            "client_question",
            {
                "question_text": question.question,
                "normalized": question.normalized_text,
                "client_telegram_id": question.client_telegram_id,
                "client_name": question.client_name,
            },
        )
    except Exception:
        logger.exception("Failed to send client_question event (bot_id=%s)", bot_id)


async def escalate_question(context, user, text: str, result: dict) -> bool:
    sm = _sm_from(context)
    if not sm:
        return False

    owner_id = _owner_id_from(context)
    if not owner_id:
        return False

    if user.id == owner_id:
        logger.info("Skipping escalation for owner (user_id=%s)", user.id)
        return False

    normalized = normalize_question(text)
    member = {"telegram_id": user.id, "name": user.full_name or ""}

    async with sm() as session:
        owner = await _load_owner(session, owner_id)
        if not owner:
            return False

        start_of_day = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        count_result = await session.execute(
            select(BotQuestion).where(
                BotQuestion.client_telegram_id == user.id,
                BotQuestion.created_at >= start_of_day,
            )
        )
        today_count = len(count_result.scalars().all())
        if today_count >= MAX_ESCALATIONS_PER_CLIENT_DAY:
            logger.info(
                "Escalation throttled for client %s (bot_id=%s)", user.id, context.bot_data.get("_bot_id")
            )
            return False

        open_result = await session.execute(
            select(BotQuestion).where(
                BotQuestion.owner_id == owner.id,
                BotQuestion.status.in_(["pending", "asked"]),
            )
        )
        open_questions = open_result.scalars().all()
        if len(open_questions) >= MAX_OPEN_QUESTIONS_PER_BOT:
            logger.info(
                "Escalation cap reached for bot (bot_id=%s)", context.bot_data.get("_bot_id")
            )
            return False

        existing = next(
            (
                q
                for q in open_questions
                if q.normalized_text == normalized and q.normalized_text
            ),
            None,
        )
        if existing:
            members = _members_of(existing)
            if not any(m["telegram_id"] == user.id for m in members):
                members.append(member)
                existing.member_json = json.dumps(members, ensure_ascii=False)
                await session.commit()
            await _send_client_question_event(context, existing)
            return True

        question = BotQuestion(
            owner_id=owner.id,
            question=text[:500],
            status="pending",
            source="escalation",
            client_telegram_id=user.id,
            client_name=user.full_name or "",
            normalized_text=normalized,
            context_text=result.get("context", "")[:1000],
            member_json=json.dumps([member], ensure_ascii=False),
        )
        session.add(question)
        await session.commit()
        await session.refresh(question)

    await _send_client_question_event(context, question)
    return True


async def handle_question_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    callback = update.callback_query
    if not callback or not callback.data:
        return
    if _owner_id_from(context) is None or update.effective_user is None or update.effective_user.id != _owner_id_from(context):
        return

    match = _REPLY_RE.fullmatch(callback.data)
    if not match:
        return
    question_id, mode = int(match.group(1)), match.group(2)
    await callback.answer()

    sm = _sm_from(context)
    if not sm:
        await callback.edit_message_text("Greška: sesija nije dostupna.")
        return

    async with sm() as session:
        question = await session.get(BotQuestion, question_id)
        if not question or question.status in ("answered", "resolved"):
            await callback.edit_message_text("Ovo pitanje više nije aktivno.")
            return
        if context.user_data is not None:
            context.user_data["_reply_target"] = {
                "question_id": question_id,
                "mode": mode,
                "expires_at": datetime.now(timezone.utc)
                + timedelta(seconds=REPLY_SESSION_TIMEOUT_SECONDS),
            }

    await callback.edit_message_text("Ukucajte odgovor klijentu.")


async def _save_answer_to_kb(context, question: BotQuestion, answer_text: str) -> None:
    sm = _sm_from(context)
    if not sm:
        return
    async with sm() as session:
        kb = KnowledgeBase(
            owner_id=question.owner_id,
            question=question.question[:500],
            answer=answer_text,
            keywords=normalize_question(question.question)[:500],
            answered=True,
        )
        session.add(kb)
        await session.commit()


async def handle_kb_caching(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    callback = update.callback_query
    if not callback or not callback.data:
        return
    if _owner_id_from(context) is None or update.effective_user is None or update.effective_user.id != _owner_id_from(context):
        return

    match = _KB_RE.fullmatch(callback.data)
    if not match:
        return
    question_id = int(match.group(1))
    await callback.answer()

    sm = _sm_from(context)
    if not sm:
        await callback.edit_message_text("Greška: sesija nije dostupna.")
        return

    async with sm() as session:
        question = await session.get(BotQuestion, question_id)
        if not question:
            await callback.edit_message_text("Pitanje nije pronađeno.")
            return
        result = await session.execute(
            select(BotAnswer)
            .where(BotAnswer.question_id == question.id)
            .order_by(BotAnswer.id.desc())
            .limit(1)
        )
        answer = result.scalar_one_or_none()
        if not answer:
            await callback.edit_message_text("Nema zabeleženog odgovora.")
            return
        answer_text = answer.answer

    await _save_answer_to_kb(context, question, answer_text)
    await callback.edit_message_text(
        "U redu — bot će ubuduće sam odgovarati na ovo pitanje. ✅"
    )


def _owner_message(question: BotQuestion, context_text: str) -> str:
    name = question.client_name or f"klijent #{question.client_telegram_id or '?'}"
    lines = [f"🤖 *Pitanje klijenta:*\n{name} pita:\n{question.question}"]
    if context_text:
        lines.append(f"\n*Kontekst:*\n{context_text}")
    members = _members_of(question)
    if len(members) > 1:
        lines.append(f"\nℹ️ Isto pitanje pitalo je još {len(members) - 1} klijent(a).")
    return "\n".join(lines)


def owner_markup(question_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "Odgovori klijentu", callback_data=f"q:reply:{question_id}:single"
                )
            ],
            [
                InlineKeyboardButton(
                    "Odgovori svima sa istim pitanjem",
                    callback_data=f"q:reply:{question_id}:group",
                )
            ],
        ]
    )


question_reply_handler = CallbackQueryHandler(handle_question_reply, pattern=_REPLY_RE)
kb_caching_handler = CallbackQueryHandler(handle_kb_caching, pattern=_KB_RE)
