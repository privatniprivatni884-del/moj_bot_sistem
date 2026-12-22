"""migrate_tokens_to_db — plan_migration (F1.6).

Ruling (ledger Task 6): dodat 4. slučaj skip-undecryptable — godfather.toml
artefakt (62 znaka, ne-dešifrujući ni jednim ključem) dokazuje da je slučaj
realan; slijepo ubacivanje garbage-a u registry bilo bi gore od prijave.
"""

import pytest


def _write_toml(tmp_path, bot_id, token_encrypted):
    import toml

    p = tmp_path / f"{bot_id}.toml"
    p.write_text(
        toml.dumps(
            {
                "bot": {"token_encrypted": token_encrypted, "owner_id": 42},
                "log_level": "INFO",
            }
        ),
        encoding="utf-8",
    )
    return p


def test_plan_insert_when_no_db_row(tmp_path, monkeypatch):
    import src.security as sec_mod

    from scripts import migrate_tokens_to_db as mt

    # OBJECT-patch (NE string-target): root conftest clear_module_cache
    # ostavlja usirotele `src.*` atribute na `src` paketu — string-target bi
    # patchao usireli objekt, a plan_migration uvozi SVJEŽ iz sys.modules.
    monkeypatch.setattr(sec_mod, "decrypt_token", lambda v: "1:x")
    p = _write_toml(tmp_path, "tst-mig", "ciphertext-hex")

    items = mt.plan_migration([p], db_rows=[])

    assert len(items) == 1
    assert items[0].bot_id == "tst-mig"
    assert items[0].action == "insert"


def test_plan_skip_db_exists(tmp_path):
    from scripts import migrate_tokens_to_db as mt

    p = _write_toml(tmp_path, "tst-mig", "ciphertext-hex")

    items = mt.plan_migration([p], db_rows=["tst-mig"])

    assert items[0].action == "skip-db-exists"


def test_plan_skip_empty_token(tmp_path):
    from scripts import migrate_tokens_to_db as mt

    p = _write_toml(tmp_path, "tst-mig", "")

    items = mt.plan_migration([p], db_rows=[])

    assert items[0].action == "skip-empty-token"


def test_plan_skip_undecryptable(tmp_path, monkeypatch):
    from cryptography.exceptions import InvalidTag

    import src.security as sec_mod
    from scripts import migrate_tokens_to_db as mt

    def _boom(v):
        raise InvalidTag

    # OBJECT-patch — razlog u test_plan_insert (conftest usireli atribut trap);
    # u batch-runu ovaj test je ranije prolazio ZBOG POGREŠNOG RAZLOGA
    # (pravi decrypt je padao umjesto injektovanog) — sad injektovani also.
    monkeypatch.setattr(sec_mod, "decrypt_token", _boom)
    p = _write_toml(tmp_path, "tst-mig", "garbage-cipher")

    items = mt.plan_migration([p], db_rows=[])

    assert items[0].action == "skip-undecryptable"