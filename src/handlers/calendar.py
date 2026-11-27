from __future__ import annotations

import calendar
import logging
import secrets
from datetime import date
from typing import TYPE_CHECKING

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    pass

from src.shared.scheduling import (
    _expanded_selected,
    _month_title,
)

logger = logging.getLogger(__name__)


def _build_month_view(
    year: int, month: int, selected: set[date], marks: dict[date, str] | None = None
) -> tuple[list[list[InlineKeyboardButton]], str]:
    cal = calendar.Calendar(firstweekday=0)  # ponedeljak prvi
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton("◀️", callback_data="cal:T:nav:-1"),
            InlineKeyboardButton(f"{_month_title(year, month)}", callback_data="cal:noop"),
            InlineKeyboardButton("▶️", callback_data="cal:T:nav:1"),
        ]
    ]
    weekday_row = [
        InlineKeyboardButton(w, callback_data="cal:noop")
        for w in ["Po", "Ut", "Sr", "Če", "Pe", "Su", "Ne"]
    ]
    rows.append(weekday_row)

    for week in cal.monthdayscalendar(year, month):
        row: list[InlineKeyboardButton] = []
        for day_num in week:
            if day_num == 0:
                row.append(InlineKeyboardButton(" ", callback_data="cal:noop"))
                continue
            d = date(year, month, day_num)
            if marks and d in marks:
                mark = f"{marks[d]} "
            else:
                mark = "✅ " if d in selected else ""
            row.append(
                InlineKeyboardButton(
                    f"{mark}{day_num}", callback_data=f"cal:T:day:{d.isoformat()}"
                )
            )
        rows.append(row)

    return rows, _month_title(year, month)


async def start_calendar(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    mode: str = "single",
    title: str = "Izaberite datum:",
    min_days: int = 1,
    max_days: int = 31,
) -> None:
    if not context.user_data:
        return
    token = secrets.token_hex(4)
    today = date.today()
    state = {
        "mode": mode,
        "title": title,
        "min_days": min_days,
        "max_days": max_days,
        "year": today.year,
        "month": today.month,
        "selected": [],
        "user_id": update.effective_user.id if update.effective_user else None,
    }
    context.user_data["calendar"] = {token: state}
    context.user_data["calendar_token"] = token

    rows, _ = _build_month_view(today.year, today.month, set())
    rows = [_replace_token(r, token) for r in rows]
    from src.bot.child.ui_labels import BUTTON_LABELS

    rows.append([InlineKeyboardButton(BUTTON_LABELS["apply"]["sr"], callback_data=f"cal:{token}:done")])
    rows.append(
        [InlineKeyboardButton(BUTTON_LABELS["cancel_action"]["sr"], callback_data=f"cal:{token}:cancel")]
    )

    reply_markup = InlineKeyboardMarkup(rows)
    if update.callback_query:
        await update.callback_query.edit_message_text(title, reply_markup=reply_markup)
    elif update.message:
        await update.message.reply_text(title, reply_markup=reply_markup)


def _replace_token(row: list[InlineKeyboardButton], token: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(b.text, callback_data=(str(b.callback_data or "")).replace("cal:T:", f"cal:{token}:"))
        for b in row
    ]


