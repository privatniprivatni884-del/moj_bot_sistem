from datetime import date
from unittest.mock import AsyncMock, MagicMock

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
