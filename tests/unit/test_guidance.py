from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler

from src.bot.child.ui_labels import close_markup
from src.handlers.guidance import (
    HELP_MENUS,
    help_callback_handler,
)
from src.services.guidance import (
    GuidanceSession,
    end_guidance,
    is_guidance_active,
    process_guidance_input,
    resolve_role,
    start_guidance,
)


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 8855637769
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    # F3.5 alignment: "_bot_id" infra ("config") — bot put čita SAMO DB keš
    # (toml fallback uklonjen); ovi testi ne testiraju bot config put.
    ctx.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    cfg.bot.base_currency = "RSD"
    cfg.bot.display_currency = "RSD"
    cfg.bot.currency_rate = None
    cfg.bot.language = "sr"
    return cfg


async def _run_cmd_help(update, context):
    """FRESH import (B1 module-trap, debt-sweep Task 3): collection-time
    `cmd_help` pripada staroj generaciji modula (conftest clear_module_cache
    briše src.* pre svakog testa) — patch("src.handlers.guidance.resolve_role")
    ciljа novu generaciju i na staru NE deluje (realan resolve_role → pogrešan
    gran → help meni crash). Helper uvek dobija tekuću generaciju."""
    from src.handlers import guidance as guidance_mod

    await guidance_mod.cmd_help(update, context)


