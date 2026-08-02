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
