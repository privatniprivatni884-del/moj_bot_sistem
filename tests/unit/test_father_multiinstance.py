"""F6-8: father radi sa proizvoljnim father_id/port/schema."""
from __future__ import annotations

from unittest.mock import patch

import pytest


def test_create_app_defaults_unchanged():
    from src.bot.father import create_app

    app = create_app()
    assert app["father_id"] == "father1"
    assert app["schema"] == "father"


def test_create_app_custom_instance():
    from src.bot.father import create_app

    app = create_app("father2", 8011, "father2")
    assert app["father_id"] == "father2"
    assert app["port"] == 8011
    assert app["schema"] == "father2"
    db_cfg = app.get("_db_probe") or _probe_cfg(app)
    assert db_cfg.db_schema == "father2"


def _probe_cfg(app):
    """db_cfg se setuje tek u startup hooku — ovde čitamo ono što je
    create_app stavio u app pre startupa (app['_pending_db_cfg'])."""
    return app["_pending_db_cfg"]


def test_main_parses_cli_args():
    from src.bot.father import main

    with (
        patch("src.bot.father.create_app") as mk,
        patch("src.bot.father.web.run_app") as run,
    ):
        main(["--father-id", "father9", "--port", "8055", "--schema", "father9"])
    mk.assert_called_once_with("father9", 8055, "father9")
    run.assert_called_once()
    assert run.call_args.kwargs["port"] == 8055


def test_rebind_schema_mutates_tables():
    from src.models.father import utils as fm

    try:
        fm.rebind_father_schema("father2")
        assert fm.Base.metadata.tables["father.bot_registry"].schema == "father2"
        assert fm.FATHER_SCHEMA == "father"  # konstanta netaknuta
    finally:
        for t in fm.Base.metadata.tables.values():
            if t.schema == "father2":
                t.schema = "father"
        fm._bound_schema = fm.FATHER_SCHEMA


def test_rebind_idempotent_and_guard():
    from src.models.father import utils as fm

    assert fm.rebind_father_schema("father") == "father"  # no-op na istoj šemi
    try:
        assert fm.rebind_father_schema("father3") == "father3"  # legitimna promena
        assert fm.rebind_father_schema("father") == "father"  # i povratak
        fm.rebind_father_schema("father3")
        # simulacija spoljašnje nekonzistencije: jedna tabela mutirana ručno
        next(iter(fm._father_tables)).schema = "hak"
        with pytest.raises(ValueError):
            fm.rebind_father_schema("father")
    finally:
        for t in fm._father_tables:
            if t.schema in ("father3", "hak"):
                t.schema = "father"
        fm._father_tables = []
        fm._bound_schema = fm.FATHER_SCHEMA


def test_rebind_invalid_name():
    from src.models.father import utils as fm

    with pytest.raises(ValueError):
        fm.rebind_father_schema("1bad;")
