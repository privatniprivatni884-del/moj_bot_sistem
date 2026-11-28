from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler

from src.decorators.owner_check import require_owner
from src.handlers.promotion import (
    cmd_promotion,
    cmd_remove_promotion,
    handle_promo_callback,
    promotion_callback_handler,
)
from src.handlers.promotion import handlers as promo_handlers_module
from src.handlers.promotion import callbacks as promo_callbacks_module
from src.handlers.calendar import start_calendar as calendar_start_calendar
from src.models.child import Promotion, PromotionService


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
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    return cfg


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _promo_state(ctx) -> dict:
    return ctx.user_data.setdefault("promo", {})


def _with_callback(mock_update, data):
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = data
    return mock_update.callback_query


def _mock_service_session(services=None, owner_id=1):
    session = AsyncMock()
    session.__aenter__.return_value = session
    owner_result = MagicMock()
    owner_obj = MagicMock()
    owner_obj.id = owner_id
    owner_result.scalar_one_or_none.return_value = owner_obj
    svc_result = MagicMock()
    svc_result.scalars.return_value.all.return_value = services or []
    session.execute = AsyncMock(side_effect=[owner_result, svc_result])
    sm = MagicMock(return_value=session)
    return sm


class TestCmdPromotion:
    @patch("src.config.load_config")
    async def test_remove_promotion_not_owner_rejected(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await require_owner(cmd_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]

    @patch("src.config.load_config")
    async def test_no_args_shows_usage(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = []
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_promotion(mock_update, mock_context)
        assert "Koristi" in mock_update.message.reply_text.call_args[0][0]

    @patch("src.config.load_config")
    async def test_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["Letnja"]
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    @patch("src.config.load_config")
    async def test_with_args_starts_calendar(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.args = ["Letnja", "akcija"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_update.callback_query = None  # It's a message, not callback query
        with patch.object(promo_handlers_module, "start_calendar", new_callable=AsyncMock) as mock_start:
            await cmd_promotion(mock_update, mock_context)
            mock_start.assert_awaited_once()
            assert mock_start.call_args[1]["mode"] == "multi"
            assert mock_start.call_args[1]["min_days"] == 2
            assert mock_context.user_data["calendar_action"] == "promo_period"
            assert _promo_state(mock_context)["title"] == "Letnja akcija"


class TestPickPromoPeriod:
    async def test_cancel_clears_state(self, mock_update, mock_context):
        from src.handlers.promotion import _pick_promo_period

        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "cal:tok:cancel"
        mock_context.user_data = {
            "calendar_action": "promo_period",
            "calendar_result": None,
            "promo": {"title": "Letnja"},
        }
        await _pick_promo_period(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Promocija otkazana."
        )
        assert "promo" not in mock_context.user_data
        assert "calendar_action" not in mock_context.user_data

    async def test_intermediate_callback_does_not_cancel(self, mock_update, mock_context):
        from src.handlers.promotion import _pick_promo_period

        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "cal:tok:day:2026-08-01"
        mock_context.user_data = {
            "calendar_action": "promo_period",
            "promo": {"title": "Letnja"},
        }
        await _pick_promo_period(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_not_awaited()
        assert "promo" in mock_context.user_data
        assert mock_context.user_data["calendar_action"] == "promo_period"

    async def test_with_result_sets_period_and_shows_discount_buttons(
        self, mock_update, mock_context
    ):
        from src.handlers.promotion import _pick_promo_period

        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "cal:tok:done"
        mock_context.user_data = {
            "calendar_action": "promo_period",
            "calendar_result": [date(2026, 8, 1), date(2026, 8, 3)],
            "promo": {"title": "Letnja"},
        }
        await _pick_promo_period(mock_update, mock_context)
        state = _promo_state(mock_context)
        assert state["start_date"] == date(2026, 8, 1)
        assert state["end_date"] == date(2026, 8, 3)
        assert "umanjenja" in mock_update.callback_query.edit_message_text.call_args[0][0]
        kwargs = mock_update.callback_query.edit_message_text.call_args[1]
        flat = [b for row in kwargs["reply_markup"].inline_keyboard for b in row]
        callback_data = [b.callback_data for b in flat]
        labels = [b.text for b in flat]
        assert "promo_discount:percent" in callback_data
        assert "promo_discount:amount" in callback_data
        assert "promo_discount:fixed_price" in callback_data
        assert "promo_discount:cancel" in callback_data
        assert "promo_discount:back" in callback_data
        assert any(t.startswith("📉") for t in labels)
        assert any(t.startswith("💶") for t in labels)
        assert any(t.startswith("🏷") for t in labels)
        assert any(t.startswith("❌") for t in labels)


class TestPromoCallback:
    async def test_discount_percent_sets_type_and_prompts(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_discount:percent")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        await handle_promo_callback(mock_update, mock_context)
        assert _promo_state(mock_context)["discount_type"] == "percent"
        assert "Unesite vrednost" in mock_update.callback_query.edit_message_text.call_args[0][0]

    async def test_discount_cancel(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_discount:cancel")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Promocija otkazana."
        )
        assert "promo" not in mock_context.user_data

    async def test_svc_done_no_services(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_svc_done")
        mock_context.user_data = {"promo": {"title": "Letnja", "service_ids": []}}
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_with(
            "Izaberite bar jednu uslugu."
        )

    async def test_service_toggle_adds_and_removes(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_svc:1")
        mock_context.user_data = {"promo": {"title": "Letnja", "service_ids": []}}
        with patch.object(promo_callbacks_module, "_render_service_picker", new_callable=AsyncMock) as mock_render:
            await handle_promo_callback(mock_update, mock_context)
            assert _promo_state(mock_context)["service_ids"] == [1]
            mock_render.assert_awaited_once()

            mock_render.reset_mock()
            _with_callback(mock_update, "promo_svc:1")
            await handle_promo_callback(mock_update, mock_context)
            assert _promo_state(mock_context)["service_ids"] == []
            mock_render.assert_awaited_once()

    async def test_final_confirm_saves(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_final_confirm")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        with patch.object(promo_callbacks_module, "_save_promotion", new_callable=AsyncMock) as mock_save:
            await handle_promo_callback(mock_update, mock_context)
            mock_save.assert_awaited_once_with(mock_update, mock_context)

    async def test_final_cancel(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_final_cancel")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Promocija otkazana."
        )
        assert "promo" not in mock_context.user_data


class TestPromoBackChain:
    @patch("src.config.load_config")
    async def test_discount_back_restarts_calendar(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        _with_callback(mock_update, "promo_discount:back")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        mock_load.return_value = mock_cfg
        with patch(
            "src.handlers.calendar.start_calendar", new_callable=AsyncMock
        ) as mock_start:
            await handle_promo_callback(mock_update, mock_context)
            mock_start.assert_awaited_once()
            assert mock_start.call_args[1]["mode"] == "multi"
            assert mock_context.user_data["calendar_action"] == "promo_period"

    @patch("src.config.load_config")
    async def test_svc_back_renders_discount_type(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        _with_callback(mock_update, "promo_svc:back")
        mock_context.user_data = {
            "promo": {"title": "Letnja", "discount_type": "percent", "discount_value": 10}
        }
        mock_load.return_value = mock_cfg
        await handle_promo_callback(mock_update, mock_context)
        args = mock_update.callback_query.edit_message_text.call_args[0][0]
        assert "umanjenja" in args
        assert "discount_value" not in mock_context.user_data["promo"]

    async def test_final_back_renders_service_picker(self, mock_update, mock_context):
        _with_callback(mock_update, "promo_final_back")
        mock_context.user_data = {"promo": {"title": "Letnja"}}
        with patch.object(promo_callbacks_module, "_render_service_picker", new_callable=AsyncMock) as mock_render:
            await handle_promo_callback(mock_update, mock_context)
            mock_render.assert_awaited_once()

    @patch("src.config.load_config")
    async def test_service_picker_has_back_and_cancel(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        from src.handlers.promotion import _render_service_picker

        mock_load.return_value = mock_cfg
        svc = MagicMock()
        svc.id = 1
        svc.name = "Šišanje"
        mock_context.user_data = {
            "promo": {"title": "Letnja", "service_ids": []}
        }
        mock_context.bot_data["_sessionmaker"] = _mock_service_session([svc])
        query = AsyncMock()
        await _render_service_picker(query, mock_context, _promo_state(mock_context))
        kb = query.edit_message_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "promo_svc:back" in data
        assert "promo_discount:cancel" in data

    async def test_final_confirm_has_back_and_cancel(self, mock_update, mock_context):
        from datetime import date

        from src.handlers.promotion import _confirm_promotion

        mock_update.callback_query = AsyncMock()
        state = {
            "title": "Letnja",
            "start_date": date(2026, 8, 1),
            "end_date": date(2026, 8, 10),
            "discount_type": "percent",
            "discount_value": 10.0,
            "service_ids": [1],
        }
        await _confirm_promotion(mock_update.callback_query, mock_context, state)
        kb = mock_update.callback_query.edit_message_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "promo_final_back" in data
        assert "promo_final_cancel" in data


class TestPromoValueMessage:
    async def test_no_promo_state_returns_false(self, mock_update, mock_context):
        from src.handlers.promotion import _handle_promo_value_message

        result = await _handle_promo_value_message(mock_update, mock_context)
        assert result is False
        mock_update.message.reply_text.assert_not_called()

    async def test_invalid_number_replies_error(self, mock_update, mock_context):
        from src.handlers.promotion import _handle_promo_value_message

        mock_update.message.text = "abc"
        mock_context.user_data = {"promo": {"title": "Letnja", "discount_type": "percent"}}
        result = await _handle_promo_value_message(mock_update, mock_context)
        assert result is True
        mock_update.message.reply_text.assert_awaited_once_with("Unesite broj.")

    @patch("src.config.load_config")
    async def test_valid_number_sets_value_and_renders_picker(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        from src.handlers.promotion import _handle_promo_value_message

        mock_load.return_value = mock_cfg
        mock_update.message.text = " 12,5 "
        mock_context.user_data = {"promo": {"title": "Letnja", "discount_type": "percent"}}
        svc1 = MagicMock()
        svc1.id = 1
        svc1.name = "Šišanje"
        svc2 = MagicMock()
        svc2.id = 2
        svc2.name = "Brijanje"
        mock_context.bot_data["_sessionmaker"] = _mock_service_session([svc1, svc2])
        result = await _handle_promo_value_message(mock_update, mock_context)
        assert result is True
        assert _promo_state(mock_context)["discount_value"] == 12.5
        mock_update.message.edit_message_text.assert_awaited_once()
        assert "Izaberite usluge" in mock_update.message.edit_message_text.call_args[0][0]


class TestSavePromotion:
    @patch("src.config.load_config")
    async def test_saves_promotion_and_services(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        from src.handlers.promotion import _save_promotion

        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_final_confirm"
        mock_context.user_data = {
            "promo": {
                "title": "Letnja akcija",
                "start_date": date(2026, 8, 1),
                "end_date": date(2026, 8, 10),
                "discount_type": "percent",
                "discount_value": 10.0,
                "service_ids": [1, 2],
            }
        }
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_result = MagicMock()
        owner_obj = MagicMock()
        owner_obj.id = 5
        owner_result.scalar_one_or_none.return_value = owner_obj
        session.execute = AsyncMock(return_value=owner_result)
        session.add = MagicMock()
        session.flush = AsyncMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await _save_promotion(mock_update, mock_context)
        added = [call.args[0] for call in session.add.call_args_list]
        promo = next(a for a in added if isinstance(a, Promotion))
        assert promo.title == "Letnja akcija"
        assert promo.start_date == date(2026, 8, 1)
        assert promo.end_date == date(2026, 8, 10)
        assert promo.discount_type == "percent"
        assert promo.discount_value == 10.0
        services = [a for a in added if isinstance(a, PromotionService)]
        assert {s.service_id for s in services} == {1, 2}
        session.flush.assert_awaited_once()
        session.commit.assert_awaited_once()
        assert "promo" not in mock_context.user_data
        assert "Letnja akcija" in mock_update.callback_query.edit_message_text.call_args[0][0]


class TestGetActivePromotions:
    async def test_filters_by_date_and_returns_active_promotions(self):
        from datetime import date

        from src.handlers.promotion import _get_active_promotions

        promo = MagicMock()
        promo.start_date = date(2026, 8, 1)
        promo.end_date = date(2026, 8, 31)
        promo.is_active = True

        session = AsyncMock()
        in_range = MagicMock()
        in_range.scalars.return_value.all.return_value = [promo]
        out_of_range = MagicMock()
        out_of_range.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(side_effect=[in_range, out_of_range])

        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session

        res = await _get_active_promotions(sm, owner_id=1, on_date=date(2026, 8, 15))
        assert res == [promo]
        res2 = await _get_active_promotions(sm, owner_id=1, on_date=date(2026, 9, 15))
        assert res2 == []

    async def test_returns_empty_without_sessionmaker(self):
        from datetime import date

        from src.handlers.promotion import _get_active_promotions

        res = await _get_active_promotions(None, owner_id=1, on_date=date(2026, 8, 15))
        assert res == []


class TestComputePromoPrice:
    def test_percent(self):
        from src.handlers.promotion import _compute_promo_price

        assert _compute_promo_price(20.0, "percent", 10.0) == 18.0

    def test_amount(self):
        from src.handlers.promotion import _compute_promo_price

        assert _compute_promo_price(20.0, "amount", 5.0) == 15.0

    def test_fixed_price(self):
        from src.handlers.promotion import _compute_promo_price

        assert _compute_promo_price(20.0, "fixed_price", 12.0) == 12.0

    def test_never_negative(self):
        from src.handlers.promotion import _compute_promo_price

        assert _compute_promo_price(3.0, "amount", 10.0) == 0.0

    def test_unknown_type_returns_price(self):
        from src.handlers.promotion import _compute_promo_price

        assert _compute_promo_price(20.0, "unknown", 5.0) == 20.0


class TestGetPromoPriceForService:
    @patch("src.handlers.promotion.services.get_active_promotions")
    async def test_returns_computed_price_when_service_matched(self, mock_active):
        from src.handlers.promotion import _get_promo_price_for_service

        promo = MagicMock()
        promo.id = 7
        promo.discount_type = "percent"
        promo.discount_value = 10.0
        mock_active.return_value = [promo]

        session = AsyncMock()
        session.__aenter__.return_value = session
        matched = MagicMock()
        matched.all.return_value = [(7, 3)]
        session.execute = AsyncMock(return_value=matched)
        sm = MagicMock(return_value=session)

        res = await _get_promo_price_for_service(
            sm, owner_id=1, service_id=3, service_price=20.0
        )
        assert res == 18.0
        mock_active.assert_awaited_once_with(sm, 1, on_date=None)

    @patch("src.handlers.promotion.services.get_active_promotions")
    async def test_picks_matching_promo_not_first(self, mock_active):
        from src.handlers.promotion import _get_promo_price_for_service

        promo_other = MagicMock()
        promo_other.id = 7
        promo_other.discount_type = "percent"
        promo_other.discount_value = 10.0
        promo_match = MagicMock()
        promo_match.id = 8
        promo_match.discount_type = "amount"
        promo_match.discount_value = 5.0
        mock_active.return_value = [promo_other, promo_match]

        session = AsyncMock()
        session.__aenter__.return_value = session
        matched = MagicMock()
        matched.all.return_value = [(8, 3)]
        session.execute = AsyncMock(return_value=matched)
        sm = MagicMock(return_value=session)

        res = await _get_promo_price_for_service(
            sm, owner_id=1, service_id=3, service_price=20.0
        )
        assert res == 15.0

    @patch("src.handlers.promotion._get_active_promotions")
    async def test_returns_none_when_service_not_matched(self, mock_active):
        from src.handlers.promotion import _get_promo_price_for_service

        promo = MagicMock()
        promo.id = 7
        promo.discount_type = "percent"
        promo.discount_value = 10.0
        mock_active.return_value = [promo]

        session = AsyncMock()
        session.__aenter__.return_value = session
        matched = MagicMock()
        matched.all.return_value = []
        session.execute = AsyncMock(return_value=matched)
        sm = MagicMock(return_value=session)

        res = await _get_promo_price_for_service(
            sm, owner_id=1, service_id=99, service_price=20.0
        )
        assert res is None

    @patch("src.handlers.promotion.services.get_active_promotions")
    async def test_returns_none_without_active_promotions(self, mock_active):
        from src.handlers.promotion import _get_promo_price_for_service

        mock_active.return_value = []
        res = await _get_promo_price_for_service(
            MagicMock(), owner_id=1, service_id=3, service_price=20.0
        )
        assert res is None

    async def test_returns_none_without_sessionmaker(self):
        from src.handlers.promotion import _get_promo_price_for_service

        res = await _get_promo_price_for_service(
            None, owner_id=1, service_id=3, service_price=20.0
        )
        assert res is None


class TestRemovePromotion:
    @patch("src.config.load_config")
    async def test_remove_promotion_not_owner_rejected(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await require_owner(cmd_remove_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]

    @patch("src.config.load_config")
    async def test_remove_promotion_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_remove_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.config.load_config")
    async def test_remove_promotion_owner_not_found_in_db(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=None
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greska: vlasnik nije pronadjen."
        )

    @patch("src.config.load_config")
    async def test_remove_promotion_without_id_lists_promotions(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        promo = MagicMock()
        promo.id = 1
        promo.title = "Letnja"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [promo]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=1
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Letnja" in text
        assert "#1" in text
        assert "/obrisi_promociju 1" in text

    @patch("src.config.load_config")
    async def test_remove_promotion_without_id_no_promotions(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=1
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema promocija.")

    @patch("src.config.load_config")
    async def test_remove_promotion_invalid_id_replies_error(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_context.args = ["abc"]
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=1
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("ID mora biti broj.")

    @patch("src.config.load_config")
    async def test_remove_promotion_not_found_replies_error(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        promo = MagicMock()
        promo.id = 42
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["42"]
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=1
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Promocija #42 nije pronadjena."
        )

    @patch("src.config.load_config")
    async def test_remove_promotion_with_id_deletes_promotion_and_services(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        promo = MagicMock()
        promo.id = 42
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = promo
        session.execute = AsyncMock(return_value=result)
        session.delete = AsyncMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["42"]
        with patch(
            "src.handlers.promotion.handlers._get_owner_db_id_impl", new_callable=AsyncMock, return_value=1
        ):
            await cmd_remove_promotion(mock_update, mock_context)
        assert session.execute.await_count == 2
        delete_stmt = session.execute.await_args_list[1].args[0]
        assert "promotion_services" in str(delete_stmt)
        session.delete.assert_called_once_with(promo)
        session.commit.assert_awaited_once()
        mock_update.message.reply_text.assert_awaited_once_with("Promocija #42 obrisana.")


class TestHandlerTypes:
    def test_handler_types(self):
        assert isinstance(promotion_callback_handler, CallbackQueryHandler)
