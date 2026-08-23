#!/usr/bin/env python3
"""Periodicni prolazak alerts monitora (jedna runda).

Ocekuje env: ALERT_TELEGRAM_TOKEN i ALERT_OWNER_ID. Pokrece se kao
systemd timer (Task 10): svaki 5 min.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.monitoring.alerts import AlertsMonitor  # noqa: E402


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mon = AlertsMonitor()
    sent = await mon.run_once()
    if sent:
        logging.info("Poslate alerte: %s", ", ".join(sent))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
