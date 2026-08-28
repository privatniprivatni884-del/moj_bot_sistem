from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from src.father.groq_client import chat_completion

logger = logging.getLogger(__name__)

_SERVICE_RE = re.compile(
    r"koliko (?:ko\u0161ta|kosta|kostaju) (\w+)(?:\??\s+(\d+)\s*(?:rsd|dinara|din)?\s*(\d+)\s*min|\?*$)",
    re.IGNORECASE,
)
_LOCATION_RE = re.compile(r"gde (?:se nalazite|se nalazi|ste locirani|ste)(?: na adresi)?\s*:?\s*(.*)", re.IGNORECASE)
_SCHEDULE_RE = re.compile(r"radno vreme|kad(?:a)? (?:radite|ste otvoreni)", re.IGNORECASE)


def _is_int(value) -> bool:
    try:
        return float(value) > 0 and float(value).is_integer()
    except (TypeError, ValueError):
        return False


@dataclass
class GapProposal:
    gap_type: str
    summary: str
    suggestion: dict
    matched: bool = True


def _matches_context(text: str, business_context: str) -> bool:
    """Vraća True ako se text pominje u kontekstu (podatak već postoji)."""
    lowered = text.lower()
    for token in re.findall(r"\b\w+\b", lowered):
        if len(token) >= 3 and token in business_context.lower():
            return True
    return False


async def detect_gap(bot_id: str, text: str, business_context: str) -> GapProposal | None:
    # Heuristika: service po ceni
    m = _SERVICE_RE.search(text)
    if m:
        name = m.group(1).strip()
        if _matches_context(name, business_context):
            return None
        suggestion: dict = {"name": name}
        # Optional price / duration parsed from the question text ONLY (never fabricated)
        if m.group(2) and _is_int(m.group(2)):
            suggestion["price"] = int(float(m.group(2)))
        if m.group(3) and _is_int(m.group(3)):
            suggestion["duration_minutes"] = int(float(m.group(3)))
        return GapProposal(
            gap_type="service",
            summary=f'klijent pita koliko ko\u0161ta "{name}"',
            suggestion=suggestion,
        )

    loc_m = _LOCATION_RE.search(text)
    if loc_m:
        if "lokacija" not in business_context.lower() and "adres" not in business_context.lower():
            address = (loc_m.group(1) or "").rstrip("?").strip() or None
            return GapProposal(
                gap_type="location",
                summary="klijent pita gde se nalazite, a lokacija nije definisana",
                suggestion={"name": "Lokacija", "address": address},
            )
        return None

    if _SCHEDULE_RE.search(text):
        if "radno vreme" not in business_context.lower():
            return GapProposal(
                gap_type="schedule_override",
                summary="klijent pita za radno vreme, a ono nije definisano",
                suggestion={"day": None},
            )
        return None

    # LLM fallback
    try:
        system_prompt = (
            "Ti si asistent koji analizira pitanja klijenata Telegram bota.\n"
            "Kada klijent pita ne\u0161to \u0161to bot ne zna, a podatak ima smisla dodati, "
            "vrati JSON: {\"gap_type\": \"service\"|\"location\"|\"schedule_override\"|\"kb_answer\", "
            "\"summary\": \"opis\", \"suggestion\": {polja za dodavanje}}.\n"
            "Ako pitanje nije praznina (ve\u0107 postoji, ili van domena), vrati null.\n"
            f"Kontekst bota:\n{business_context}"
        )
        raw = await chat_completion(system_prompt, f'Pitanje klijenta: "{text}"', temperature=0.1)
        if not raw or raw.strip().lower() == "null":
            return None
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("gap_type"):
            return None
        return GapProposal(
            gap_type=data["gap_type"],
            summary=data.get("summary", ""),
            suggestion=data.get("suggestion", {}),
        )
    except Exception:
        logger.exception("detect_gap LLM failed (bot_id=%s)", bot_id)
        return None
