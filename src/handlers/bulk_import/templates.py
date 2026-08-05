from __future__ import annotations

import csv
import io
import json

from telegram.ext import ContextTypes


def build_promotion_template_csv() -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "start_date", "end_date", "discount_type", "discount_value", "services"])
    writer.writerow(["PRIMER Letnja akcija", "01.08.2026", "31.08.2026", "procenat", "10", "Šišanje,Farbanje"])
    return output.getvalue()


def build_service_template_csv() -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "duration_minutes", "price"])
    writer.writerow(["PRIMER Šišanje", "30", "15"])
    return output.getvalue()


async def _send_template_csv(message, context: ContextTypes.DEFAULT_TYPE, import_type: str = "employees") -> None:
    if import_type == "promotions":
        content = build_promotion_template_csv()
        fname = "template_promotions.csv"
        caption = "Popunite ovaj template i posaljite nazad. PRVI red je primer — zameni ga svojim podacima."
    elif import_type == "services":
        content = build_service_template_csv()
        fname = "template_services.csv"
        caption = "Popunite ovaj template i posaljite nazad. PRVI red je primer — zameni ga svojim podacima."
    else:
        csv_content = io.StringIO()
        writer = csv.writer(csv_content)
        writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
        writer.writerow(["Marko", "", "", "0", "09:00", "17:00", "sisanje"])
        writer.writerow(["Marko", "", "", "1", "09:00", "17:00", "sisanje,farbanje"])
        writer.writerow(["Jelena", "123456789", "", "2", "10:00", "18:00", "sisanje"])
        content = csv_content.getvalue()
        fname = "template_import.csv"
        caption = "Popunite ovaj template i posaljite nazad."
    await message.reply_document(
        document=io.BytesIO(content.encode("utf-8")),
        filename=fname,
        caption=caption,
    )


async def _send_template_json(message, context: ContextTypes.DEFAULT_TYPE) -> None:
    template = [
        {
            "name": "Marko",
            "telegram_id": None,
            "phone": "",
            "services": ["sisanje", "farbanje"],
            "schedule": [
                {"day": 0, "start_time": "09:00", "end_time": "17:00"},
                {"day": 1, "start_time": "09:00", "end_time": "17:00"},
            ],
        },
        {
            "name": "Jelena",
            "telegram_id": 123456789,
            "phone": "",
            "services": ["sisanje"],
            "schedule": [
                {"day": 2, "start_time": "10:00", "end_time": "18:00"},
            ],
        },
    ]
    await message.reply_document(
        document=io.BytesIO(json.dumps(template, indent=2, ensure_ascii=False).encode("utf-8")),
        filename="template_import.json",
        caption="Popunite ovaj template i posaljite nazad.",
    )
