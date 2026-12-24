"""create_bot.py thin client (F1.5) — child mod ide preko godfather REST.

Ruling (ledger Task 5): mock na seam-u `_create_bot_via_rest` umesto sirovog
aiohttp mock-a (brief-ova namera: bez pravog godfather-a; seam je čišći TDD put).
"""

import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """dotenv leak guard (ledger Task 1) + validan master key za seam."""
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("BOT_TOKEN_ENCRYPTED", raising=False)
    monkeypatch.setenv("BOT_MASTER_KEY", "a" * 64)


def _run_main(monkeypatch, argv, seam_result=None, seam_exc=None, captured=None):
    from scripts import create_bot as cb

    async def _seam(payload):
        if captured is not None:
            captured.append(payload)
        if seam_exc is not None:
            raise seam_exc
        return seam_result

    monkeypatch.setattr(cb, "_create_bot_via_rest", _seam)
    return cb.main(argv)


def test_post_payload(monkeypatch):
    """(a) telo POST-a = tačan ugovor ka /api/bot."""
    captured = []
    rc = _run_main(
        monkeypatch,
        ["--template", "frizer", "--owner-id", "42", "--token", "999:X", "--bot-id", "tst-cli"],
        seam_result=(201, {"success": True, "message": "ok"}),
        captured=captured,
    )
    assert rc == 0
    assert captured == [
        {
            "bot_id": "tst-cli",
            "token": "999:X",
            "owner_id": 42,
            "template": "frizer",
            "hosting": "client",
        }
    ]


def test_success_201_prints_message(monkeypatch, capsys):
    """(b) 201 → ispis uspeha (message iz body-ja)."""
    rc = _run_main(
        monkeypatch,
        ["--template", "frizer", "--owner-id", "42", "--token", "999:X"],
        seam_result=(201, {"success": True, "bot_id": "frizer-abc", "message": "Bot frizer-abc successfully created! Services: 3"}),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "frizer-abc" in out
    assert "Services: 3" in out


def test_connection_error_exit1(monkeypatch, capsys):
    """(c) connection error → exit 1 + 'godfather nije dostupan'."""
    rc = _run_main(
        monkeypatch,
        ["--template", "frizer", "--owner-id", "42", "--token", "999:X"],
        seam_exc=ConnectionError("down"),
    )
    assert rc == 1
    err = capsys.readouterr().err
    assert "godfather nije dostupan" in err


def test_api_error_exit1(monkeypatch, capsys):
    """(b+) ne-201/success=False → exit 1 + greška iz body-ja."""
    rc = _run_main(
        monkeypatch,
        ["--template", "frizer", "--owner-id", "0", "--token", "999:X"],
        seam_result=(400, {"success": False, "error": "owner_id mora biti > 0"}),
    )
    assert rc == 1
    err = capsys.readouterr().err
    assert "owner_id mora biti > 0" in err


def test_father_mode_deprecation_warning(monkeypatch, capsys):
    """(d) --father → DEPRECATION warning na stderr (mod i dalje radi do F3.4)."""
    from scripts import create_bot as cb

    def _stop(*a, **k):
        raise RuntimeError("STOP-HERE")

    monkeypatch.setattr(cb, "create_father_config", _stop)

    with pytest.raises(RuntimeError, match="STOP-HERE"):
        cb.main(["--father", "--owner-id", "1", "--token", "1:x:y"])

    err = capsys.readouterr().err
    assert "DEPRECATION" in err
    assert "F3.4" in err


def test_godfather_mode_deprecation_warning(capsys):
    """(d2) --godfather → DEPRECATION warning (singleton error usled posle)."""
    from scripts import create_bot as cb

    rc = cb.main(["--godfather", "--owner-id", "1", "--token", "1:x:y"])

    assert rc == 1  # singleton check: [godfather] već u config.toml
    err = capsys.readouterr().err
    assert "DEPRECATION" in err


def test_start_prints_manual_hint(monkeypatch, capsys):
    """(e) --start + thin client → ručni nohup postupak (bez auto-launch)."""
    rc = _run_main(
        monkeypatch,
        ["--template", "frizer", "--owner-id", "42", "--token", "999:X", "--bot-id", "tst-cli", "--start"],
        seam_result=(201, {"success": True, "bot_id": "tst-cli", "message": "ok"}),
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "nohup" in out
    assert "tst-cli" in out


def test_no_runtime_main_config_writes():
    """GR-3 (F3.1): create_bot NE piše u config.toml u runtime-u — ručni
    postupak za [father] api_url živi u docs/ops/runbook.md."""
    from scripts import create_bot as cb

    assert not hasattr(cb, "_update_main_config_father"), (
        "GR-3: runtime pisanje u config.toml je ukinuto (F3.1)"
    )
    assert not hasattr(cb, "_update_main_config_godfather"), (
        "GR-3: runtime pisanje u config.toml je ukinuto (F3.1)"
    )