async def handle_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.callback_query:
        return False
    query = update.callback_query
    if not query.data:
        return False
    data = query.data
    if not data.startswith("cal:"):
        return False

    parts = data.split(":", 2)
    if len(parts) != 3:
        return False
    _, token, action = parts

    if not context.user_data:
        return False
    cal_state = (context.user_data.get("calendar") or {}).get(token)
    if not cal_state:
        await query.answer("Sesija kalendara je istekla.")
        return False
    user_id = update.effective_user.id if update.effective_user else None
    if cal_state["user_id"] != user_id:
        await query.answer("Nije tvoj kalendar.")
        return False

    await query.answer()

    if action == "noop":
        return False

    if action.startswith("nav:"):
        offset = int(action.split(":")[1])
        new_month = cal_state["month"] + offset
        new_year = cal_state["year"]
        if new_month < 1:
            new_month = 12
            new_year -= 1
        elif new_month > 12:
            new_month = 1
            new_year += 1
        cal_state["year"] = new_year
        cal_state["month"] = new_month
        await _render_calendar(query, context, cal_state, token)
        return False

    if action.startswith("day:"):
        d = date.fromisoformat(action.split(":")[1])
        if d < date.today():
            await query.answer("Ne možete izabrati datum u prošlosti.")
            return False
        selected = cal_state["selected"]
        if d in selected:
            selected.remove(d)
        else:
            if len(selected) >= cal_state["max_days"]:
                await query.answer(f"Maksimum {cal_state['max_days']} dana.")
                return False
            selected.append(d)
        await _render_calendar(query, context, cal_state, token)
        return False

    if action == "done":
        selected = cal_state["selected"]
        if len(selected) < cal_state["min_days"]:
            await query.answer(f"Izaberite bar {cal_state['min_days']} dan(a).")
            return False
        selected.sort()
        if context.user_data:
            context.user_data["calendar"].pop(token, None)
            context.user_data["calendar_result"] = selected
        return True

    if action == "cancel":
        if context.user_data:
            context.user_data["calendar"].pop(token, None)
            context.user_data["calendar_result"] = None
        return True

    return False


async def route_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data:
        return
    await handle_calendar_callback(update, context)
    action = context.user_data.get("calendar_action")
    if action == "non_working_day":
        from src.handlers.schedule_override import _handle_calendar_pick

        await _handle_calendar_pick(update, context)
    elif action == "non_working_period":
        from src.handlers.schedule_override import _handle_period_pick

        await _handle_period_pick(update, context)
    elif action == "working_day":
        from src.handlers.schedule_override import _handle_working_day_pick

        await _handle_working_day_pick(update, context)
    elif action == "promo_period":
        from src.handlers.promotion import _pick_promo_period

        await _pick_promo_period(update, context)


async def start_view_calendar(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    title: str = "Kalendar:",
    marked: dict[date, str] | None = None,
    view_type: str = "overrides",
) -> None:
    if not context.user_data:
        return
    token = secrets.token_hex(4)
    today = date.today()
    state = {
        "title": title,
        "marked": marked or {},
        "year": today.year,
        "month": today.month,
        "user_id": update.effective_user.id if update.effective_user else None,
        "view_type": view_type,
    }
    context.user_data["calview"] = {token: state}
    context.user_data["calview_token"] = token
    await _render_view_calendar(update, context, state, token)


def _replace_view_token(row: list[InlineKeyboardButton], token: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(
            b.text, callback_data=(str(b.callback_data or "")).replace("cal:T:", f"calv:{token}:")
        )
        for b in row
    ]


from telegram import CallbackQuery, Message

async def _render_view_calendar(update: Update | CallbackQuery, context, state, token, use_edit: bool = False) -> None:
    rows, _ = _build_month_view(
        state["year"], state["month"], set(), marks=state["marked"]
    )
    rows = [_replace_view_token(r, token) for r in rows]
    from src.bot.child.ui_labels import BUTTON_LABELS

    rows.append(
        [
            InlineKeyboardButton(
                BUTTON_LABELS["text_list"]["sr"], callback_data=f"calv:{token}:text"
            ),
            InlineKeyboardButton(
                BUTTON_LABELS["close"]["sr"], callback_data=f"calv:{token}:close"
            ),
        ]
    )
    if state.get("view_type") == "appointments":
        legend = "🔴 = potvrđeni\n🟢 = završeni"
    else:
        legend = "🔴 = neradni dan\n🟢 = radni dan"
    text = f"{state['title']}\n\n{legend}"
    if use_edit:
        if hasattr(update, 'callback_query') and update.callback_query and update.callback_query.message:
            msg = update.callback_query.message
            if isinstance(msg, Message):
                await msg.edit_text(text, reply_markup=InlineKeyboardMarkup(rows))
        elif hasattr(update, 'message') and update.message:
            msg = update.message
            if isinstance(msg, Message):
                await msg.edit_text(text, reply_markup=InlineKeyboardMarkup(rows))
    elif getattr(update, "message", None) is None:
        if hasattr(update, 'callback_query') and update.callback_query and update.callback_query.message:
            msg = update.callback_query.message
            if isinstance(msg, Message):
                await msg.edit_text(text, reply_markup=InlineKeyboardMarkup(rows))
    elif update.message:
        msg = update.message
        if isinstance(msg, Message):
            await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(rows))


