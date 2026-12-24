"""spec §7 F2: "onboarding DONE" — start() sa onboarding_complete=True shows owner
MENU (ReplyKeyboardMarkup), NOT the "🚀 Počni podešavanje" inline button, and
does NOT launch the wizard.

Hermetic (object-patch — module-trap, Task 6/10 rulings): existing TestGetScope
start-tests are string-patch based and broken (pre-existing debt); this file
covers the spec-required behavior without joining that debt.
"""

from unittest.mock import AsyncMock, MagicMock, patch

from telegram import ReplyKeyboardMarkup


async def test_start_shows_menu_when_onboarding_complete():
    import src.bot.child.handlers as handlers_mod

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    update.effective_user.id = 555001
    update.effective_user.first_name = "Test"

    mock_owner = MagicMock()
    mock_owner.onboarding_complete = True
    mock_query_result = MagicMock()
    mock_query_result.scalar_one_or_none.return_value = mock_owner
    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(return_value=mock_query_result)
    mock_sm = MagicMock()
    mock_sm.return_value.__aenter__.return_value = mock_session

    context = MagicMock()
    context.bot_data = {
        "_bot_id": "test-bot",
        "_sessionmaker": mock_sm,
        "_owner_id": 555001,
        "_owner_db_id": 7,
    }
    context.user_data = {}
    context.args = []

    mock_cfg = MagicMock()
    mock_cfg.bot.owner_id = 555001

    with (
        patch.object(handlers_mod._child, "load_config", return_value=mock_cfg),
        patch.object(
            handlers_mod, "resolve_role", AsyncMock(return_value="owner")
        ),
        patch(
            "src.handlers.guidance_owner.start_owner_wizard", new=AsyncMock()
        ) as wizard_spy,
    ):
        await handlers_mod.start(update, context)

    assert update.message.reply_text.await_count >= 1
    call = update.message.reply_text.await_args_list[0]
    text = call.args[0] if call.args else call.kwargs.get("text", "")
    markup = call.kwargs.get("reply_markup")

    # DONE-branch welcome (tačan tekst; not-done branch dodaje "pomaže da...")
    assert text == "Dobrodošli Test! 👋"
    assert "pomaže da upravljate" not in text
    # owner MENU (ReplyKeyboard), not the wizard inline button
    assert isinstance(markup, ReplyKeyboardMarkup)
    # wizard NIJE pokrenut
    wizard_spy.assert_not_awaited()