class TestGuidanceSession:
    def test_start_sets_active(self):
        ctx = MagicMock()
        ctx.user_data = {}
        start_guidance(ctx, "owner", "wizard", "welcome")
        session = ctx.user_data["guidance"]
        assert session.active is True
        assert session.role == "owner"
        assert session.step == "welcome"

    def test_end_deactivates(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        end_guidance(ctx)
        assert ctx.user_data["guidance"].active is False

    def test_is_active_returns_true_when_active(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        assert is_guidance_active(ctx) is True

    def test_is_active_returns_false_when_inactive(self):
        ctx = MagicMock()
        ctx.user_data = {}
        assert is_guidance_active(ctx) is False

    def test_is_active_returns_false_when_deactivated(self):
        ctx = MagicMock()
        s = GuidanceSession("owner", "wizard", step="done")
        s.active = False
        ctx.user_data = {"guidance": s}
        assert is_guidance_active(ctx) is False


class TestHelpHandler:
    @patch("src.handlers.guidance.resolve_role")
    async def test_owner_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        await _run_cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite da uradite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_employee_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "employee"
        await _run_cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_client_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "client"
        await _run_cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Kako vam mogu pomoći?" in args

    @patch("src.handlers.guidance._append_promotions_text", new_callable=AsyncMock)
    @patch("src.handlers.guidance.resolve_role")
    async def test_client_help_appends_promotions(
        self, mock_role, mock_append, mock_update, mock_context, mock_cfg
    ):
        mock_role.return_value = "client"
        mock_append.side_effect = lambda ctx, text, role: text + "\n📢 AKTIVNE PROMOCIJE"
        await _run_cmd_help(mock_update, mock_context)
        mock_append.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "AKTIVNE PROMOCIJE" in args

    def test_help_menus_defined(self):
        assert "owner" in HELP_MENUS
        assert "employee" in HELP_MENUS
        assert "client" in HELP_MENUS

    def test_handler_registered(self):
        assert isinstance(help_callback_handler, CallbackQueryHandler)

    @patch("src.handlers.guidance.resolve_role")
    async def test_owner_help_services_action(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help:owner:services"
        mock_update.callback_query.from_user = MagicMock()
        mock_update.callback_query.from_user.id = 8855637769
        from src.handlers.guidance import handle_help_callback

        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()

    @patch("src.handlers.guidance.resolve_role")
    async def test_help_close(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help_close"
        from src.handlers.guidance import handle_help_callback

        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with("Pomoć zatvorena.")

    def test_help_callback_handler_matches_close_and_all(self):
        from telegram import CallbackQuery, Chat, Message, Update, User

        user = User(id=1, is_bot=False, first_name="Test")
        chat = Chat(id=1, type="private")
        msg = Message(message_id=1, date=None, chat=chat, text="x", from_user=user)
        for data in ("help_close", "help_all", "help:owner:services"):
            cb = CallbackQuery(
                id="1", from_user=user, chat_instance="x", data=data, message=msg
            )
            u = Update(update_id=1, callback_query=cb)
            assert help_callback_handler.check_update(u), f"pattern ne match-uje {data}"

    def test_owner_help_menu_matches_owner_layout(self):
        labels = [
            label
            for label, _ in HELP_MENUS["owner"]["options"]
            if not label.startswith("📋 Sve")
        ]
        from src.commands.spec_data import MENU_LABELS

        expected = {
            MENU_LABELS["sr"]["termini"],
            MENU_LABELS["sr"]["usluge"],
            MENU_LABELS["sr"]["izvestaji"],
            MENU_LABELS["sr"]["podesavanja"],
        }
        assert set(labels) == expected

    async def test_help_all_has_close_button(self):
        from src.handlers.guidance import handle_help_callback

        update = MagicMock()
        update.callback_query = AsyncMock()
        update.callback_query.data = "help_all"
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        context = MagicMock()
        context.bot_data = {}
        context.user_data = {}

        with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_help_callback(update, context)

        _, kwargs = update.callback_query.edit_message_text.call_args
        assert "❌ Zatvori" in str(kwargs["reply_markup"])


class TestAppendPromotionsText:
    @patch("src.handlers.promotion._get_active_promotions", new_callable=AsyncMock)
    async def test_client_with_promos(self, mock_get, mock_context):
        from src.handlers.guidance import _append_promotions_text

        promo = MagicMock()
        promo.title = "Letnja akcija"
        promo.start_date = date(2026, 8, 1)
        promo.end_date = date(2026, 8, 31)
        mock_get.return_value = [promo]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.bot_data["_owner_db_id"] = 1
        text = await _append_promotions_text(
            mock_context, "Kako vam mogu pomoći?", "client"
        )
        assert "AKTIVNE PROMOCIJE" in text
        assert "Letnja akcija (01.08 — 31.08)" in text

    @patch("src.handlers.promotion._get_active_promotions", new_callable=AsyncMock)
    async def test_client_no_promos_unchanged(self, mock_get, mock_context):
        from src.handlers.guidance import _append_promotions_text

        mock_get.return_value = []
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.bot_data["_owner_db_id"] = 1
        text = await _append_promotions_text(
            mock_context, "Kako vam mogu pomoći?", "client"
        )
        assert text == "Kako vam mogu pomoći?"

    async def test_non_client_unchanged(self, mock_context):
        from src.handlers.guidance import _append_promotions_text

        text = await _append_promotions_text(mock_context, "Šta želite?", "owner")
        assert text == "Šta želite?"

    async def test_client_without_owner_db_id_unchanged(self, mock_context):
        from src.handlers.guidance import _append_promotions_text

        mock_context.bot_data["_sessionmaker"] = MagicMock()
        text = await _append_promotions_text(
            mock_context, "Kako vam mogu pomoći?", "client"
        )
        assert text == "Kako vam mogu pomoći?"


class TestGuidanceTextHandler:
    @patch("src.handlers.guidance.is_guidance_active")
    async def test_skips_when_inactive(self, mock_active, mock_update, mock_context):
        mock_active.return_value = False
        from src.handlers.guidance import handle_guidance_text

        await handle_guidance_text(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()


class TestProcessGuidanceInput:
    async def test_returns_true_when_active(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        result = await process_guidance_input(MagicMock(), ctx)
        assert result is True

    async def test_returns_false_without_session(self):
        ctx = MagicMock()
        ctx.user_data = {}
        result = await process_guidance_input(MagicMock(), ctx)
        assert result is False

    async def test_returns_false_when_inactive(self):
        ctx = MagicMock()
        s = GuidanceSession("owner", "wizard", step="done")
        s.active = False
        ctx.user_data = {"guidance": s}
        result = await process_guidance_input(MagicMock(), ctx)
        assert result is False


class TestResolveRole:
    async def test_returns_client_when_no_user(self):
        update = MagicMock()
        update.effective_user = None
        role = await resolve_role(update, MagicMock())
        assert role == "client"

    @patch("src.services.guidance.load_config")
    async def test_returns_owner_when_matches(self, mock_load):
        cfg = MagicMock()
        cfg.bot.owner_id = 123
        mock_load.return_value = cfg
        update = MagicMock()
        update.effective_user.id = 123
        # FRESH import (module-trap B1, debt-sweep Task 2 ruling): collection-
        # time `resolve_role` pripada staroj generaciji modula (conftest
        # clear_module_cache) — patch("src.services.guidance.load_config")
        # ciljа novu generaciju i na staru NE deluje → realan load_config
        # dobija MagicMock bot_data → FNF. Fresh import = tekuća generacija.
        from src.services import guidance as guidance_mod

        role = await guidance_mod.resolve_role(update, MagicMock())
        assert role == "owner"

    @patch("src.services.guidance.load_config")
    async def test_returns_employee_when_found(self, mock_load):
        cfg = MagicMock()
        cfg.bot.owner_id = 999
        mock_load.return_value = cfg

        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalars.return_value.first.return_value = MagicMock()
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock

        context = MagicMock()
        context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

        update = MagicMock()
        update.effective_user.id = 456

        role = await resolve_role(update, context)
        assert role == "employee"

    @patch("src.services.guidance.load_config")
    async def test_returns_client_by_default(self, mock_load):
        cfg = MagicMock()
        cfg.bot.owner_id = 999
        mock_load.return_value = cfg

        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalars.return_value.first.return_value = None
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock

        context = MagicMock()
        context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

        update = MagicMock()
        update.effective_user.id = 456

        role = await resolve_role(update, context)
        assert role == "client"


class TestHandleHelpCallbackFormat:
    """Cover line 67 — data.split returns != 3 parts."""

    async def test_invalid_data_format(self, mock_update, mock_context):
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help:owner"
        from src.handlers.guidance import handle_help_callback

        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()
        mock_update.callback_query.edit_message_text.assert_not_called()


class TestHandleHelpCallbackRoles:
    """Cover lines 72-75 — employee / client dispatch."""

    async def test_employee_role_dispatches(self, mock_update, mock_context):
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help:employee:schedule"
        mock_update.callback_query.from_user = MagicMock()
        mock_update.callback_query.from_user.id = 1
        from src.handlers.guidance import handle_help_callback

        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.")

    async def test_client_role_dispatches(self, mock_update, mock_context):
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help:client:book"
        mock_update.callback_query.from_user = MagicMock()
        from src.handlers.guidance import handle_help_callback

        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Pritisnite 📅 'Zakaži termin' u meniju ispod."
        )


class TestOwnerHelpActionServices:
    """Cover lines 80-102 — _handle_owner_help_action / services."""

    async def test_services_no_sessionmaker(self, mock_context):
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, mock_context, "services")
        query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=close_markup())

    @patch("src.handlers.guidance.load_config")
    async def test_services_owner_not_found(self, mock_load, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, ctx, "services")
        query.edit_message_text.assert_awaited_once_with("Vlasnik nije pronađen.", reply_markup=close_markup())

    @patch("src.handlers.guidance.load_config")
    async def test_services_no_services(self, mock_load, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        session_mock = AsyncMock()

        owner_result = MagicMock()
        owner_obj = MagicMock()
        owner_obj.id = 1
        owner_result.scalar_one_or_none.return_value = owner_obj

        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = []

        session_mock.execute.side_effect = [owner_result, svc_result]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, ctx, "services")
        query.edit_message_text.assert_awaited_once_with("Nemate definisanih usluga.", reply_markup=close_markup())

    @patch("src.handlers.guidance.load_config")
    async def test_services_list(self, mock_load, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        session_mock = AsyncMock()

        owner_result = MagicMock()
        owner_obj = MagicMock()
        owner_obj.id = 1
        owner_result.scalar_one_or_none.return_value = owner_obj

        s1 = MagicMock()
        s1.id = 1
        s1.name = "Šišanje"
        s1.duration_minutes = 30
        s1.price = 15
        s2 = MagicMock()
        s2.id = 2
        s2.name = "Brijanje"
        s2.duration_minutes = 15
        s2.price = None
        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = [s1, s2]

        session_mock.execute.side_effect = [owner_result, svc_result]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, ctx, "services")
        expected = "Vaše usluge:\n1. Šišanje — 30min (15 RSD)\n2. Brijanje — 15min"
        query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


class TestOwnerHelpActionEmployees:
    """Cover lines 103-106 — _handle_owner_help_action / employees."""

    @patch("src.handlers.employees.cmd_list_employees")
    async def test_employees_delegates(self, mock_cmd, mock_context):
        query = AsyncMock()
        query.message = MagicMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, mock_context, "employees")
        mock_cmd.assert_awaited_once_with(query.message, mock_context)


class TestOwnerHelpActionAppointments:
    """Cover lines 107-135 — _handle_owner_help_action / appointments."""

    async def test_appointments_no_sessionmaker(self, mock_context):
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, mock_context, "appointments")
        query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=close_markup())

    async def test_appointments_no_owner_id(self, mock_context):
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.bot_data["_owner_db_id"] = None
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, mock_context, "appointments")
        query.edit_message_text.assert_awaited_once_with("Niste prepoznati kao vlasnik.", reply_markup=close_markup())

    async def test_appointments_no_appointments(self):
        query = AsyncMock()
        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = []
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, ctx, "appointments")
        query.edit_message_text.assert_awaited_once_with("Nema predstojećih termina.", reply_markup=close_markup())

    async def test_appointments_list(self):
        query = AsyncMock()
        session_mock = AsyncMock()

        apt = MagicMock()
        d = MagicMock()
        d.strftime.return_value = "15.07.2026"
        apt.appointment_date = d
        t = MagicMock()
        t.strftime.return_value = "10:30"
        apt.start_time = t
        apt.client_name = "Petar Petrović"

        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = [apt]
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, ctx, "appointments")
        expected = "📋 Predstojeći termini:\n\n• 15.07.2026 10:30 — Petar Petrović"
        query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