async def handle_view_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.callback_query:
        return False
    query = update.callback_query
    if not query.data:
        return False
    data = query.data
    if not data.startswith("calv:"):
        return False

    parts = data.split(":", 2)
    if len(parts) != 3:
        return False
    _, token, action = parts

    if not context.user_data:
        return False
    cal_view = (context.user_data.get("calview") or {}).get(token)
    if not cal_view:
        await query.answer("Sesija pregleda je istekla.")
        return False
    user_id = update.effective_user.id if update.effective_user else None
    if cal_view["user_id"] != user_id:
        await query.answer("Nije tvoj pregled.")
        return False

    await query.answer()

    if action.startswith("nav:"):
        offset = int(action.split(":")[1])
        new_month = cal_view["month"] + offset
        new_year = cal_view["year"]
        if new_month < 1:
            new_month = 12
            new_year -= 1
        elif new_month > 12:
            new_month = 1
            new_year += 1
        cal_view["year"] = new_year
        cal_view["month"] = new_month
        await _render_view_calendar(query, context, cal_view, token, use_edit=True)
        return False

    if action == "back":
        await _render_view_calendar(query, context, cal_view, token, use_edit=True)
        return False

    if action.startswith("day:"):
        if context.user_data:
            context.user_data["calview_day"] = action.split(":", 1)[1]
        return True

    if action == "text":
        if context.user_data:
            context.user_data["calview_text"] = True
        return True

    if action == "close":
        if context.user_data:
            context.user_data["calview"].pop(token, None)
        if query.message:
            msg = query.message
            if isinstance(msg, Message):
                await msg.edit_text("Zatvoreno.")
        return False

    return False


async def route_view_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data:
        return
    await handle_view_calendar_callback(update, context)
    day = context.user_data.pop("calview_day", None)
    show_text = context.user_data.pop("calview_text", None)
    token = context.user_data.get("calview_token", "")
    cal_view = (context.user_data.get("calview") or {}).get(token) or {}
    view_type = cal_view.get("view_type", "overrides")
    if day is not None:
        if view_type == "appointments":
            from src.handlers.appointment_calendar import handle_appointment_day_detail

            await handle_appointment_day_detail(update, context, day)
        else:
            from src.handlers.schedule_overrides import _handle_override_detail

            await _handle_override_detail(update, context, day)
    elif show_text:
        if view_type == "appointments":
            from src.handlers.appointment_calendar import start_appointment_calendar

            await start_appointment_calendar(update, context)
        else:
            from src.handlers.schedule_overrides import _handle_override_text_list

            await _handle_override_text_list(update, context)


async def _render_calendar(query, context, cal_state, token) -> None:
    expanded = _expanded_selected(cal_state)
    rows, _ = _build_month_view(
        cal_state["year"], cal_state["month"], expanded
    )
    rows = [_replace_token(r, token) for r in rows]
    from src.bot.child.ui_labels import BUTTON_LABELS

    count = len(expanded)
    footer = f"{BUTTON_LABELS['apply']['sr']} ({count})"
    rows.append([InlineKeyboardButton(footer, callback_data=f"cal:{token}:done")])
    rows.append(
        [InlineKeyboardButton(BUTTON_LABELS["cancel_action"]["sr"], callback_data=f"cal:{token}:cancel")]
    )
    await query.edit_message_text(
        f"{cal_state['title']}\n\nIzabrano: {count} dan(a)",
        reply_markup=InlineKeyboardMarkup(rows),
    )
