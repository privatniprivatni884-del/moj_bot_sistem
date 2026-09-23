"""Quality gates for proactive KB answers."""

from __future__ import annotations

import re
from enum import Enum

from src.father.selfimprove.normalize import _DIACRITICS_MAP
from src.father.selfimprove.proactive_kb_support import (
    _get_completeness_min_words,
    _get_consistency_threshold,
    _get_intent_alignment_threshold,
    _get_max_words,
    _get_min_words,
    _normalize_question_tokenized,
    _quality_gates_enabled,
)


class QualityGateResult(str, Enum):
    PASS = "PASS"
    PARTIAL = "PARTIAL"
    FAIL = "FAIL"


def _count_words(text: str) -> int:
    if not text:
        return 0
    return len(text.split())


def _has_ne_znam(text: str) -> bool:
    if not text:
        return False
    normalized = text.lower().translate(_DIACRITICS_MAP)
    return "ne znam" in normalized or "nez nam" in normalized


def completeness_gate(answer_text: str, intent: str, kb_entries: list | None = None) -> str:
    if not _quality_gates_enabled():
        return QualityGateResult.PASS

    if not answer_text:
        return QualityGateResult.FAIL

    if _has_ne_znam(answer_text):
        return QualityGateResult.FAIL

    word_count = _count_words(answer_text)
    min_words = _get_completeness_min_words()

    if word_count >= min_words:
        return QualityGateResult.PASS
    elif word_count >= min_words // 2:
        return QualityGateResult.PARTIAL
    return QualityGateResult.FAIL


def consistency_gate(answer_text: str, intent: str, kb_entries: list | None = None) -> str:
    if not _quality_gates_enabled():
        return QualityGateResult.PASS

    if not answer_text:
        return QualityGateResult.FAIL

    if not kb_entries:
        return QualityGateResult.PARTIAL

    answer_tokens = _normalize_question_tokenized(answer_text)
    if not answer_tokens:
        return QualityGateResult.FAIL

    threshold = _get_consistency_threshold()
    max_overlap = 0.0

    for kb in kb_entries:
        kb_answer = getattr(kb, "answer", None) or ""
        kb_tokens = _normalize_question_tokenized(kb_answer)
        if not kb_tokens:
            continue
        overlap = len(answer_tokens & kb_tokens) / max(len(answer_tokens), len(kb_tokens), 1)
        max_overlap = max(max_overlap, overlap)

    if max_overlap >= threshold:
        return QualityGateResult.PASS
    elif max_overlap >= threshold * 0.7:
        return QualityGateResult.PARTIAL
    return QualityGateResult.FAIL


def length_structure_gate(answer_text: str, intent: str) -> str:
    if not _quality_gates_enabled():
        return QualityGateResult.PASS

    if not answer_text:
        return QualityGateResult.FAIL

    word_count = _count_words(answer_text)
    min_words = _get_min_words()
    max_words = _get_max_words()

    if word_count < min_words:
        return QualityGateResult.FAIL
    if word_count > max_words:
        return QualityGateResult.FAIL

    has_price = bool(re.search(r"\d+\s*(RSD|rsd|eur|EUR|€)", answer_text))
    has_duration = bool(re.search(r"\d+\s*(min|minuta|minute|h|sat|sati)", answer_text, re.IGNORECASE))
    has_location = bool(re.search(r"(adresa|lokacija|ulica|broj|grad)", answer_text, re.IGNORECASE))

    if intent == "price" and not (has_price or has_duration):
        return QualityGateResult.PARTIAL
    if intent == "location" and not has_location:
        return QualityGateResult.PARTIAL
    if intent == "schedule" and not (has_duration or re.search(r"\d{1,2}:\d{2}", answer_text)):
        return QualityGateResult.PARTIAL

    return QualityGateResult.PASS


def intent_alignment_gate(answer_text: str, intent: str) -> str:
    if not _quality_gates_enabled():
        return QualityGateResult.PASS

    if not answer_text:
        return QualityGateResult.FAIL

    threshold = _get_intent_alignment_threshold()

    intent_keywords = {
        "price": {"cena", "kosta", "košta", "cenu", "cene", "plati", "plaćanje", "novac", "rsd", "eur", "€", "iznos"},
        "location": {"adresa", "lokacija", "ulica", "broj", "grad", "nalazi", "gde", "gdje", "poslovnica", "salon"},
        "schedule": {"radno", "vreme", "otvoren", "zatvoren", "ponedeljak", "utorak", "sreda", "četvrtak", "petak", "subota", "nedelja", "raspored", "termin", "sat", "sati", "min", "minuta"},
    }

    keywords = intent_keywords.get(intent, set())
    if not keywords:
        return QualityGateResult.PARTIAL

    answer_tokens = _normalize_question_tokenized(answer_text)
    if not answer_tokens:
        return QualityGateResult.FAIL

    matches = len(answer_tokens & keywords)
    score = matches / max(len(keywords), 1)

    if score >= threshold:
        return QualityGateResult.PASS
    elif score >= threshold * 0.6:
        return QualityGateResult.PARTIAL
    return QualityGateResult.FAIL


def run_quality_gates(answer_text: str, intent: str, kb_entries: list | None = None) -> dict[str, str]:
    if not _quality_gates_enabled():
        return {
            "completeness": QualityGateResult.PASS,
            "consistency": QualityGateResult.PASS,
            "length_structure": QualityGateResult.PASS,
            "intent_alignment": QualityGateResult.PASS,
            "overall": QualityGateResult.PASS,
        }

    completeness = completeness_gate(answer_text, intent, kb_entries)
    consistency = consistency_gate(answer_text, intent, kb_entries)
    length_structure = length_structure_gate(answer_text, intent)
    intent_alignment = intent_alignment_gate(answer_text, intent)

    gate_results = [completeness, consistency, length_structure, intent_alignment]

    if all(g == QualityGateResult.PASS for g in gate_results):
        overall = QualityGateResult.PASS
    elif any(g == QualityGateResult.FAIL for g in gate_results):
        overall = QualityGateResult.FAIL
    else:
        overall = QualityGateResult.PARTIAL

    return {
        "completeness": completeness,
        "consistency": consistency,
        "length_structure": length_structure,
        "intent_alignment": intent_alignment,
        "overall": overall,
    }


__all__ = [
    "QualityGateResult",
    "run_quality_gates",
    "completeness_gate",
    "consistency_gate",
    "length_structure_gate",
    "intent_alignment_gate",
]