class TestOwnerHelpActionSettings:
    """Cover lines 136-144 — _handle_owner_help_action / settings."""

    async def test_settings(self):
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, MagicMock(), "settings")
        expected = (
            "⚙️ Podešavanja:\n\n"
            "/setup — Vodič za podešavanje\n"
            "/profil <naziv> — Učitaj strukturu profila\n"
            "/dodaj_zaposlenog — Dodaj zaposlenog\n"
            "/blokiraj — Blokiraj klijenta\n"
            "/neradni_dan — Postavi neradni dan\n"
            "/import_termini — Import termina\n"
            "/promocija — Pošalji promociju"
        )
        query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


class TestOwnerHelpActionReports:
    async def test_reports_shows_commands(self):
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, MagicMock(), "reports")
        text = query.edit_message_text.call_args[0][0]
        assert "/dnevni_izvestaj" in text
        kwargs = query.edit_message_text.call_args[1]
        assert "Zatvori" in str(kwargs["reply_markup"])

    @patch("src.bot.child.handlers._owner_commands_text")
    async def test_reports_empty_fallback(self, mock_text):
        mock_text.return_value = ""
        query = AsyncMock()
        from src.handlers.guidance import _handle_owner_help_action

        await _handle_owner_help_action(query, MagicMock(), "reports")
        query.edit_message_text.assert_awaited_once_with(
            "Nema komandi u ovoj sekciji.", reply_markup=close_markup()
        )


