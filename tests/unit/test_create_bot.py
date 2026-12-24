"""GR-10 (F3.4): father/godfather modovi UKLONJENI iz create_bot CLI.

Stari sadržaj fajla (F5-9) testirao je --father/--godfather arg parsing i
create_*_config funkcije — sve je uklonjeno u F3.4 (mrtav kod). Fajl je
prerađen u GR-10 regresioni branik:
- atributi uklonjenih funkcija NE postoje;
- modovi vraćaju korisnu error poruka ("koristite godfather Web UI / REST")
  umesto argparse crash-a ili (nekad) tišine;
- child mod argamenti + mutually-exclusive guard netaknuti.

Ruling (ledger): containment patchevi u mode-testovima (--insert_father_registry
create=True + src.config.load_config) drže STARI kod put contained tokom RED
faze (inače bi test dirao DB/config); u novom kodu patch-ovi se ne koriste.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

REMOVED_ATTRS = (
    "create_config",
    "create_father_config",
    "create_godfather_config",
    "_check_godfather_singleton",
    "_get_free_port",
    "_get_next_father_schema",
    "_insert_father_registry",
)


@pytest.mark.parametrize("name", REMOVED_ATTRS)
def test_removed_attributes_gone(name):
    """GR-10: mrtav kod uklonjen — atribut ne sme da postoji."""
    from scripts import create_bot as cb

    assert not hasattr(cb, name), f"GR-10: {name} treba ukloniti (mrtav kod)"


def test_father_mode_returns_helpful_error(tmp_path, monkeypatch, capsys):
    """--father → error poruka 'koristite godfather Web UI / REST', rc=1,
    bez nuspojava (stari kod put contained patchevima — vidi docstring)."""
    from scripts import create_bot as cb

    monkeypatch.chdir(tmp_path)
    with (
        patch("src.config.load_config", return_value=MagicMock()),
        patch.object(cb, "_insert_father_registry", AsyncMock(), create=True),
    ):
        rc = cb.main(["--father", "--owner-id", "1", "--token", "123:ABC"])

    err = capsys.readouterr().err
    assert rc == 1
    assert "godfather Web UI / REST" in err
    assert not (tmp_path / "config").exists(), "nuspojava: config dir kreiran"


def test_godfather_mode_returns_helpful_error(tmp_path, monkeypatch, capsys):
    """--godfather → ista error poruka, rc=1, bez nuspojava."""
    from scripts import create_bot as cb

    monkeypatch.chdir(tmp_path)
    with patch.object(cb, "_check_godfather_singleton", create=True):
        rc = cb.main(["--godfather", "--owner-id", "1", "--token", "123:ABC"])

    err = capsys.readouterr().err
    assert rc == 1
    assert "godfather Web UI / REST" in err
    assert not (tmp_path / "config").exists(), "nuspojava: config dir kreiran"


def test_mode_flags_still_mutually_exclusive():
    """--template + --father i dalje SystemExit (argparse guard sačuvan)."""
    from scripts import create_bot as cb

    with pytest.raises(SystemExit):
        cb.parse_args(
            ["--template", "frizer", "--father", "--owner-id", "1", "--token", "T"]
        )


def test_child_flags_intact():
    """Child mod argenti netaknuti (--template/--owner-id/--token/--bot-id/--start)."""
    from scripts import create_bot as cb

    args = cb.parse_args(
        [
            "--template", "frizer",
            "--owner-id", "42",
            "--token", "T",
            "--bot-id", "b1",
            "--start",
        ]
    )
    assert args.template == "frizer"
    assert args.owner_id == 42
    assert args.token == "T"
    assert args.bot_id == "b1"
    assert args.start is True
