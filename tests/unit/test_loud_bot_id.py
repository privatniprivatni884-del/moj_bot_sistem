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
