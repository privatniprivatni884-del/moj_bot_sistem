# tests/unit/test_quality_gates.py
"""Tests for quality gates module."""

import os

from src.father.selfimprove.quality_gates import (
    QualityGateResult,
    run_quality_gates,
    completeness_gate,
    consistency_gate,
    length_structure_gate,
    intent_alignment_gate,
)


def test_completeness_gate_passes():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_COMPLETENESS_MIN_WORDS"] = "5"
    result = run_quality_gates("Cena za šišanje je 1000 RSD, trajanje 30 min", intent="price")
    assert result["completeness"] == "PASS"


def test_completeness_gate_fails_on_short_answer():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_COMPLETENESS_MIN_WORDS"] = "20"
    result = run_quality_gates("Cena 1000", intent="price")
    assert result["completeness"] == "FAIL"


def test_completeness_gate_fails_on_ne_znam():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_COMPLETENESS_MIN_WORDS"] = "5"
    result = run_quality_gates("Ne znam koliko kosta", intent="price")
    assert result["completeness"] == "FAIL"


def test_consistency_gate_passes():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_CONSISTENCY_THRESHOLD"] = "0.5"
    # This will need KB entries to compare against, so we test the gate function directly
    # For now test with empty KB (should pass or partial)
    result = consistency_gate("Cena za šišanje je 1000 RSD", intent="price", kb_entries=[])
    assert result in ("PASS", "PARTIAL")


def test_length_structure_gate_passes():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_MIN_WORDS"] = "5"
    os.environ["PROACTIVE_KB_MAX_WORDS"] = "100"
    result = run_quality_gates("Cena za šišanje je 1000 RSD, trajanje 30 min", intent="price")
    assert result["length_structure"] == "PASS"


def test_length_structure_gate_fails_on_too_short():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_MIN_WORDS"] = "20"
    os.environ["PROACTIVE_KB_MAX_WORDS"] = "100"
    result = run_quality_gates("Cena 1000", intent="price")
    assert result["length_structure"] == "FAIL"


def test_length_structure_gate_fails_on_too_long():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_MIN_WORDS"] = "5"
    os.environ["PROACTIVE_KB_MAX_WORDS"] = "10"
    long_answer = " ".join(["rec"] * 20)
    result = run_quality_gates(long_answer, intent="price")
    assert result["length_structure"] == "FAIL"


def test_intent_alignment_gate_passes():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_INTENT_ALIGNMENT"] = "0.15"
    result = run_quality_gates("Cena za šišanje je 1000 RSD, trajanje 30 min", intent="price")
    assert result["intent_alignment"] in ("PASS", "PARTIAL")


def test_run_quality_gates_returns_all_gates():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "true"
    os.environ["PROACTIVE_KB_COMPLETENESS_MIN_WORDS"] = "5"
    os.environ["PROACTIVE_KB_CONSISTENCY_THRESHOLD"] = "0.5"
    os.environ["PROACTIVE_KB_MIN_WORDS"] = "5"
    os.environ["PROACTIVE_KB_MAX_WORDS"] = "100"
    os.environ["PROACTIVE_KB_INTENT_ALIGNMENT"] = "0.5"
    result = run_quality_gates("Cena za šišanje je 1000 RSD, trajanje 30 min", intent="price")
    assert "completeness" in result
    assert "consistency" in result
    assert "length_structure" in result
    assert "intent_alignment" in result
    assert "overall" in result
    assert all(g in ("PASS", "PARTIAL", "FAIL") for g in result.values())


def test_quality_gates_disabled_returns_pass():
    os.environ["PROACTIVE_KB_QUALITY_GATES"] = "false"
    result = run_quality_gates("Any answer", intent="price")
    assert result["completeness"] == "PASS"
    assert result["consistency"] == "PASS"
    assert result["length_structure"] == "PASS"
    assert result["intent_alignment"] == "PASS"
    assert result["overall"] == "PASS"


def test_quality_gate_result_enum():
    assert QualityGateResult.PASS == "PASS"
    assert QualityGateResult.PARTIAL == "PARTIAL"
    assert QualityGateResult.FAIL == "FAIL"