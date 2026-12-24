"""GR-10 (F3.4) integration guard: father/godfather CLI modovi su UKLONJENI.

Originalni F5-9 sadržaj (E2E kreiranje father/godfather preko CLI) je
zastareo — modovi su uklonjeni u F3.4 (commit 3b15b78). Fajl je prerađen u
integration guard (stvari argparse+main): --father/--godfather → rc=1 +
korisna error poruka, bez nuspojava. Unit nivo: tests/unit/test_create_bot.py.

Fix-pass (F3 final review, finding (a2)): stari test je patch-ovao uklonjen
`_insert_father_registry` (AttributeError) i asertirao uklonjene tokove —
2 failed; usklađen na novi kontrakt.
"""
from __future__ import annotations

import os

import pytest

from scripts.create_bot import main


@pytest.fixture
def temp_config_dir(tmp_path):
    """Privremeni config dir + CWD izolacija (kao original)."""
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.toml").write_text(
        'log_level = "INFO"\n\n[bot]\ntoken_encrypted = ""\nowner_id = 123\n'
    )
    original_cwd = os.getcwd()
    os.chdir(tmp_path)
    yield config_dir
    os.chdir(original_cwd)


def test_father_mode_removed_helpful_error(temp_config_dir, capsys):
    """--father → rc=1 + 'koristite godfather Web UI / REST', bez nuspojava."""
    rc = main(["--father", "--owner-id", "999999", "--token", "123:TEST"])

    assert rc == 1
    err = capsys.readouterr().err
    assert "godfather Web UI / REST" in err
    assert not (temp_config_dir / "testfather1.toml").exists()
    # config.toml netaknut (GR-3: nula runtime pisanja)
    content = (temp_config_dir / "config.toml").read_text()
    assert "api_url" not in content


def test_godfather_mode_removed_helpful_error(temp_config_dir, capsys):
    """--godfather → rc=1 + ista error poruka, bez nuspojava."""
    rc = main(["--godfather", "--owner-id", "1", "--token", "tok"])

    assert rc == 1
    err = capsys.readouterr().err
    assert "godfather Web UI / REST" in err
    assert not (temp_config_dir / "godfather.toml").exists()
