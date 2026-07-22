from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Employee


@dataclass
class GuidanceStep:
    step_id: str
    prompt: str
    input_type: Literal["text", "choice", "auto"]
    options: list[tuple[str, str]] | None = None
    next_step: str | None = None
    handler: Callable | None = None


@dataclass
class GuidanceSession:
    role: str
    flow: str
    active: bool = True
    step: str = ""
    data: dict[str, Any] = field(default_factory=dict)


def start_guidance(context: ContextTypes.DEFAULT_TYPE, role: str, flow: str, initial_step: str) -> None:
    context.user_data["guidance"] = GuidanceSession(
        role=role, flow=flow, step=initial_step
    )


def end_guidance(context: ContextTypes.DEFAULT_TYPE) -> None:
    session = context.user_data.get("guidance")
    if session:
        session.active = False


def is_guidance_active(context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data.get("guidance")
    return bool(session and session.active)


async def process_guidance_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    session = context.user_data.get("guidance")
    if not session or not session.active:
        return False
    return True


async def resolve_role(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    user = update.effective_user
    if not user:
        return "client"
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if user.id == cfg.bot.owner_id:
        return "owner"
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        async with sm() as session:
            result = await session.execute(
                select(Employee).where(Employee.telegram_id == user.id, Employee.is_active)
            )
            if result.scalars().first():
                return "employee"
    return "client"