class TestEmployeeHelpActionSchedule:
    """Cover lines 150-186 — _handle_employee_help_action / schedule."""

    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.callback_query = AsyncMock()
        u.effective_user = MagicMock()
        u.effective_user.id = 456
        return u

    async def test_schedule_no_sessionmaker(self, update, mock_context):
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, mock_context, "schedule")
        update.callback_query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.")

    async def test_schedule_employee_not_found(self, update):
        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalars.return_value.first.return_value = None
        session_mock.execute.return_value = result_mock
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_sessionmaker": sm}
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, ctx, "schedule")
        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Niste prepoznati kao zaposleni."
        )

    async def test_schedule_no_entries(self, update):
        session_mock = AsyncMock()
        emp_obj = MagicMock()
        emp_obj.name = "Marko"
        emp_result = MagicMock()
        emp_result.scalars.return_value.first.return_value = emp_obj
        sched_result = MagicMock()
        sched_result.scalars.return_value.all.return_value = []
        session_mock.execute.side_effect = [emp_result, sched_result]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_sessionmaker": sm}
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, ctx, "schedule")
        expected = "Raspored za Marko:\nNema definisanog rasporeda — koristi se globalni."
        update.callback_query.edit_message_text.assert_awaited_once_with(expected)

    async def test_schedule_with_entries(self, update):
        session_mock = AsyncMock()
        emp_obj = MagicMock()
        emp_obj.name = "Marko"
        emp_result = MagicMock()
        emp_result.scalars.return_value.first.return_value = emp_obj

        entry = MagicMock()
        entry.day_of_week = 0
        entry.start_time.strftime.return_value = "09:00"
        entry.end_time.strftime.return_value = "17:00"

        sched_result = MagicMock()
        sched_result.scalars.return_value.all.return_value = [entry]
        session_mock.execute.side_effect = [emp_result, sched_result]
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session_mock
        ctx = MagicMock()
        ctx.bot_data = {"_sessionmaker": sm}
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, ctx, "schedule")
        expected = "Raspored za Marko:\n  pon: 09:00 — 17:00"
        update.callback_query.edit_message_text.assert_awaited_once_with(expected)


