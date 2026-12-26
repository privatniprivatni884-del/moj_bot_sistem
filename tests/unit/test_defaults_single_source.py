"""F2.1 defaulti — SINGLE SOURCE guard (debt-sweep Task 8).

Četiri kopije defaulta su mogle da driftuju: BotConfig polja, Owner model
(default=/server_default=), _setup_db ALTER DEFAULT stringovi i
backfill_owner_settings.DEFAULT_SETTINGS. Posle Task 8 jedini izvor je
`src/config/defaults.py` (OWNER_SETTINGS_DEFAULTS + SETTINGS_KEYS); ovaj
test brani single-source ugovor (Review Focus #4 plana).
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_defaults_single_source():
    from src.config import BotConfig
    from src.config.defaults import OWNER_SETTINGS_DEFAULTS, SETTINGS_KEYS
    from src.models.child import Owner

    b = BotConfig()
    for k in SETTINGS_KEYS:
        assert getattr(b, k) == OWNER_SETTINGS_DEFAULTS[k], k

    # Owner: SQLAlchemy `default=`/`server_default=` se primenjuju PRI INSERT/
    # DDL-u (instance attributes su None do flush-a) — brief-ova instanca-provera
    # ne važi; ekvivalent JAČE: inspekcija same kolone (Python-side + DDL default).
    cols = Owner.__table__.columns
    for k in SETTINGS_KEYS:
        assert cols[k].default.arg == OWNER_SETTINGS_DEFAULTS[k], k
        assert cols[k].server_default.arg == str(OWNER_SETTINGS_DEFAULTS[k]), k


def test_backfill_defaults_same_source():
    from scripts.backfill_owner_settings import DEFAULT_SETTINGS, SETTINGS_KEYS
    from src.config.defaults import OWNER_SETTINGS_DEFAULTS

    assert SETTINGS_KEYS == (
        "booking_type",
        "buffer_minutes",
        "booking_horizon_days",
        "cancel_deadline_min",
        "base_currency",
        "display_currency",
    )
    assert DEFAULT_SETTINGS == OWNER_SETTINGS_DEFAULTS


def test_setup_db_alter_references_defaults():
    """_setup_db ALTER owners kolone MORAJU referirati dict (ne hardkod).

    Pozitivno: svaki od 6 ključeva referisan preko OWNER_SETTINGS_DEFAULTS.
    Negativno: stari hardkodovani coltype stringovi više ne postoje u
    source-u (drift bi se vidio kao povratak literala).
    """
    src = (REPO_ROOT / "src" / "bot" / "child" / "startup.py").read_text()
    from src.config.defaults import OWNER_SETTINGS_DEFAULTS

    for key in OWNER_SETTINGS_DEFAULTS:
        assert f"OWNER_SETTINGS_DEFAULTS['{key}']" in src or (
            f'OWNER_SETTINGS_DEFAULTS["{key}"]' in src
        ), f"ALTER za {key} ne referira defaults dict"

    stale = (
        "VARCHAR(20) DEFAULT 'fixed'",
        "INTEGER DEFAULT 0",
        "INTEGER DEFAULT 30",
        "INTEGER DEFAULT 120",
        "VARCHAR(10) DEFAULT 'RSD'",
    )
    for literal in stale:
        assert literal not in src, f"hardkodovani default i dalje u startup.py: {literal}"
