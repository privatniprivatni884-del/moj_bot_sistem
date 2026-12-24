"""Glasan bot_id (F2.4, GR-4): bez tihog "config" defaulta u rewired fajlovima.

Brief Task 10 testovi (a) i (c):
(a) source-scan: `.get("_bot_id", "config")` → 0 pojava u fajlovima koje
    Task 10 rewira (handlers.py, client_views.py, guidance_owner.py,
    startup.py). Ruling (ledger): scan je FILE-SCOPED — repo ima ~85 ostalih
    pojava u fajlovima van brief-a; repo-wide branik → F3 Task 18 (house-rules
    proširenje), ne ovde.
(c) sync_config_to_db SE NE poziva na startu (spy).
Test (b) — _on_startup puni DB keš — živi u tests/postgres/test_on_startup_cache.py
(prava DB; unit conftest `sm` fixture je pokvaren na sqlite — DGR-50 uzorak).
"""

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

REPO = Path(__file__).resolve().parents[2]

REWIRED_FILES = [
    "src/bot/child/handlers.py",
    "src/bot/child/client_views.py",
    "src/handlers/guidance_owner.py",
    "src/bot/child/startup.py",
]

SILENT_DEFAULT = re.compile(r'\.get\("_bot_id", "config"\)')


def test_no_silent_bot_id_default_in_rewired_files():
    offenders = []
    for rel in REWIRED_FILES:
        text = (REPO / rel).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            if SILENT_DEFAULT.search(line):
                offenders.append(f"{rel}:{lineno}")
    assert not offenders, f"Tihi bot_id default i dalje u: {offenders}"


async def test_startup_does_not_call_sync_config_to_db():
    """(c) spy: _on_startup više ne sync-uje config u DB (F2.4).

    Ruling (isti kao Task 6/10 u test_child.py): object-patchevi na
    startup_mod/_child + poziv startup_mod._on_startup — string-target
    patchevi su latentni trap kad conftest clear_module_cache osveži module.
    """
    import src.bot.child.startup as startup_mod

    app = MagicMock()
    app.bot_data = {"_bot_id": "loud-bot"}

    mock_cfg = MagicMock()
    mock_cfg.database.db_schema = "public"

    mock_sm = MagicMock()
    mock_session = AsyncMock()
    mock_sm.return_value.__aenter__.return_value = mock_session

    sync_spy = AsyncMock(return_value=None)

    with (
        patch.object(startup_mod._child, "load_config", return_value=mock_cfg),
        patch.object(startup_mod, "_setup_db", AsyncMock(return_value=mock_sm)),
        patch(
            "src.config.refresh_bot_config_cache",
            AsyncMock(return_value=None),
            create=True,
        ),
        patch.object(startup_mod._child, "sync_config_to_db", sync_spy),
        patch(
            "src.services.registry_client.register_with_father",
            AsyncMock(return_value=True),
        ),
        patch("src.services.reminders.reminder_loop", AsyncMock()),
        patch("src.services.client_history.no_show_loop", AsyncMock()),
        patch("src.services.reporter.daily_report_loop", AsyncMock()),
        patch.object(startup_mod, "questions_loop", AsyncMock()),
        patch("src.services.registry_client.event_flush_loop", AsyncMock()),
        patch("src.services.registry_client.init_event_queue"),
        patch("src.bot.child.asyncio.create_task", return_value=MagicMock()),
    ):
        await startup_mod._on_startup(app)

    sync_spy.assert_not_awaited()


async def test_on_startup_without_bot_id_exits():
    """_on_startup bez _bot_id → SystemExit (glasno, ne 'config' fallback).

    Mock-ovi su OVDE bezbednosni: stari kod sa defaultom "config" bi čitao
    pravi config.toml i dirao PRODUKCIONU bazu u _setup_db — RED mora biti
    čisto assertion-based, bez nuspojava.
    """
    import src.bot.child.startup as startup_mod

    app = MagicMock()
    app.bot_data = {}

    mock_cfg = MagicMock()
    mock_cfg.database.db_schema = "public"

    with (
        patch.object(startup_mod._child, "load_config", return_value=mock_cfg),
        patch.object(startup_mod, "_setup_db", AsyncMock()),
    ):
        with pytest.raises(SystemExit):
            await startup_mod._on_startup(app)


def _startup_harness(infra_cfg, cached_cfg, captured):
    """Zajednički mock okvir za fix (a) testove (Task 12 plan-defect)."""
    mock_owner = MagicMock()
    mock_owner.telegram_id = 555
    mock_owner.id = 7
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_owner
    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_sm = MagicMock()
    mock_sm.return_value.__aenter__.return_value = mock_session

    async def fake_setup(cfg):
        captured["setup_db_schema"] = cfg.database.db_schema
        return mock_sm

    async def fake_refresh(bot_id, db_cfg):
        captured["refresh_bot"] = bot_id
        return cached_cfg

    async def fake_register(bot_id, bot_cfg, db_cfg, father_api_url=None):
        captured["register_bot_cfg"] = bot_cfg
        captured["register_api_url"] = father_api_url
        return True

    return (
        mock_sm,
        fake_setup,
        fake_refresh,
        fake_register,
    )


