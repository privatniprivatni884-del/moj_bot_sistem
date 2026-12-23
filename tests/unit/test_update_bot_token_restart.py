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
    assert "nohup" in out
    assert "tst-frizer" in out
