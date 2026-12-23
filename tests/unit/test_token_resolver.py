"""token_resolver unit — DB greška ne lomi fallback lanac (F1.1).

Review focus: fallback lanac (env > DB > toml) ne puca kad DB nedostupna;
resolve_token_encrypted_sync vraća None + WARNING umesto da baca izuzetak.
"""

import logging


def test_resolve_sync_db_down_returns_none(monkeypatch, caplog):
    """DB greška u fetchu -> None + WARNING log."""
    import src.services.token_resolver as tr

    async def _boom(bot_id, db_cfg):
        raise ConnectionError("db down")

    monkeypatch.setattr(tr, "fetch_token_encrypted_from_db", _boom)
    caplog.set_level(logging.WARNING)

    result = tr.resolve_token_encrypted_sync("tst-frizer")

    assert result is None
    assert any(r.levelno >= logging.WARNING for r in caplog.records)