class TestEmployeeHelpActionAppointments:
    """Cover _handle_employee_help_action / appointments -> employee view."""

    @patch("src.handlers.guidance.show_employee_appointments")
    async def test_appointments_delegates(self, mock_show, mock_context):
        update = MagicMock()
        update.callback_query = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 456
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, mock_context, "appointments")
        mock_show.assert_awaited_once_with(update, mock_context)


class TestEmployeeHelpActionServices:
    @patch("src.handlers.guidance.show_employee_services")
    async def test_services_delegates(self, mock_show, mock_context):
        update = MagicMock()
        update.callback_query = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 456
        from src.handlers.guidance import _handle_employee_help_action

        await _handle_employee_help_action(update, mock_context, "services")
        mock_show.assert_awaited_once_with(update, mock_context)


class TestShowEmployeeSchedule:
    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.effective_user.id = 456
        return u

    async def test_no_sessionmaker(self, update):
        from src.handlers.guidance import show_employee_schedule

        context = MagicMock()
        context.bot_data = {"_sessionmaker": None}
        await show_employee_schedule(update, context)
        update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.")

    async def test_employee_not_found(self, update):
        from src.handlers.guidance import show_employee_schedule

        result = MagicMock()
        result.scalars.return_value.first.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        update.message.reply_text.assert_awaited_once_with("Niste prepoznati kao zaposleni.")

    async def test_no_entries(self, update):
        from src.handlers.guidance import show_employee_schedule

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Raspored za Milena" in text
        assert "globalni" in text

    async def test_with_entries(self, update):
        from src.handlers.guidance import show_employee_schedule

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        entry = MagicMock()
        entry.day_of_week = 1
        entry.start_time.strftime.return_value = "09:00"
        entry.end_time.strftime.return_value = "17:00"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [entry]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_schedule(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "uto" in text
        assert "09:00" in text


class TestShowEmployeeAppointments:
    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.callback_query = None
        u.effective_user.id = 456
        return u

    async def test_no_sessionmaker(self, update):
        from src.handlers.guidance import show_employee_appointments

        context = MagicMock()
        context.bot_data = {"_sessionmaker": None}
        await show_employee_appointments(update, context)
        update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=None)

    async def test_callback_context_edits_message(self):
        from src.handlers.guidance import show_employee_appointments

        emp = MagicMock()
        emp.id = 1
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session

        update = MagicMock()
        update.effective_user.id = 456
        update.callback_query = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.message = None
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_appointments(update, context)
        update.callback_query.edit_message_text.assert_awaited_once()
        assert update.callback_query.edit_message_text.call_args[0][0] == (
            "Nemate predstojećih termina."
        )

    async def test_no_appointments(self, update):
        from src.handlers.guidance import show_employee_appointments

        emp = MagicMock()
        emp.id = 1
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_appointments(update, context)
        kwargs = update.message.reply_text.call_args[1]
        assert update.message.reply_text.call_args[0][0] == "Nemate predstojećih termina."
        assert "sub:close" in str(kwargs["reply_markup"])

    async def test_with_appointments(self, update):
        from src.handlers.guidance import show_employee_appointments

        emp = MagicMock()
        emp.id = 1
        apt = MagicMock()
        apt.appointment_date.strftime.return_value = "22.07.2026"
        apt.start_time.strftime.return_value = "10:00"
        apt.client_name = "Marko"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [apt]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_appointments(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "22.07.2026" in text
        assert "Marko" in text

    async def test_employee_appointments_grouped_by_day(self, update):
        from datetime import time, timedelta

        from src.handlers.guidance import show_employee_appointments

        today = date.today()
        tomorrow = today + timedelta(days=1)
        later = today + timedelta(days=5)

        def _apt(d, start, name):
            a = MagicMock()
            a.appointment_date = d
            a.start_time = start
            a.client_name = name
            return a

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            _apt(today, time(10, 0), "Marko"),
            _apt(tomorrow, time(9, 0), "Ana"),
            _apt(later, time(11, 0), "Pera"),
        ]
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        worker = MagicMock()
        worker.id = 5
        worker.is_owner_as_worker = False
        with patch(
            "src.handlers.guidance_employee_view._resolve_worker_identity",
            new=AsyncMock(return_value=worker),
        ):
            await show_employee_appointments(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Danas" in text
        assert "Sutra" in text
        assert "Marko" in text and "Ana" in text and "Pera" in text
        assert (
            text.index("Danas")
            < text.index("Sutra")
            < text.index(later.strftime("%d.%m.%Y"))
        )


class TestShowEmployeeServices:
    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.effective_user.id = 456
        u.callback_query = None
        return u

    async def test_no_sessionmaker(self, update):
        from src.handlers.guidance import show_employee_services

        context = MagicMock()
        context.bot_data = {"_sessionmaker": None}
        await show_employee_services(update, context)
        update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=None)

    async def test_not_employee(self, update):
        from src.handlers.guidance import show_employee_services

        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_services(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Niste prepoznati kao zaposleni.", reply_markup=None
        )

    async def test_no_services(self, update):
        from src.handlers.guidance import show_employee_services

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "nemate definisane usluge" in text

    async def test_with_services(self, update):
        from src.handlers.guidance import show_employee_services

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        svc = MagicMock()
        svc.name = "Šišanje"
        svc.duration_minutes = 30
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [svc]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Šišanje" in text
        assert "30min" in text

    async def test_callback_path(self):
        from src.handlers.guidance import show_employee_services

        u = MagicMock()
        u.callback_query = AsyncMock()
        u.effective_user.id = 456
        u.message = None

        emp = MagicMock()
        emp.id = 1
        emp.name = "Milena"
        svc = MagicMock()
        svc.name = "Šišanje"
        svc.duration_minutes = 30
        r1 = MagicMock()
        r1.scalars.return_value.first.return_value = emp
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [svc]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[r1, r2])
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context = MagicMock()
        context.bot_data = {"_sessionmaker": sm}
        await show_employee_services(u, context)
        u.callback_query.edit_message_text.assert_awaited_once()
        text = u.callback_query.edit_message_text.call_args[0][0]
        assert "Šišanje" in text


