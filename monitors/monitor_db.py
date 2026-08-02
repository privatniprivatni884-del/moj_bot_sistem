#!/usr/bin/env python3
"""Monitor 3: periodically query DB for key metrics."""
import asyncio, os, sys
from datetime import datetime

sys.path.insert(0, os.path.expanduser("~/ai-workspace/development/moj_bot_sistem"))

# Load .env for DB password
dotenv = os.path.expanduser("~/ai-workspace/development/moj_bot_sistem/.env")
if os.path.exists(dotenv):
    with open(dotenv) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)

from src.config import load_config
from src.database import get_engine, init_schema
from sqlalchemy import text

LOGFILE = os.path.expanduser("~/ai-workspace/development/moj_bot_sistem/monitors/report_db.log")
INTERVAL = 30  # seconds

async def main():
    with open(LOGFILE, "w") as f:
        f.write(f"=== DB MONITOR STARTED {datetime.now()} ===\n")

    cfg = load_config("frizer-e276ed25")
    engine = get_engine(cfg.database)
    schema = cfg.database.db_schema

    while True:
        try:
            ts = datetime.now().strftime("%H:%M:%S")
            async with engine.connect() as conn:
                await conn.execute(text(f"SET search_path TO {schema}"))
                await conn.commit()
                # Owner count
                r = await conn.execute(text("SELECT COUNT(*) FROM owners"))
                owner_count = r.scalar()
                # Service count
                r = await conn.execute(text("SELECT COUNT(*) FROM services"))
                service_count = r.scalar()
                # Appointment count (total and today)
                r = await conn.execute(text("SELECT COUNT(*) FROM appointments"))
                appt_total = r.scalar()
                r = await conn.execute(text("SELECT COUNT(*) FROM appointments WHERE appointment_date = CURRENT_DATE"))
                appt_today = r.scalar()
                # Employee count
                r = await conn.execute(text("SELECT COUNT(*) FROM employees"))
                emp_count = r.scalar()
                # Knowledge base count
                r = await conn.execute(text("SELECT COUNT(*) FROM knowledge_base"))
                kb_count = r.scalar()

            line = (f"[{ts}] owners={owner_count} services={service_count} "
                    f"appts={appt_total}(today={appt_today}) emps={emp_count} kb={kb_count}")
            with open(LOGFILE, "a") as f:
                f.write(line + "\n")
        except Exception as e:
            with open(LOGFILE, "a") as f:
                f.write(f"[{datetime.now().strftime('%H:%M:%S')}] DB ERROR: {e}\n")
        await asyncio.sleep(INTERVAL)

if __name__ == "__main__":
    asyncio.run(main())
