from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.ext.asyncio import AsyncSession

from src.handlers.appointment_calendar import (
    handle_appointment_calendar_open,
    handle_appointment_day_detail,
    start_appointment_calendar,
)
from src.handlers.calendar import start_view_calendar


def _make_session(rows):
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session = MagicMock(spec=AsyncSession)
    session.execute = AsyncMock(return_value=result)
    return session


def _make_sessionmaker(session):
    sm = MagicMock()
    sm.return_value.__aenter__.return_value = session
    return sm


def _make_apt(
    day,
    status="confirmed",
    id=1,
    start=time(10, 0),
    end=time(10, 30),
    client="Pera Peric",
    employee_id=1,
):
    apt = MagicMock()
    apt.id = id
    apt.appointment_date = day
    apt.status = status
    apt.start_time = start
    apt.end_time = end
    apt.client_name = client
    apt.employee_id = employee_id
    return apt


def _make_context(session):
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {"_sessionmaker": _make_sessionmaker(session), "_owner_db_id": 1}
    return context


def _make_update_callback():
    update = MagicMock()
    update.message = None
    update.effective_user.id = 1
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    return update


async def test_start_view_calendar_stores_view_type():
    update = MagicMock()
    update.effective_user.id = 1
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    await start_view_calendar(
        update,
        context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    token = context.user_data["calview_token"]
    assert context.user_data["calview"][token]["view_type"] == "appointments"


async def test_start_view_calendar_renders_via_callback_when_no_message():
    update = MagicMock()
    update.effective_user.id = 1
    update.message = None
    update.callback_query.edit_message_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    await start_view_calendar(
        update,
        context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    update.callback_query.edit_message_text.assert_awaited_once()
    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "potvrđeni" in text


async def test_start_view_calendar_appointments_legend():
    update = MagicMock()
    update.effective_user.id = 1
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    await start_view_calendar(update, context, marked={}, view_type="appointments")

    text = update.message.reply_text.call_args[0][0]
    assert "potvrđeni" in text
    assert "završeni" in text


async def test_start_appointment_calendar_mark_priority():
    d_conf = date.today().replace(day=10)
    d_comp = date.today().replace(day=20)
    d_cancel = date.today().replace(day=21)
    session = _make_session(
        [
            _make_apt(d_conf, "confirmed", id=1),
            _make_apt(d_conf, "completed", id=2),
            _make_apt(d_comp, "completed", id=3),
            _make_apt(d_cancel, "cancelled", id=4),
        ]
    )
    update = _make_update_callback()
    context = _make_context(session)

    await start_appointment_calendar(update, context)

    token = context.user_data["calview_token"]
    marked = context.user_data["calview"][token]["marked"]
    assert marked[d_conf] == "🔴"
    assert marked[d_comp] == "🟢"
    assert marked[d_cancel] == "⚪"
    assert context.user_data["calview"][token]["view_type"] == "appointments"


async def test_start_appointment_calendar_no_db_callback_shape():
    update = _make_update_callback()
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await start_appointment_calendar(update, context)

    update.callback_query.edit_message_text.assert_awaited_once_with(
        "Greška: baza nije dostupna."
    )


async def test_start_appointment_calendar_no_db_message_shape():
    update = MagicMock()
    update.callback_query = None
    update.message = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await start_appointment_calendar(update, context)

    update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")


async def test_appointment_day_detail_renders_rows():
    d = date(2026, 8, 15)
    apts = [
        _make_apt(d, "confirmed", id=7),
        _make_apt(d, "completed", id=8, start=time(12, 0), end=time(12, 30)),
    ]
    emp = MagicMock()
    emp.id = 1
    emp.name = "Ana Jovanovic"
    apt_result = MagicMock()
    apt_result.scalars.return_value.all.return_value = apts
    emp_result = MagicMock()
    emp_result.scalars.return_value.all.return_value = [emp]
    session = MagicMock(spec=AsyncSession)
    session.execute = AsyncMock(side_effect=[apt_result, emp_result])
    context = _make_context(session)
    context.user_data = {"calview_token": "tok"}
    update = _make_update_callback()

    await handle_appointment_day_detail(update, context, "2026-08-15")

    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "15.08.2026" in text
    assert "Pera Peric" in text
    assert "Ana Jovanovic" in text
    kb = update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data.startswith("edit_sel:") for b in flat)
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


async def test_appointment_day_detail_empty_day():
    session = _make_session([])
    context = _make_context(session)
    context.user_data = {"calview_token": "tok"}
    update = _make_update_callback()

    await handle_appointment_day_detail(update, context, "2026-08-16")

    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "Nema termina za ovaj dan." in text
    kb = update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


async def test_appointment_day_detail_no_db():
    context = MagicMock()
    context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}
    update = _make_update_callback()

    await handle_appointment_day_detail(update, context, "2026-08-15")

    update.callback_query.edit_message_text.assert_awaited_once_with(
        "Greška: baza nije dostupna."
    )


async def test_appointment_day_detail_invalid_date():
    session = _make_session([])
    context = _make_context(session)
    update = _make_update_callback()

    await handle_appointment_day_detail(update, context, "not-a-date")

    update.callback_query.edit_message_text.assert_awaited_once_with("Neispravan datum.")


async def test_handle_appointment_calendar_open():
    session = _make_session([])
    context = _make_context(session)
    update = _make_update_callback()

    await handle_appointment_calendar_open(update, context)

    update.callback_query.answer.assert_awaited_once()
    token = context.user_data["calview_token"]
    assert context.user_data["calview"][token]["view_type"] == "appointments"
    update.callback_query.edit_message_text.assert_awaited_once()


async def test_route_view_dispatches_appointment_day_detail():
    from src.handlers import calendar as cal
    from src.handlers.calendar import route_view_calendar_callback

    update = MagicMock()
    context = MagicMock()
    context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_day": "2026-08-15",
    }
    with (
        patch.object(cal, "handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal,
        patch(
            "src.handlers.appointment_calendar.handle_appointment_day_detail",
            new_callable=AsyncMock,
        ) as mock_detail,
    ):
        await route_view_calendar_callback(update, context)
    mock_cal.assert_awaited_once_with(update, context)
    mock_detail.assert_awaited_once_with(update, context, "2026-08-15")


async def test_route_view_appointments_text_restarts_calendar():
    from src.handlers import calendar as cal
    from src.handlers.calendar import route_view_calendar_callback

    update = MagicMock()
    context = MagicMock()
    context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_text": True,
    }
    with (
        patch.object(cal, "handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal,
        patch(
            "src.handlers.appointment_calendar.start_appointment_calendar",
            new_callable=AsyncMock,
        ) as mock_start,
    ):
        await route_view_calendar_callback(update, context)
    mock_cal.assert_awaited_once_with(update, context)
    mock_start.assert_awaited_once_with(update, context)
