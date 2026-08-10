from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.calendar import (
    _build_month_view,
    _expanded_selected,
    _render_calendar,
    handle_calendar_callback,
)


def test_build_month_view_has_navigation_and_days():
    buttons, title = _build_month_view(2026, 8, set())
    assert "Avgust 2026" in title
    flat = [b for row in buttons for b in row]
    day_buttons = [b for b in flat if b.callback_data.startswith("cal:T:day:")]
    assert len(day_buttons) >= 28


def test_build_month_view_marks_selected_day():
    sel = {date(2026, 8, 15)}
    buttons, _ = _build_month_view(2026, 8, sel)
    flat = [b for row in buttons for b in row]
    target = next(
        b for b in flat if b.callback_data == f"cal:T:day:{date(2026, 8, 15).isoformat()}"
    )
    assert "✅" in target.text


async def test_handle_done_writes_calendar_result():
    update = MagicMock()
    update.callback_query.data = "cal:tok:done"
    update.callback_query.answer = AsyncMock()
    update.effective_user.id = 1
    context = MagicMock()
    context.user_data = {
        "calendar": {
            "tok": {
                "mode": "single",
                "min_days": 1,
                "max_days": 31,
                "year": 2026,
                "month": 8,
                "selected": [date(2026, 8, 15)],
                "user_id": 1,
            }
        },
        "calendar_result": None,
    }
    await handle_calendar_callback(update, context)
    assert context.user_data["calendar_result"] == [date(2026, 8, 15)]