async def test_on_startup_uses_convention_schema_and_db_bot_for_registration():
    """Fix (a) (Task 12 plan-defect): bez bot toml-a load_config pada na infra
    config.toml (db_schema='public', tuđi [bot]) — _setup_db MORA dobiti bot_id
    konvenciju šeme ('test-bot' → 'test_bot'), a register_with_father KEŠIRANI
    (DB) bot — infra cfg.bot sa eventualno praznim tokenom ne sme do fathera."""
    import src.bot.child.startup as startup_mod

    app = MagicMock()
    app.bot_data = {"_bot_id": "test-bot"}

    infra_cfg = MagicMock()
    infra_cfg.database.db_schema = "public"
    infra_cfg.father.features.phase2_child_degradation = False
    infra_cfg.father.api_url = "http://infra:8001"

    cached_cfg = MagicMock()
    cached_cfg.bot.owner_id = 555

    captured = {}
    mock_sm, fake_setup, fake_refresh, fake_register = _startup_harness(
        infra_cfg, cached_cfg, captured
    )

    with (
        patch.object(startup_mod._child, "load_config", return_value=infra_cfg),
        patch.object(startup_mod, "_setup_db", side_effect=fake_setup),
        patch("src.config.refresh_bot_config_cache", side_effect=fake_refresh),
        patch(
            "src.services.registry_client.register_with_father",
            side_effect=fake_register,
        ),
        patch(
            "src.services.owner_settings.get_owner_is_worker",
            AsyncMock(return_value=False),
        ),
        patch("src.services.reminders.reminder_loop", AsyncMock()),
        patch("src.services.client_history.no_show_loop", AsyncMock()),
        patch("src.services.reporter.daily_report_loop", AsyncMock()),
        patch.object(startup_mod, "questions_loop", AsyncMock()),
        patch("src.services.registry_client.event_flush_loop", AsyncMock()),
        patch("src.services.registry_client.init_event_queue"),
        patch("src.bot.child.asyncio.create_task", return_value=MagicMock()),
    ):
        await startup_mod._on_startup(app)

    assert captured["setup_db_schema"] == "test_bot", (
        "_setup_db je dobio ne-konvencijsku šemu (infra fallback procurio)"
    )
    assert captured["register_bot_cfg"] is cached_cfg.bot, (
        "register je dobio infra cfg.bot umesto keširanog (DB) bot-a"
    )
    assert captured["register_api_url"] == "http://infra:8001"
    assert app.bot_data["_owner_id"] == 555
    assert app.bot_data["_owner_db_id"] == 7


async def test_on_startup_degraded_refresh_none_still_uses_convention_schema(
    caplog,
):
    """refresh → None (nema DB redova): _setup_db I DALJE konvencija šeme;
    owner keys se ne postavljaju; register_with_father se PRESKAČE —
    final-review finding (c): infra cfg.bot (možda star token) NE SME do
    father registry (bots.py:46 prebrisuje token_encrypted za postojeći red).
    """
    import logging

    import src.bot.child.startup as startup_mod

    app = MagicMock()
    app.bot_data = {"_bot_id": "test-bot"}

    infra_cfg = MagicMock()
    infra_cfg.database.db_schema = "public"
    infra_cfg.father.features.phase2_child_degradation = False
    infra_cfg.father.api_url = "http://infra:8001"

    captured = {}
    _mock_sm, fake_setup, fake_refresh, fake_register = _startup_harness(
        infra_cfg, None, captured
    )

    caplog.set_level(logging.WARNING, logger="src.bot.child")

    with (
        patch.object(startup_mod._child, "load_config", return_value=infra_cfg),
        patch.object(startup_mod, "_setup_db", side_effect=fake_setup),
        patch("src.config.refresh_bot_config_cache", side_effect=fake_refresh),
        patch(
            "src.services.registry_client.register_with_father",
            side_effect=fake_register,
        ),
        patch("src.services.reminders.reminder_loop", AsyncMock()),
        patch("src.services.client_history.no_show_loop", AsyncMock()),
        patch("src.services.reporter.daily_report_loop", AsyncMock()),
        patch.object(startup_mod, "questions_loop", AsyncMock()),
        patch("src.services.registry_client.event_flush_loop", AsyncMock()),
        patch("src.services.registry_client.init_event_queue"),
        patch("src.bot.child.asyncio.create_task", return_value=MagicMock()),
    ):
        await startup_mod._on_startup(app)

    assert captured["setup_db_schema"] == "test_bot"
    assert "register_bot_cfg" not in captured, (
        "degraded put NE SME zvati register_with_father (infra bot → registry "
        "overwrite rizik, final review finding (c))"
    )
    assert "_owner_id" not in app.bot_data
    assert app.bot_data["_owner_is_worker"] is False
    assert any(
        "registracija" in r.message.lower() or "registration" in r.message.lower()
        for r in caplog.records
    ), f"GLASAN warning o preskočenoj registraciji očekivan: {[r.message for r in caplog.records]}"
