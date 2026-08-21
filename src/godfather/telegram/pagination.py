from __future__ import annotations

from sqlalchemy import func, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.database import get_sessionmaker
from src.godfather.feature_requests import get_pending_feature_requests
from src.godfather.telegram.auth import require_owner
from src.godfather.telegram.formatters import (
    format_fathers_list,
    format_features,
)
from src.models.godfather import FatherRegistry


async def _build_pagination_keyboard(
    prefix: str,
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup | None:
    if total_pages <= 1:
        return None
    buttons = []
    if page > 1:
        buttons.append(
            InlineKeyboardButton("\u25c0 Prethodna", callback_data=f"{prefix}:{page - 1}")
        )
    if page < total_pages:
        buttons.append(
            InlineKeyboardButton("Slede\u0107a \u25b6", callback_data=f"{prefix}:{page + 1}")
        )
    return InlineKeyboardMarkup([buttons])


async def cmd_fathers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    try:
        page = int(context.args[0]) if context.args else 1
    except (ValueError, IndexError):
        await update.message.reply_text("Neispravan broj stranice.")
        return
    per_page = 10
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total = await session.scalar(select(func.count(FatherRegistry.id)))
        result = await session.execute(
            select(FatherRegistry)
            .order_by(FatherRegistry.father_id)
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        fathers = result.scalars().all()
    total_pages = max(1, ((total or 0) + per_page - 1) // per_page)
    items = [
        dict(
            father_id=f.father_id,
            status=f.status,
            is_active=f.is_active,
            child_bot_count=0,
            last_report_at=str(f.last_report_at or "-"),
        )
        for f in fathers
    ]
    keyboard = await _build_pagination_keyboard("fathers", page, total_pages)
    await update.message.reply_text(
        format_fathers_list(items, page, total_pages),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def cmd_features(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    try:
        page = int(context.args[0]) if context.args else 1
    except (ValueError, IndexError):
        await update.message.reply_text("Neispravan broj stranice.")
        return
    per_page = 5
    features = await get_pending_feature_requests(db_cfg, implemented=False)
    total_pages = max(1, (len(features) + per_page - 1) // per_page)
    page_items = features[(page - 1) * per_page : page * per_page]
    keyboard = await _build_pagination_keyboard("features", page, total_pages)
    await update.message.reply_text(
        format_features(page_items, page, total_pages),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def pagination_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    require_owner(update, context)
    query = update.callback_query
    await query.answer()
    data = query.data
    if not data or ":" not in data:
        return
    prefix, page_str = data.split(":", 1)
    try:
        page = int(page_str)
    except ValueError:
        return
    db_cfg = context.application.bot_data["db_cfg"]

    if prefix == "fathers":
        per_page = 10
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            total = await session.scalar(select(func.count(FatherRegistry.id)))
            result = await session.execute(
                select(FatherRegistry)
                .order_by(FatherRegistry.father_id)
                .offset((page - 1) * per_page)
                .limit(per_page)
            )
            fathers = result.scalars().all()
        total_pages = max(1, ((total or 0) + per_page - 1) // per_page)
        items = [
            dict(
                father_id=f.father_id,
                status=f.status,
                is_active=f.is_active,
                child_bot_count=0,
                last_report_at=str(f.last_report_at or "-"),
            )
            for f in fathers
        ]
        keyboard = await _build_pagination_keyboard("fathers", page, total_pages)
        await query.edit_message_text(
            format_fathers_list(items, page, total_pages),
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
    elif prefix == "features":
        per_page = 5
        features = await get_pending_feature_requests(db_cfg, implemented=False)
        total_pages = max(1, (len(features) + per_page - 1) // per_page)
        page_items = features[(page - 1) * per_page : page * per_page]
        keyboard = await _build_pagination_keyboard("features", page, total_pages)
        await query.edit_message_text(
            format_features(page_items, page, total_pages),
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
