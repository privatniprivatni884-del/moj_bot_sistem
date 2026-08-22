from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.godfather import SystemReport

CSV_LIMIT = 1000
COLUMNS = [
    "report_date",
    "father_id",
    "total_bots",
    "active_bots",
    "total_appointments",
    "total_revenue",
    "total_clients",
]


def build_reports_csv(reports: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(COLUMNS)
    for r in reports:
        writer.writerow([r.get(col, "") for col in COLUMNS])
    return "\ufeff" + buf.getvalue()


async def send_reports_csv(update, db_cfg, days: int) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport)
            .where(SystemReport.report_date >= cutoff)
            .order_by(SystemReport.report_date.desc())
            .limit(CSV_LIMIT)
        )
        reports = result.scalars().all()

    items = [
        {
            "report_date": str(r.report_date),
            "father_id": r.father_id,
            "total_bots": r.total_bots,
            "active_bots": r.active_bots,
            "total_appointments": r.total_appointments,
            "total_revenue": r.total_revenue,
            "total_clients": r.total_clients,
        }
        for r in reports
    ]
    content = build_reports_csv(items).encode("utf-8")
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    filename = f"reports_{days}d_{today}.csv"

    message = update.callback_query.message if update.callback_query else update.message
    await message.reply_document(document=content, filename=filename)
