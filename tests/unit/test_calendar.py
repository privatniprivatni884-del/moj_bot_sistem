from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.calendar import _build_month_view, handle_calendar_callback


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
