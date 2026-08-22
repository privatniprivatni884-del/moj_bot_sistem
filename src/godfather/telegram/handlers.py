from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.godfather.feature_requests import get_pending_feature_requests
from src.godfather.services import (
    get_system_report_summary,
    get_template_detail,
    get_template_list,
)
from src.godfather.telegram.auth import require_owner
from src.godfather.telegram.formatters import (
    format_analytics,
    format_dashboard,
    format_father_detail,
    format_profile,
    format_reports,
    format_template_detail,
    format_templates,
)
from src.godfather.telegram.reports_csv import send_reports_csv
from src.models.godfather import FatherRegistry, SystemReport


def _chunk_lines(text: str, limit: int = 3900) -> list[str]:
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > limit and current:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)
    return chunks or [""]


async def _send_long(update, text: str, **kwargs) -> None:
    for part in _chunk_lines(text):
        await update.message.reply_text(part, **kwargs)


async def cmd_start(update, context):
    await update.message.reply_text(
        "\U0001f916 *GODFATHER BOT*\n\n"
        "Dostupne komande:\n"
        "/dashboard \u2014 globalna statistika\n"
        "/fathers \u2014 spisak father-ova\n"
        "/father <id> \u2014 detalji father-a\n"
        "/reports [dana] [csv] \u2014 poslednji report-ovi (csv = fajl)\n"
        "/analytics [dana] \u2014 analitika\n"
        "/features \u2014 feature request-ovi\n"
        "/templates \u2014 spisak template-ova\n"
        "/template <ime> \u2014 detalji template-a\n"
        "/toggle_father <id> \u2014 menja status\n"
        "/propagiraj <template> \u2014 propagira template\n"
        "/alert \u2014 silent father-ovi"
    )


async def cmd_dashboard(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    summary = await get_system_report_summary(db_cfg, days=30)
    features = await get_pending_feature_requests(db_cfg, implemented=False)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_bots = await session.scalar(
            select(func.coalesce(func.sum(FatherRegistry.child_bot_count), 0)).where(
                FatherRegistry.is_active.is_(True)
            )
        )
    data = {
        "total_fathers": summary["total_fathers"],
        "active_fathers": summary["active_fathers"],
        "silent_fathers": summary["total_fathers"] - summary["active_fathers"],
        "total_child_bots": total_bots or 0,
        "total_appointments": summary["total_appointments"],
        "total_revenue": summary["total_revenue"],
        "pending_features": len(features),
        "last_report_time": "N/A",
        "last_report_father": "N/A",
    }
    await update.message.reply_text(format_dashboard(data), parse_mode="Markdown")


async def cmd_father(update, context):
    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /father <id>")
        return
    db_cfg = context.application.bot_data["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == context.args[0])
        )
        father = result.scalar_one_or_none()
        if not father:
            await update.message.reply_text(f"Father '{context.args[0]}' nije pronadjen.")
            return
        rpt = await session.execute(
            select(SystemReport)
            .where(SystemReport.father_id == context.args[0])
            .order_by(SystemReport.report_date.desc())
            .limit(1)
        )
        report = rpt.scalar_one_or_none()
    f = dict(
        father_id=father.father_id,
        status=father.status,
        is_active=father.is_active,
        registered_at=str(father.created_at or "N/A"),
    )
    r = None
    if report:
        r = dict(
            report_date=str(report.report_date or ""),
            child_bot_count=report.total_bots,
            total_appointments=report.total_appointments,
            total_revenue=report.total_revenue,
            total_clients=report.total_clients,
        )
    await update.message.reply_text(format_father_detail(f, r), parse_mode="Markdown")


async def cmd_reports(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]

    raw_args = list(context.args or [])
    want_csv = "csv" in raw_args
    rest = [a for a in raw_args if a != "csv"]
    try:
        days = int(rest[0]) if rest else 30
        if len(rest) > 1 or days < 0:
            raise ValueError
    except (ValueError, IndexError):
        await update.message.reply_text("Neispravan broj dana. Koristi: /reports <broj>")
        return

    if want_csv:
        await send_reports_csv(update, db_cfg, days)
        return

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport)
            .where(SystemReport.report_date >= cutoff)
            .order_by(SystemReport.report_date.desc())
            .limit(100)
        )
        reports = result.scalars().all()
    items = [
        dict(
            report_date=str(r.report_date or "N/A"),
            father_id=r.father_id,
            child_bot_count=r.total_bots,
            total_revenue=r.total_revenue,
        )
        for r in reports
    ]

    markup = None
    if len(items) > 20:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("\U0001f4c4 Preuzmi CSV", callback_data=f"rep_csv:{days}")]]
        )
    await _send_long(update, format_reports(items), parse_mode="Markdown", reply_markup=markup)


async def cb_reports_csv(update, context):
    require_owner(update, context)
    data = getattr(getattr(update, "callback_query", None), "data", "") or ""
    digits = data.removeprefix("rep_csv:")
    if not digits.isdigit():
        return
    await update.callback_query.answer()
    db_cfg = context.application.bot_data["db_cfg"]
    await send_reports_csv(update, db_cfg, int(digits))


async def cmd_analytics(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    try:
        days = int(context.args[0]) if context.args else 30
    except (ValueError, IndexError):
        await update.message.reply_text("Neispravan broj dana. Koristi: /analytics <broj>")
        return
    data = await get_system_report_summary(db_cfg, days=days)
    await update.message.reply_text(format_analytics(data), parse_mode="Markdown")


async def cmd_templates(update, context):
    require_owner(update, context)
    templates = await get_template_list()
    await update.message.reply_text(format_templates(templates), parse_mode="Markdown")


async def cmd_template(update, context):
    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /template <ime>")
        return
    data = await get_template_detail(context.args[0])
    if not data:
        await update.message.reply_text(f"Template '{context.args[0]}' nije pronadjen.")
        return
    await update.message.reply_text(format_template_detail(data), parse_mode="Markdown")


async def cmd_profil(update, context):
    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /profil <bot_id>")
        return
    bot_id = context.args[0]
    from src.services.bot_publisher import get_profile

    db_cfg = context.application.bot_data["db_cfg"]
    try:
        profile = await get_profile(bot_id, db_cfg=db_cfg)
    except Exception as e:
        await update.message.reply_text(f"Profil nije dostupan: {e}")
        return
    await update.message.reply_text(format_profile(profile, bot_id), parse_mode="Markdown")


async def cmd_alert(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.last_report_at.isnot(None),
                FatherRegistry.last_report_at < cutoff,
            )
        )
        silent = result.scalars().all()
    if not silent:
        await update.message.reply_text("\u2705 Nema silent father-ova.")
        return
    from src.godfather.telegram.formatters import format_silent_alert

    await _send_long(
        update,
        format_silent_alert(
            [
                {"father_id": f.father_id, "last_report_at": str(f.last_report_at or "-")}
                for f in silent
            ]
        ),
        parse_mode="Markdown",
    )
