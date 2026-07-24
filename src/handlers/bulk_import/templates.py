from __future__ import annotations

import csv
import io
import json

from telegram.ext import ContextTypes


async def _send_template_csv(message, context: ContextTypes.DEFAULT_TYPE) -> None:
    csv_content = io.StringIO()
    writer = csv.writer(csv_content)
    writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
    writer.writerow(["Marko", "", "", "0", "09:00", "17:00", "sisanje"])
    writer.writerow(["Marko", "", "", "1", "09:00", "17:00", "sisanje,farbanje"])
    writer.writerow(["Jelena", "123456789", "", "2", "10:00", "18:00", "sisanje"])
    await message.reply_document(
        document=io.BytesIO(csv_content.getvalue().encode("utf-8")),
        filename="template_import.csv",
        caption="Popunite ovaj template i posaljite nazad.",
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