class TestShowEmployeeViewsOwnerAsWorker:
    """Vlasnik-radnik: owner bez Employee reda vidi radničke poglede kad je toggle ON."""

    OWNER_TG = 777

    def _update(self):
        u = MagicMock()
        u.message.reply_text = AsyncMock()
        u.callback_query = None
        u.effective_user.id = self.OWNER_TG
        return u

    def _context(self, sm, owner_id: int, is_worker: bool = True):
        context = MagicMock()
        context.bot_data = {
            "_bot_id": "config",
            "_sessionmaker": sm,
            "_owner_id": self.OWNER_TG,
            "_owner_db_id": owner_id,
            "_owner_is_worker": is_worker,
        }
        return context

    async def _add_owner(self, sm) -> int:
        from sqlalchemy import select

        from src.models.child import Owner

        async with sm() as session:
            session.add(Owner(telegram_id=self.OWNER_TG, name="Vlasnik"))
            await session.commit()
            return (await session.execute(select(Owner.id).where(Owner.telegram_id == self.OWNER_TG))).scalar_one()

    async def test_schedule_owner_as_worker_no_employee_row(self, sm):
        from src.handlers.guidance import show_employee_schedule

        owner_id = await self._add_owner(sm)
        update = self._update()
        await show_employee_schedule(update, self._context(sm, owner_id))
        text = update.message.reply_text.call_args[0][0]
        assert "Raspored za Vlasnik" in text
        assert "globalni" in text

    async def test_schedule_owner_with_employee_row_uses_employee_schedule(self, sm):
        from datetime import time

        from src.handlers.guidance import show_employee_schedule
        from src.models.child import Employee, EmployeeSchedule, Owner

        async with sm() as session:
            owner = Owner(telegram_id=self.OWNER_TG, name="Vlasnik")
            session.add(owner)
            await session.flush()
            emp = Employee(owner_id=owner.id, name="Ana", telegram_id=self.OWNER_TG)
            session.add(emp)
            await session.flush()
            session.add(
                EmployeeSchedule(employee_id=emp.id, day_of_week=0, start_time=time(9), end_time=time(17))
            )
            await session.commit()
        update = self._update()
        await show_employee_schedule(update, self._context(sm, owner.id))
        text = update.message.reply_text.call_args[0][0]
        assert "Raspored za Ana" in text
        assert "09:00" in text

    async def test_schedule_owner_toggle_off_not_recognized(self, sm):
        from src.handlers.guidance import show_employee_schedule

        owner_id = await self._add_owner(sm)
        update = self._update()
        await show_employee_schedule(update, self._context(sm, owner_id, is_worker=False))
        update.message.reply_text.assert_awaited_once_with("Niste prepoznati kao zaposleni.")

    async def test_appointments_owner_as_worker_resolves_by_owner(self, sm):
        from datetime import date, time

        from src.handlers.guidance import show_employee_appointments
        from src.models.child import Appointment, Owner, Service

        async with sm() as session:
            owner = Owner(telegram_id=self.OWNER_TG, name="Vlasnik")
            session.add(owner)
            await session.flush()
            svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30)
            session.add(svc)
            await session.flush()
            session.add(
                Appointment(
                    owner_id=owner.id,
                    service_id=svc.id,
                    client_name="Marko",
                    appointment_date=date(2099, 1, 1),
                    start_time=time(10),
                    end_time=time(10, 30),
                    cancellation_code="m1-apt",
                )
            )
            await session.commit()
        update = self._update()
        await show_employee_appointments(update, self._context(sm, owner.id))
        text = update.message.reply_text.call_args[0][0]
        assert "01.01.2099" in text
        assert "Marko" in text

    async def test_services_owner_as_worker_resolves_by_owner(self, sm):
        from src.handlers.guidance import show_employee_services
        from src.models.child import Owner, Service

        async with sm() as session:
            owner = Owner(telegram_id=self.OWNER_TG, name="Vlasnik")
            session.add(owner)
            await session.flush()
            session.add(Service(owner_id=owner.id, name="Šišanje", duration_minutes=30))
            await session.commit()
        update = self._update()
        await show_employee_services(update, self._context(sm, owner.id))
        text = update.message.reply_text.call_args[0][0]
        assert "Šišanje" in text


