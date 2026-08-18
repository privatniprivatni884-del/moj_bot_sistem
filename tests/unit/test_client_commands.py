from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

from telegram import Message, Update, User

from src.decorators.owner_check import require_owner
from src.handlers.client_commands import (
    cmd_client,
    cmd_client_search,
    cmd_mark_arrival,
    cmd_my_clients,
)
from src.models.child import Appointment, ClientHistory


def _make_owner_result(owner_id: int = 1):
    owner = MagicMock()
    owner.id = owner_id
    r = MagicMock()
    r.scalar_one_or_none.return_value = owner
    return r


def _make_cm(session):
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return cm


def _make_update(user_id: int, args: list[str]) -> tuple[MagicMock, MagicMock]:
    msg = MagicMock(spec=Message)
    msg.reply_text = AsyncMock()
    user = MagicMock(spec=User)
    user.id = user_id
    update = MagicMock(spec=Update)
    update.effective_user = user
    update.message = msg
    context = MagicMock()
    context.args = args
    context.bot_data = {"_bot_id": "frizer-e276ed25", "_sessionmaker": MagicMock()}
    return update, context


class TestCmdClient:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_client)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_db_not_available(self):
        update, context = _make_update(user_id=5718409587, args=["12345"])
        context.bot_data["_sessionmaker"] = None
        await cmd_client(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    async def test_owner_not_found(self):
        owner_r = MagicMock()
        owner_r.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=owner_r)
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm]
        update, context = _make_update(user_id=5718409587, args=["12345"])
        context.bot_data["_sessionmaker"] = sm
        await cmd_client(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_non_owner_with_args_rejected(self):
        update, context = _make_update(user_id=999, args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_client)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_requires_id_arg(self):
        update, context = _make_update(user_id=5718409587, args=[])
        await cmd_client(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /klijent" in msg
        assert "Primer: /klijent" in msg

    async def test_lookup_by_name(self):
        ch = ClientHistory(
            owner_id=1,
            client_telegram_id=12345,
            client_name="Marko",
            total_visits=5,
            total_spent=75.0,
            first_visit=datetime(2026, 1, 15),
            last_visit=datetime(2026, 7, 20, 14, 30),
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalars.return_value.all.return_value = [ch]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Marko"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "Telegram ID: 12345" in text

    async def test_lookup_by_name_with_spaces(self):
        ch = ClientHistory(
            owner_id=1,
            client_telegram_id=999,
            client_name="Marko Markovic",
            total_visits=2,
            total_spent=30.0,
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalars.return_value.all.return_value = [ch]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Marko", "Markovic"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Marko Markovic" in text

    async def test_shows_client_info(self):
        ch = ClientHistory(
            owner_id=1,
            client_telegram_id=12345,
            client_name="Marko",
            total_visits=5,
            total_spent=75.0,
            first_visit=datetime(2026, 1, 15),
            last_visit=datetime(2026, 7, 20, 14, 30),
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalars.return_value.all.return_value = [ch]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)

        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["12345"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "5" in text
        assert "75 RSD" in text

    async def test_not_found(self):
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalars.return_value.all.return_value = []

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["99999"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)
        update.message.reply_text.assert_awaited_once_with("Klijent nije pronađen.")

    async def test_multiple_matches_shows_disambiguation_list(self):
        first = ClientHistory(
            owner_id=1,
            client_telegram_id=10001,
            client_name="Marko",
            total_visits=3,
            total_spent=45.0,
        )
        second = ClientHistory(
            owner_id=1,
            client_telegram_id=10002,
            client_name="Marko",
            total_visits=7,
            total_spent=120.0,
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalars.return_value.all.return_value = [first, second]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Marko"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Pronađeno više klijenata" in text
        assert "1. Marko (ID: 10001)" in text
        assert "2. Marko (ID: 10002)" in text
        assert "Ukupno potrošeno" not in text


class TestCmdMyClients:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_my_clients)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_db_not_available(self):
        update, context = _make_update(user_id=5718409587, args=[])
        context.bot_data["_sessionmaker"] = None
        await cmd_my_clients(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    async def test_owner_not_found(self):
        owner_r = MagicMock()
        owner_r.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=owner_r)
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm]
        update, context = _make_update(user_id=5718409587, args=[])
        context.bot_data["_sessionmaker"] = sm
        await cmd_my_clients(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_shows_client_list(self):
        clients = [
            ClientHistory(
                owner_id=1, client_name="Ana", total_visits=3,
                total_spent=45.0, client_telegram_id=1001,
            ),
            ClientHistory(owner_id=1, client_name="Bojan", total_visits=1, total_spent=15.0),
        ]
        owner_r = _make_owner_result(1)
        list_r = MagicMock()
        list_r.scalars.return_value.all.return_value = clients

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, list_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=[])
        context.bot_data["_sessionmaker"] = sm

        await cmd_my_clients(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Ana" in text
        assert "Bojan" in text
        assert "45 RSD" in text
        assert "(ID: 1001)" in text
        assert "Bojan (ID:" not in text

    async def test_empty_list(self):
        owner_r = _make_owner_result(1)
        list_r = MagicMock()
        list_r.scalars.return_value.all.return_value = []

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, list_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=[])
        context.bot_data["_sessionmaker"] = sm

        await cmd_my_clients(update, context)
        update.message.reply_text.assert_awaited_once_with("Još uvek nema klijenata.")


class TestCmdMarkArrival:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, args=["42"])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_mark_arrival)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_requires_id_arg(self):
        update, context = _make_update(user_id=5718409587, args=[])
        await cmd_mark_arrival(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /oznaci_dolazak" in msg
        assert "Primer: /oznaci_dolazak" in msg

    async def test_rejects_non_numeric(self):
        update, context = _make_update(user_id=5718409587, args=["abc"])
        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("ID mora biti broj.")

    async def test_db_not_available(self):
        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = None
        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    async def test_owner_not_found(self):
        owner_r = MagicMock()
        owner_r.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=owner_r)
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm]
        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = sm
        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_appointment_not_found(self):
        owner_r = _make_owner_result(1)
        apt_r = MagicMock()
        apt_r.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, apt_r])
        session.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [session, session]
        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = sm
        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("Termin nije pronađen.")

    async def test_marks_arrival(self):
        apt = MagicMock(spec=Appointment)
        apt.status = "confirmed"
        apt.appointment_date = MagicMock()
        apt.appointment_date.strftime.return_value = "21.07.2026"
        apt.start_time = MagicMock()
        apt.start_time.strftime.return_value = "10:00"

        owner_r = _make_owner_result(1)
        apt_r = MagicMock()
        apt_r.scalar_one_or_none.return_value = apt

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, apt_r])
        session.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [session, session]

        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_mark_arrival(update, context)
        assert apt.status == "completed"
        session.commit.assert_awaited()

    async def test_rejects_cancelled(self):
        apt = MagicMock(spec=Appointment)
        apt.status = "cancelled"

        owner_r = _make_owner_result(1)
        apt_r = MagicMock()
        apt_r.scalar_one_or_none.return_value = apt

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, apt_r])
        session.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [session, session]

        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("Termin je otkazan.")

    async def test_rejects_already_completed(self):
        apt = MagicMock(spec=Appointment)
        apt.status = "completed"

        owner_r = _make_owner_result(1)
        apt_r = MagicMock()
        apt_r.scalar_one_or_none.return_value = apt

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, apt_r])
        session.__aenter__.return_value = session
        sm = MagicMock()
        sm.side_effect = [session, session]

        update, context = _make_update(user_id=5718409587, args=["42"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_mark_arrival(update, context)
        update.message.reply_text.assert_awaited_once_with("Dolazak je već označen.")


class TestCmdClientSearch:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, args=["Marko"])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_client_search)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_db_not_available(self):
        update, context = _make_update(user_id=5718409587, args=["Marko"])
        context.bot_data["_sessionmaker"] = None
        await cmd_client_search(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    async def test_owner_not_found(self):
        owner_r = MagicMock()
        owner_r.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute = AsyncMock(return_value=owner_r)
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm]
        update, context = _make_update(user_id=5718409587, args=["Marko"])
        context.bot_data["_sessionmaker"] = sm
        await cmd_client_search(update, context)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_non_owner_with_args_rejected(self):
        update, context = _make_update(user_id=999, args=["Marko"])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_client_search)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_requires_search_term(self):
        update, context = _make_update(user_id=5718409587, args=[])
        await cmd_client_search(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /klijent_pretraga" in msg
        assert "Primer: /klijent_pretraga" in msg

    async def test_shows_matching_clients(self):
        clients = [
            ClientHistory(
                owner_id=1,
                client_name="Marko",
                total_visits=3,
                total_spent=45.0,
                client_telegram_id=123,
            ),
            ClientHistory(owner_id=1, client_name="Marija", total_visits=5, total_spent=75.0),
        ]
        owner_r = _make_owner_result(1)
        search_r = MagicMock()
        search_r.scalars.return_value.all.return_value = clients

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, search_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Mar"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client_search(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "Marija" in text
        assert "45 RSD" in text
        assert "Marko (ID: 123)" in text
        assert "Marija (ID:" not in text
        assert "@123" not in text

    async def test_no_results(self):
        owner_r = _make_owner_result(1)
        search_r = MagicMock()
        search_r.scalars.return_value.all.return_value = []

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, search_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Nepostojeći"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client_search(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Nema klijenata" in text
