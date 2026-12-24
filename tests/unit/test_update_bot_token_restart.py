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
