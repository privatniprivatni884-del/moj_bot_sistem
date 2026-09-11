"""Godfather Telegram daily KB digest delivery tests (SI-3 v2 Task 7)."""

from __future__ import annotations

from src.godfather.telegram.kb_review import _digest_text_for


def test_digest_text_for_renders_full_message():
    digest = {
        "stats": {"auto_written": 5, "review_pending": 2, "approved": 1, "rejected": 0, "failed": 0},
        "review_queue": [
            {"item_id": 1, "bot_id": "frizer-001", "question": "koliko kosta bojenje",
             "intent": "price", "confidence": 0.62, "generated_answer": "Bojenje 1200 RSD"},
        ],
    }
    text = _digest_text_for(digest)
    assert "Review Queue" in text
    assert "5" in text  # auto_written stat
    assert "frizer-001" in text


def test_digest_text_for_empty_queue():
    digest = {
        "stats": {"auto_written": 0, "review_pending": 0, "approved": 0, "rejected": 0, "failed": 0},
        "review_queue": [],
    }
    text = _digest_text_for(digest)
    assert "Dnevni pregled" in text
    assert "0" in text


def test_digest_text_for_cross_bot_items():
    digest = {
        "stats": {"auto_written": 0, "review_pending": 0, "approved": 0, "rejected": 0, "failed": 0},
        "review_queue": [],
        "cross_bot_review_queue": [
            {"bot_id": "bot-2", "question": "cross bot pitanje?", "intent": "info", "confidence": 0.7,
             "generated_answer": "odgovor", "template": "kozmeticki_salon"},
        ],
    }
    text = _digest_text_for(digest)
    assert "cross bot" in text.lower() or "kozmeticki" in text.lower() or "bot-2" in text
