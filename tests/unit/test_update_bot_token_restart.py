"""update_bot_token --restart: systemd detekcija + ručni postupak (F1.4, GR-9).

Na ovoj mašini nema systemd-a (WSL/Fedora container) — systemctl grana je mrtva;
skripta mora ispisati ručni nohup postupak umesto da tiho pukne.
"""

import subprocess


def test_restart_without_systemd_prints_manual(monkeypatch, capsys):
    """systemctl vraća != 0 -> ispis 'ručni postupak' sa nohup komandom, bez izuzetka."""
    from scripts import update_bot_token as ubt

    def _fake_run(*a, **k):
        return subprocess.CompletedProcess(
            args=a[0] if a else [], returncode=1, stdout="", stderr="no systemd"
        )

    monkeypatch.setattr(ubt.subprocess, "run", _fake_run)

    ubt._handle_restart("tst-frizer")

    out = capsys.readouterr().out
    # F3.3 brief: izlaz sadrži "ručni postupak"/nohup komandu
    assert "Ručni postupak" in out
    assert "nohup" in out
    assert "tst-frizer" in out


def test_main_restart_path_clean_exit_without_systemd(monkeypatch, capsys):
    """F3.3/GR-9 dopuna: main() sa --restart na mašini bez systemd-a →
    DB update (mockovan) + ispis ručnog postupka + implicit exit 0 (bez izuzetka).
    Ruling (ledger): skript side je bio KOMPLETAN od F1.4 (detekcija+hint+exit 0
    verified against brief) — task 15 isporučuje runbook sekciju + test dopune.
    """
    from scripts import update_bot_token as ubt

    async def _fake_db_update(*a, **k):
        return None

    def _fake_run(*a, **k):
        return subprocess.CompletedProcess(
            args=a[0] if a else [], returncode=1, stdout="", stderr="no systemd"
        )

    monkeypatch.setattr(ubt, "update_token_in_db", _fake_db_update)
    monkeypatch.setattr(ubt.subprocess, "run", _fake_run)
    monkeypatch.setattr(
        "sys.argv", ["update_bot_token", "tst-frizer", "12345:TOKEN", "--restart"]
    )

    ubt.main()  # ne sme da baci; implicit exit 0

    out = capsys.readouterr().out
    assert "Token ažuriran u DB" in out
    assert "Ručni postupak" in out
    assert "nohup" in out


def test_main_does_not_write_toml_even_if_exists(tmp_path, monkeypatch, capsys):
    """F3.5/A7/G2 fix-pass (spec review (c1)): update_bot_token is DB-only —
    transition grana u toml UKLONJENA; <bot_id>.toml ostaje NEDIRNUT i kad
    postoji (runbook tvrdi "ukida je F3.5" — kod je sad uhvatio tu tvrdnju)."""
    from scripts import update_bot_token as ubt

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    toml_path = cfg_dir / "tst-frizer.toml"
    toml_path.write_text('[bot]\ntoken_encrypted = "stari"\nowner_id = 1\n')
    # infra config.toml — load_config("config") u main() mora naći DB vezu
    (cfg_dir / "config.toml").write_text(
        '[database]\nhost = "127.0.0.1"\nport = 5432\n'
        'user = "bot"\npassword = ""\ndatabase = "db"\n'
    )
    monkeypatch.chdir(tmp_path)

    async def _fake_db_update(*a, **k):
        return None

    monkeypatch.setattr(ubt, "update_token_in_db", _fake_db_update)
    monkeypatch.setattr(
        "sys.argv", ["update_bot_token", "tst-frizer", "12345:TOKEN"]
    )
    ubt.main()

    out = capsys.readouterr().out
    assert "Token ažuriran u DB" in out
    content = toml_path.read_text()
    assert 'token_encrypted = "stari"' in content, (
        "A7/G2: runtime pisanje u toml — transition grana nije uklonjena"
    )
