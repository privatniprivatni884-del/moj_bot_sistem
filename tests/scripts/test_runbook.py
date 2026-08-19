from __future__ import annotations

from pathlib import Path

RB = Path("docs/ops/runbook.md")


def test_runbook_exists():
    assert RB.exists()


def test_runbook_has_key_sections():
    text = RB.read_text()
    for section in (
        "# Operativni prirucnik",
        "Arhitektura",
        "Deploy",
        "Novi bot",
        "Restore",
        "Backup",
        "Troubleshooting",
        "Disaster recovery",
    ):
        assert section.lower() in text.lower(), f"Fali sekcija: {section}"
