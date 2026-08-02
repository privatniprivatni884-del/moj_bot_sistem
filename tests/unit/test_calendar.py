from datetime import date

from src.handlers.calendar import _build_month_view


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