class TestClientHelpAction:
    """Cover lines 196-203 — _handle_client_help_action."""

    @pytest.fixture
    def update(self):
        u = MagicMock()
        u.callback_query = AsyncMock()
        u.effective_user.id = 456
        return u

    async def test_book(self, update):
        from src.handlers.guidance import _handle_client_help_action

        await _handle_client_help_action(update, MagicMock(), "book")
        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Pritisnite 📅 'Zakaži termin' u meniju ispod."
        )

    async def test_cancel(self, update):
        from src.handlers.guidance import _handle_client_help_action

        await _handle_client_help_action(update, MagicMock(), "cancel")
        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Pritisnite ❌ 'Otkaži termin' u meniju ispod."
        )

    @patch("src.handlers.cancel.show_my_appointments")
    async def test_my_appointments(self, mock_show, update, mock_context):
        from src.handlers.guidance import _handle_client_help_action

        await _handle_client_help_action(update, mock_context, "my_appointments")
        mock_show.assert_awaited_once_with(update, mock_context)


class TestGuidanceTextHandlerFullCoverage:
    """Cover lines 210, 213 — handle_guidance_text."""

    @patch("src.handlers.guidance_owner.handle_wizard_input")
    async def test_wizard_input_returns_true(self, mock_wizard, mock_update, mock_context):
        mock_wizard.return_value = True
        from src.handlers.guidance import handle_guidance_text

        await handle_guidance_text(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.guidance._ai_guidance")
    @patch("src.handlers.guidance.is_guidance_active")
    @patch("src.handlers.guidance_owner.handle_wizard_input")
    async def test_reply_when_active_and_wizard_false(
        self, mock_wizard, mock_active, mock_ai, mock_update, mock_context
    ):
        mock_wizard.return_value = False
        mock_active.return_value = True
        mock_ai.return_value = False
        from src.handlers.guidance import handle_guidance_text

        result = await handle_guidance_text(mock_update, mock_context)
        assert result is False
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.guidance._ai_guidance")
    @patch("src.handlers.guidance.is_guidance_active")
    @patch("src.handlers.guidance_owner.handle_wizard_input")
    async def test_no_understand_returns_false_no_reply(
        self, mock_wizard, mock_active, mock_ai, mock_update, mock_context
    ):
        """Guidance ne razume -> vraca False, NE salje 'Nisam razumeo'."""
        mock_wizard.return_value = False
        mock_active.return_value = True
        mock_ai.return_value = False
        from src.handlers.guidance import handle_guidance_text

        result = await handle_guidance_text(mock_update, mock_context)
        assert result is False
        mock_update.message.reply_text.assert_not_called()


class TestAiGuidanceModel:
    @pytest.mark.asyncio
    async def test_ai_guidance_uses_default_model(self):
        from unittest.mock import AsyncMock, MagicMock

        from src.father.groq_client import DEFAULT_GROQ_MODEL
        from src.handlers.guidance import _ai_guidance

        class FakeContent:
            content = "odgovor"

        class FakeChoice:
            message = FakeContent()

        class FakeResponse:
            choices = [FakeChoice()]

        client = AsyncMock()
        client.chat.completions.create = AsyncMock(return_value=FakeResponse())
        update = MagicMock()
        update.message.text = "pitanje"
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.user_data = {"_ai_help_count": 0}

        with (
            patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}),
            patch("groq.AsyncGroq", return_value=client),
        ):
            result = await _ai_guidance(update, context)

        assert result is True
        assert client.chat.completions.create.call_args.kwargs["model"] == DEFAULT_GROQ_MODEL
        assert client.chat.completions.create.call_args.kwargs["model"] != "llama-3.3-70b-versatile"