class TestRouteCalendarCallback:
    async def test_non_working_day_dispatches_to_calendar_pick(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calendar_action": "non_working_day"}
        with (
            patch.object(cal, "handle_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_override._handle_calendar_pick",
                new_callable=AsyncMock,
            ) as mock_pick,
        ):
            await route_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_pick.assert_awaited_once_with(update, context)

    async def test_promo_period_dispatches_to_promo_pick(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calendar_action": "promo_period"}
        with (
            patch.object(cal, "handle_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.promotion._pick_promo_period",
                new_callable=AsyncMock,
            ) as mock_pick,
        ):
            await route_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_pick.assert_awaited_once_with(update, context)

    async def test_no_action_only_calls_calendar_callback(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {}
        with (
            patch.object(cal, "handle_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_override._handle_calendar_pick",
                new_callable=AsyncMock,
            ) as mock_pick,
            patch(
                "src.handlers.promotion._pick_promo_period",
                new_callable=AsyncMock,
            ) as mock_promo,
        ):
            await route_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_pick.assert_not_awaited()
        mock_promo.assert_not_awaited()


def _make_state(**over):
    state = {
        "mode": "single",
        "title": "Izaberite datum:",
        "min_days": 1,
        "max_days": 31,
        "year": 2026,
        "month": 8,
        "selected": [],
        "user_id": 1,
    }
    state.update(over)
    return state


def _make_ctx(state, user_id=1):
    context = MagicMock()
    context.user_data = {"calendar": {"tok": state}, "calendar_result": None}
    update = MagicMock()
    update.callback_query.data = f"cal:tok:{state.get('_action', 'noop')}"
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user.id = user_id
    return update, context


def test_expanded_selected_single_mode_returns_clicked_days():
    state = _make_state(selected=[date(2026, 8, 15), date(2026, 8, 17)])
    assert _expanded_selected(state) == {date(2026, 8, 15), date(2026, 8, 17)}


def test_expanded_selected_range_fills_gap():
    state = _make_state(
        mode="range", selected=[date(2026, 8, 15), date(2026, 8, 17)]
    )
    assert _expanded_selected(state) == {
        date(2026, 8, 15),
        date(2026, 8, 16),
        date(2026, 8, 17),
    }


def test_expanded_selected_range_single_day_no_expansion():
    state = _make_state(mode="range", selected=[date(2026, 8, 15)])
    assert _expanded_selected(state) == {date(2026, 8, 15)}


async def test_render_range_marks_intermediate_days():
    state = _make_state(
        mode="range",
        min_days=2,
        max_days=2,
        selected=[date(2026, 8, 15), date(2026, 8, 17)],
    )
    update, context = _make_ctx(state)
    await _render_calendar(update.callback_query, context, state, "tok")
    flat = [
        b
        for row in update.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ].inline_keyboard
        for b in row
    ]
    target = next(
        b for b in flat if b.callback_data == f"cal:tok:day:{date(2026, 8, 16).isoformat()}"
    )
    assert "✅" in target.text
    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "Izabrano: 3 dan(a)" in text


async def test_nav_next_month_renders():
    update, context = _make_state_ctx = _make_ctx(_make_state(_action="nav:1"))
    update, context = _make_state_ctx
    await handle_calendar_callback(update, context)
    assert context.user_data["calendar"]["tok"]["month"] == 9
    update.callback_query.edit_message_text.assert_awaited_once()


async def test_nav_previous_month_renders():
    state = _make_state(month=1, _action="nav:-1")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    cal = context.user_data["calendar"]["tok"]
    assert cal["month"] == 12
    assert cal["year"] == 2025
    update.callback_query.edit_message_text.assert_awaited_once()


async def test_day_pick_after_today():
    from datetime import timedelta

    d = date.today() + timedelta(days=2)
    state = _make_state(_action=f"day:{d.isoformat()}")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    assert context.user_data["calendar"]["tok"]["selected"] == [d]


async def test_day_pick_past_date_rejected():
    d = date(2020, 1, 1)
    state = _make_state(_action=f"day:{d.isoformat()}")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    assert context.user_data["calendar"]["tok"]["selected"] == []
    update.callback_query.answer.assert_awaited_with("Ne možete izabrati datum u prošlosti.")


async def test_day_pick_max_days_rejected():
    from datetime import timedelta

    d = date.today() + timedelta(days=3)
    state = _make_state(
        max_days=2,
        selected=[date.today() + timedelta(days=1), date.today() + timedelta(days=2)],
        _action=f"day:{d.isoformat()}",
    )
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    update.callback_query.answer.assert_awaited_with("Maksimum 2 dana.")
    assert len(context.user_data["calendar"]["tok"]["selected"]) == 2


async def test_day_pick_toggle_removes():
    from datetime import timedelta

    d = date.today() + timedelta(days=2)
    state = _make_state(selected=[d], _action=f"day:{d.isoformat()}")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    assert context.user_data["calendar"]["tok"]["selected"] == []


async def test_done_requires_min_days():
    state = _make_state(min_days=3, selected=[date(2026, 8, 15)], _action="done")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    update.callback_query.answer.assert_awaited_with("Izaberite bar 3 dan(a).")
    assert (
        "calendar_result" not in context.user_data or context.user_data["calendar_result"] is None
    )


async def test_cancel_clears_calendar():
    state = _make_state(_action="cancel")
    update, context = _make_ctx(state)
    await handle_calendar_callback(update, context)
    assert "tok" not in context.user_data["calendar"]
    assert context.user_data["calendar_result"] is None


async def test_calendar_footer_has_apply_and_close_emoji():
    state = _make_state()
    update, context = _make_ctx(state)
    await _render_calendar(update.callback_query, context, state, "tok")
    flat = [
        b
        for row in update.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ].inline_keyboard
        for b in row
    ]
    labels = [b.text for b in flat]
    assert any(t.startswith("✅") for t in labels)
    assert any(t.startswith("❌") for t in labels)


async def test_expired_session():
    update = MagicMock()
    update.callback_query.data = "cal:tok:noop"
    update.callback_query.answer = AsyncMock()
    update.effective_user.id = 1
    context = MagicMock()
    context.user_data = {"calendar": {}}
    await handle_calendar_callback(update, context)
    update.callback_query.answer.assert_awaited_with("Sesija kalendara je istekla.")


async def test_wrong_user_rejected():
    state = _make_state(_action="noop")
    update, context = _make_ctx(state, user_id=999)
    await handle_calendar_callback(update, context)
    update.callback_query.answer.assert_awaited_with("Nije tvoj kalendar.")


    async def test_noop_returns_false():
        state = _make_state(_action="noop")
        update, context = _make_ctx(state)
        result = await handle_calendar_callback(update, context)
        assert result is False


class TestRouteCalendarNewActions:
    async def test_non_working_period_dispatches_to_period_pick(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calendar_action": "non_working_period"}
        with (
            patch.object(cal, "handle_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_override._handle_period_pick",
                new_callable=AsyncMock,
            ) as mock_pick,
        ):
            await route_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_pick.assert_awaited_once_with(update, context)

    async def test_working_day_dispatches_to_working_day_pick(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calendar_action": "working_day"}
        with (
            patch.object(cal, "handle_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_override._handle_working_day_pick",
                new_callable=AsyncMock,
            ) as mock_pick,
        ):
            await route_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_pick.assert_awaited_once_with(update, context)


class TestViewCalendar:
    def _make_ctx(self, state=None, user_id=1):
        context = MagicMock()
        if state is None:
            state = {
                "title": "Pregled:",
                "marked": {date(2026, 8, 15): "🔴"},
                "year": 2026,
                "month": 8,
                "user_id": user_id,
            }
        context.user_data = {"calview": {"tok": state}}
        update = MagicMock()
        update.callback_query.data = f"calv:tok:{state.get('_action', 'noop')}"
        update.callback_query.answer = AsyncMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = user_id
        return update, context

    def test_build_month_view_marks_days(self):
        buttons, _ = _build_month_view(
            2026, 8, set(), marks={date(2026, 8, 15): "🔴"}
        )
        flat = [b for row in buttons for b in row]
        target = next(
            b for b in flat if b.callback_data == f"cal:T:day:{date(2026, 8, 15).isoformat()}"
        )
        assert "🔴" in target.text

    async def test_start_view_calendar_replies_with_markup(self):
        from src.handlers.calendar import start_view_calendar

        update = MagicMock()
        update.effective_user.id = 1
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.user_data = {}
        await start_view_calendar(
            update, context, title="Pregled:", marked={date(2026, 8, 15): "🔴"}
        )
        args, kwargs = update.message.reply_text.call_args
        assert "🔴 = neradni dan" in args[0]
        kb = kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        assert any("📋 Tekst lista" in b.text for b in flat)
        assert context.user_data["calview_token"]

    async def test_view_nav_next_month(self):
        from src.handlers.calendar import handle_view_calendar_callback

        state = {
            "title": "Pregled:",
            "marked": {},
            "year": 2026,
            "month": 8,
            "user_id": 1,
            "_action": "nav:1",
        }
        update, context = self._make_ctx(state)
        result = await handle_view_calendar_callback(update, context)
        assert result is False
        assert context.user_data["calview"]["tok"]["month"] == 9
        update.callback_query.edit_message_text.assert_awaited_once()

    async def test_view_back_renders_calendar(self):
        from src.handlers.calendar import handle_view_calendar_callback

        state = {
            "title": "Pregled:",
            "marked": {},
            "year": 2026,
            "month": 8,
            "user_id": 1,
            "_action": "back",
        }
        update, context = self._make_ctx(state)
        result = await handle_view_calendar_callback(update, context)
        assert result is False
        update.callback_query.edit_message_text.assert_awaited_once()

    async def test_view_day_sets_flag(self):
        from src.handlers.calendar import handle_view_calendar_callback

        state = {
            "title": "Pregled:",
            "marked": {},
            "year": 2026,
            "month": 8,
            "user_id": 1,
            "_action": "day:2026-08-15",
        }
        update, context = self._make_ctx(state)
        result = await handle_view_calendar_callback(update, context)
        assert result is True
        assert context.user_data["calview_day"] == "2026-08-15"

    async def test_view_text_sets_flag(self):
        from src.handlers.calendar import handle_view_calendar_callback

        state = {
            "title": "Pregled:",
            "marked": {},
            "year": 2026,
            "month": 8,
            "user_id": 1,
            "_action": "text",
        }
        update, context = self._make_ctx(state)
        result = await handle_view_calendar_callback(update, context)
        assert result is True
        assert context.user_data["calview_text"] is True

    async def test_view_close_clears(self):
        from src.handlers.calendar import handle_view_calendar_callback

        state = {
            "title": "Pregled:",
            "marked": {},
            "year": 2026,
            "month": 8,
            "user_id": 1,
            "_action": "close",
        }
        update, context = self._make_ctx(state)
        result = await handle_view_calendar_callback(update, context)
        assert result is False
        assert "tok" not in context.user_data["calview"]
        update.callback_query.edit_message_text.assert_awaited_once_with("Zatvoreno.")

    async def test_view_expired_session(self):
        from src.handlers.calendar import handle_view_calendar_callback

        update = MagicMock()
        update.callback_query.data = "calv:tok:noop"
        update.callback_query.answer = AsyncMock()
        update.effective_user.id = 1
        context = MagicMock()
        context.user_data = {"calview": {}}
        await handle_view_calendar_callback(update, context)
        update.callback_query.answer.assert_awaited_with("Sesija pregleda je istekla.")

    async def test_route_view_dispatches_day_detail(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_view_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calview_day": "2026-08-15"}
        with (
            patch.object(cal, "handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_overrides._handle_override_detail",
                new_callable=AsyncMock,
            ) as mock_detail,
        ):
            await route_view_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_detail.assert_awaited_once_with(update, context, "2026-08-15")

    async def test_route_view_dispatches_text_list(self):
        from src.handlers import calendar as cal
        from src.handlers.calendar import route_view_calendar_callback

        update = MagicMock()
        context = MagicMock()
        context.user_data = {"calview_text": True}
        with (
            patch.object(cal, "handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal,
            patch(
                "src.handlers.schedule_overrides._handle_override_text_list",
                new_callable=AsyncMock,
            ) as mock_list,
        ):
            await route_view_calendar_callback(update, context)
        mock_cal.assert_awaited_once_with(update, context)
        mock_list.assert_awaited_once_with(update, context)
