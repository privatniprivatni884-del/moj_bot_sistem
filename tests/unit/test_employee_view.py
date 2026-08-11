from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.guidance_employee_view import (
    handle_edit_profile,
    show_employee_profile,
    show_employee_schedule,
)


def _worker(is_owner: bool = False, name: str = "Ana", eid: int = 5) -> MagicMock:
    w = MagicMock()
    w.id = eid
    w.name = name
    w.is_owner_as_worker = is_owner
    return w


def _session() -> AsyncMock:
    svc1 = MagicMock()
    svc1.name = "Šišanje"
    svc1.duration_minutes = 30
    svc2 = MagicMock()
    svc2.name = "Brada"
    svc2.duration_minutes = 15
    sched = MagicMock()
    sched.day_of_week = 0
    sched.start_time = "09:00"
    sched.end_time = "17:00"

    session = AsyncMock()
    session.__aenter__.return_value = session

    def _side(stmt):
        res = MagicMock()
        s = str(stmt)
        if "employee_services" in s or "FROM services" in s:
            res.scalars.return_value.all.return_value = [svc1, svc2]
        elif "employee_schedules" in s:
            res.scalars.return_value.all.return_value = [sched]
        else:
            res.scalars.return_value.all.return_value = []
        return res

    session.execute = AsyncMock(side_effect=_side)
    return session


def _buttons(markup) -> list[tuple[str, str]]:
    return [
        (b.text, b.callback_data) for row in markup.inline_keyboard for b in row
    ]


def _make_update(tg_id: int = 987654321) -> MagicMock:
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    update.effective_user.id = tg_id
    return update


def _make_context(session) -> MagicMock:
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(return_value=session)}
    return context


async def test_employee_profile_shows_full_info():
    session = _session()
    update = _make_update()
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker()),
    ):
        await show_employee_profile(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "Ana" in text
    assert "Telegram ID" in text
    assert "987654321" in text
    assert "Šišanje" in text
    assert "Brada" in text
    assert "30min" in text
    assert "Raspored" in text
    assert "(koristi se globalni raspored)" not in text
    assert "pon: 09:00 — 17:00" in text

    kwargs = update.message.reply_text.call_args[1]
    buttons = _buttons(kwargs["reply_markup"])
    assert ("❌ Zatvori", "sub:close") in buttons
    assert not any("Izmeni profil" in text for text, _ in buttons)


async def test_employee_profile_owner_as_worker_badge():
    session = _session()
    update = _make_update(tg_id=8855637769)
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker(is_owner=True, name="Vlasnik")),
    ):
        await show_employee_profile(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "Vlasnik" in text
    assert "👑 Vlasnik (radnički mod)" in text
    assert "Telegram ID" in text
    assert "8855637769" in text
    assert "Šišanje" in text
    assert "Brada" in text

    kwargs = update.message.reply_text.call_args[1]
    buttons = _buttons(kwargs["reply_markup"])
    assert ("❌ Zatvori", "sub:close") in buttons
    assert not any("Izmeni profil" in text for text, _ in buttons)


async def test_employee_profile_hides_edit_button_when_disabled():
    session = _session()
    update = _make_update()
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker()),
    ):
        await show_employee_profile(update, context)

    kwargs = update.message.reply_text.call_args[1]
    buttons = _buttons(kwargs["reply_markup"])
    labels = [text for text, _ in buttons]
    assert labels == ["❌ Zatvori"]


async def test_employee_profile_shows_edit_button_when_enabled():
    session = _session()
    update = _make_update()
    context = _make_context(session)
    with (
        patch(
            "src.handlers.guidance_employee_view._resolve_worker_identity",
            new=AsyncMock(return_value=_worker()),
        ),
        patch("src.handlers.guidance_employee_view.EDIT_PROFILE_ENABLED", True),
    ):
        await show_employee_profile(update, context)

    kwargs = update.message.reply_text.call_args[1]
    buttons = _buttons(kwargs["reply_markup"])
    assert ("✏️ Izmeni profil", "edit_profile") in buttons
    assert ("❌ Zatvori", "sub:close") in buttons


async def test_employee_profile_no_sessionmaker():
    update = _make_update()
    context = MagicMock()
    context.bot_data = {}
    await show_employee_profile(update, context)
    update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.")


async def test_employee_profile_unrecognized_worker():
    session = _session()
    update = _make_update()
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=None),
    ):
        await show_employee_profile(update, context)
    update.message.reply_text.assert_awaited_once_with(
        "Niste prepoznati kao zaposleni."
    )


async def test_employee_profile_no_services():
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    update = _make_update()
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker()),
    ):
        await show_employee_profile(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "(nema definisanih usluga)" in text
    assert "(koristi se globalni raspored)" in text


async def test_employee_profile_owner_uses_global_schedule():
    session = _session()
    update = _make_update(tg_id=8855637769)
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker(is_owner=True, name="Vlasnik")),
    ):
        await show_employee_profile(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "(koristi se globalni raspored)" in text


async def test_handle_edit_profile_answers_callback():
    update = MagicMock()
    update.callback_query.answer = AsyncMock()
    await handle_edit_profile(update, MagicMock())
    update.callback_query.answer.assert_awaited_once_with("Izmena profila dolazi uskoro.")


async def test_employee_schedule_has_close_button():
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    update = _make_update()
    context = _make_context(session)
    with patch(
        "src.handlers.guidance_employee_view._resolve_worker_identity",
        new=AsyncMock(return_value=_worker(is_owner=False)),
    ):
        await show_employee_schedule(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "globalni" in text
    kwargs = update.message.reply_text.call_args[1]
    buttons = _buttons(kwargs["reply_markup"])
    assert ("❌ Zatvori", "sub:close") in buttons
