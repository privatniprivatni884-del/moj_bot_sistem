from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from telegram import Update

import src.handlers.booking.booking_notifications as booking_notifications
from src.handlers.booking.queries import _get_available_slots
from src.models.child import Appointment, ClientHistory

_counter = iter(range(1, 10_000))


def _next_id() -> int:
    return next(_counter)


def _cb_update(ns, data: str, user_id: int = 777111, chat_id: int = 100555) -> Update:
    payload = {
        "update_id": _next_id(),
        "callback_query": {
            "id": f"cb{_next_id()}",
            "from": {"id": user_id, "is_bot": False, "first_name": "Klijent"},
            "chat_instance": "ci1",
            "data": data,
            "message": {
                "message_id": _next_id(),
                "date": 1700000000,
                "chat": {"id": chat_id, "type": "private", "first_name": "Klijent"},
                "from": {
                    "id": ns.bot.id,
                    "is_bot": True,
                    "first_name": "TestBot",
                    "username": ns.bot.username,
                },
            },
        },
    }
    return Update.de_json(payload, ns.bot)


def _mk_ctx(ns) -> SimpleNamespace:
    return SimpleNamespace(bot=ns.bot, bot_data=dict(ns.app.bot_data), user_data={})


async def _first_slot(ns, day: date) -> str:
    ctx = _mk_ctx(ns)
    ctx.user_data["selected_service"] = ns.cfg.bot.services[0]
    slots = await _get_available_slots(ns.cfg, day, ctx)
    assert slots, f"Nema slotova za {day}"
    t = slots[0].start
    return f"{t.hour:02d}:{t.minute:02d}:{t.second:02d}"


async def _run_wizard(ns, day: date, slot_data: str) -> None:
    for data in ("svc:0", f"date:{day.isoformat()}", f"slot:{slot_data}", "book_confirm"):
        await ns.app.process_update(_cb_update(ns, data))


@pytest.mark.asyncio
async def test_booking_wizard_creates_appointment_and_sends_ics(seed_child, monkeypatch):
    ns = seed_child
    event_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(booking_notifications, "send_event_to_father", event_mock)

    day = date.today() + timedelta(days=1)
    slot_data = await _first_slot(ns, day)

    await _run_wizard(ns, day, slot_data)

    async with ns.app.bot_data["_sessionmaker"]() as session:
        appts = (
            (
                await session.execute(
                    select(Appointment).where(Appointment.status == "confirmed")
                )
            )
            .scalars()
            .all()
        )
        history = (await session.execute(select(ClientHistory))).scalars().all()
    assert len(appts) == 1
    a = appts[0]
    assert a.client_telegram_id == 777111
    assert a.appointment_date == day
    assert a.start_time.strftime("%H:%M:%S") == slot_data
    assert a.cancellation_code
    assert a.service_id == ns.ids["service"]
    assert a.employee_id == ns.ids["employee"]
    assert len(history) == 1

    texts = [c.kwargs.get("text", "") for c in ns.bot.edit_message_text.call_args_list]
    assert any("Termin uspešno zakazan" in t for t in texts)

    docs = [c.kwargs for c in ns.bot.send_document.call_args_list]
    assert docs, "ICS dokument nije poslat"
    first = docs[0]
    assert first["document"].filename == "termin.ics"
    content = first["document"].input_file_content
    assert b"BEGIN:VCALENDAR" in content
    assert "\u0160i\u0161anje".encode() in content

    sent_chat_ids = [c.kwargs.get("chat_id") for c in ns.bot.send_message.call_args_list]
    assert ns.cfg.bot.owner_id in sent_chat_ids
    assert 888777 in sent_chat_ids  # zaposleni takođe dobija notifikaciju

    emp_docs = [
        c.kwargs
        for c in ns.bot.send_document.call_args_list
        if c.kwargs.get("chat_id") == 888777
    ]
    assert emp_docs and b"BEGIN:VCALENDAR" in emp_docs[0]["document"].input_file_content

    event_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_duplicate_slot_booking_rejected(seed_child, monkeypatch):
    ns = seed_child
    event_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(booking_notifications, "send_event_to_father", event_mock)
    day = date.today() + timedelta(days=2)
    slot_data = await _first_slot(ns, day)

    await _run_wizard(ns, day, slot_data)
    ns.bot.reset_mock()

    # ISTI slot eksplicitno — selekcija ne validira zauzeće, tek confirm odbija:
    await _run_wizard(ns, day, slot_data)

    texts = [c.kwargs.get("text", "") for c in ns.bot.edit_message_text.call_args_list]
    assert any("Već imate zakazan termin" in t for t in texts)

    async with ns.app.bot_data["_sessionmaker"]() as session:
        appts = (
            (
                await session.execute(
                    select(Appointment).where(Appointment.status == "confirmed")
                )
            )
            .scalars()
            .all()
        )
    assert len(appts) == 1
    # tačno jedan event (iz prve, uspešne rezervacije) — odbijenica ne dodaje drugi:
    event_mock.assert_awaited_once()
