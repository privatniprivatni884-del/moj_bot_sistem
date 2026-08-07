"""Currency conversion and price formatting.

Prices are stored in the bot's base currency and displayed (and entered by
the owner) in a configurable display currency. A live rate is used when
available, falling back to the fixed ``currency_rate`` from config.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING
from urllib.request import Request, urlopen

if TYPE_CHECKING:
    from src.config import Config

logger = logging.getLogger(__name__)

CURRENCY_SYMBOLS = {
    "EUR": "€",
    "USD": "$",
    "GBP": "£",
    "CHF": "CHF",
    "RSD": "RSD",
    "BAM": "KM",
    "TRY": "₺",
    "PLN": "zł",
}

_RATE_TTL = 6 * 3600
_RATE_CACHE: dict[tuple[str, str], tuple[float, float]] = {}
_LIVE_URL = "https://open.er-api.com/v6/latest/{base}"


def _normalize(currency: str | None, default: str) -> str:
    value = (currency or default).strip().upper()
    return value or default


async def get_conversion_rate(
    base: str, display: str, fixed_rate: float | None = None
) -> float:
    """Return how many display units equal one base unit."""
    base = _normalize(base, "EUR")
    display = _normalize(display, "EUR")
    if base == display:
        return 1.0
    key = (base, display)
    now = time.time()
    cached = _RATE_CACHE.get(key)
    if cached and now - cached[1] < _RATE_TTL:
        return cached[0]
    rate = await _fetch_live_rate(base, display)
    if rate is None:
        rate = fixed_rate if fixed_rate and fixed_rate > 0 else 1.0
    _RATE_CACHE[key] = (rate, now)
    return rate


def _fetch_live_rate_sync(base: str, display: str) -> float | None:
    try:
        req = Request(_LIVE_URL.format(base=base), headers={"User-Agent": "moj-bot-sistem"})
        with urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rates = data.get("rates") or {}
        rate = rates.get(display)
        return float(rate) if rate else None
    except Exception as e:
        logger.warning("Live currency rate failed (%s -> %s): %s", base, display, e)
        return None


async def _fetch_live_rate(base: str, display: str) -> float | None:
    return await asyncio.to_thread(_fetch_live_rate_sync, base, display)


def _format_number(value: float, language: str) -> str:
    sr = language.lower().startswith("sr")
    if abs(value - round(value)) < 0.005:
        s = f"{round(value):,}"
        if sr:
            s = s.replace(",", ".")
    else:
        s = f"{value:,.2f}"
        if sr:
            s = s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return s


async def convert_from_base(amount: float, cfg: Config) -> float:
    rate = await get_conversion_rate(
        cfg.bot.base_currency, cfg.bot.display_currency, cfg.bot.currency_rate
    )
    return amount * rate


async def convert_to_base(amount: float, cfg: Config) -> float:
    """Convert an amount given in display currency into the base currency."""
    rate = await get_conversion_rate(
        cfg.bot.base_currency, cfg.bot.display_currency, cfg.bot.currency_rate
    )
    if not rate or rate <= 0:
        return amount
    return amount / rate


async def format_price(amount: float, cfg: Config) -> str:
    """Format a base-currency amount into the configured display currency."""
    converted = await convert_from_base(amount, cfg)
    symbol = CURRENCY_SYMBOLS.get(
        cfg.bot.display_currency.upper(), cfg.bot.display_currency.upper()
    )
    return f"{_format_number(converted, cfg.bot.language)} {symbol}"
