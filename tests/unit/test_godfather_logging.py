"""Godfather logging higijena (inkident 25.12).

Root cause: `src/bot/godfather.py::main` koristio je `logging.basicConfig`
umesto kućnog `setup_logging()` → httpx INFO log-ovao je PUNI URL sa TG
tokenom (`bot<token>/getUpdates`) na svakih 10s → token u /tmp/godfather.log.
Kućni `setup_logging` (src/logging_config.py) već gasi httpx→WARNING.

Guard: source-scan (basicConfig zabranjen u godfather.py) + funkcionalna
provera (httpx level posle setup_logging).
"""

import logging
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_godfather_uses_setup_logging_not_basicconfig():
    """basicConfig u godfather.py je ZABRANJEN — vektor curenja TG tokena."""
    src = (REPO / "src/bot/godfather.py").read_text(encoding="utf-8")
    assert "setup_logging" in src, "godfather ne koristi setup_logging (kućni standard)"
    assert "logging.basicConfig" not in src, (
        "basicConfig zabranjen — curi TG token kroz httpx INFO (inkident 25.12)"
    )


def test_setup_logging_silences_httpx():
    """Funkcionalno: posle setup_logging, httpx logger je na WARNING."""
    from src.logging_config import setup_logging

    setup_logging()
    assert logging.getLogger("httpx").level == logging.WARNING
