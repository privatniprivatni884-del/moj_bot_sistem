from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from telegram import Message, Update, User

from src.decorators.owner_check import require_owner
from src.handlers.services import cmd_add_service, cmd_list_services, cmd_remove_service
from src.models.child import UnmetDemand


def _make_owner_result(owner_id: int = 1):
    owner = MagicMock()
    owner.id = owner_id
    r = MagicMock()
    r.scalar_one_or_none.return_value = owner
    return r


def _make_session(*execute_results):
    cm = AsyncMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=execute_results)
    session.add = MagicMock()
    cm.__aenter__.return_value = session
    return cm, session


def _make_unmet_result(demands: list | None = None):
    r = MagicMock()
    r.scalars.return_value.all.return_value = demands or []
    return r


def _make_update(user_id: int, text: str, args: list[str]) -> tuple[MagicMock, MagicMock]:
    msg = MagicMock(spec=Message)
    msg.text = text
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


class TestCmdAddService:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, text="/dodaj_usluga", args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_add_service)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_requires_at_least_3_args(self):
        update, context = _make_update(user_id=5718409587, text="/dodaj_usluga", args=["Test"])
        await cmd_add_service(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /dodaj_uslugu" in msg
        assert "Primer: /dodaj_uslugu" in msg

    async def test_rejects_invalid_duration(self):
        update, context = _make_update(
            user_id=5718409587, text="/dodaj_usluga", args=["Test", "abc", "10"]
        )
        await cmd_add_service(update, context)
        update.message.reply_text.assert_awaited_once_with("Trajanje mora biti broj (u minutima).")

    async def test_rejects_invalid_price(self):
        update, context = _make_update(
            user_id=5718409587, text="/dodaj_usluga", args=["Test", "30", "abc"]
        )
        await cmd_add_service(update, context)
        update.message.reply_text.assert_awaited_once_with("Cena mora biti broj.")

    async def test_rejects_duplicate_name(self):
        owner_r = _make_owner_result(1)
        dup_r = MagicMock()
        dup_r.scalar_one_or_none.return_value = MagicMock()

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(dup_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]

        update, context = _make_update(
            user_id=5718409587, text="/dodaj_usluga", args=["Šišanje", "30", "15"]
        )
        context.bot_data["_sessionmaker"] = sm

        await cmd_add_service(update, context)
        update.message.reply_text.assert_awaited_once_with("Usluga 'Šišanje' već postoji.")

    async def test_adds_service_successfully(self):
        owner_r = _make_owner_result(1)
        dup_r = MagicMock()
        dup_r.scalar_one_or_none.return_value = None
        unmet_r = _make_unmet_result()

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(dup_r)
        cm3, s3 = _make_session(unmet_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2, cm3]

        update, context = _make_update(
            user_id=5718409587,
            text="/dodaj_usluga",
            args=["Farbanje", "60", "35", "Složeno farbanje"],
        )
        context.bot_data["_sessionmaker"] = sm

        await cmd_add_service(update, context)
        s2.add.assert_called_once()
        svc = s2.add.call_args[0][0]
        assert svc.name == "Farbanje"
        assert svc.duration_minutes == 60
        assert svc.price == 35
        assert svc.description == "Složeno farbanje"
        s2.commit.assert_awaited_once()
        s3.commit.assert_awaited_once()
        update.message.reply_text.assert_awaited_once()
        msg = update.message.reply_text.call_args[0][0]
        assert "Usluga dodata" in msg
        assert "Obavešteno" not in msg

    async def test_add_service_reply_includes_id(self):
        owner_r = _make_owner_result(1)
        dup_r = MagicMock()
        dup_r.scalar_one_or_none.return_value = None
        unmet_r = _make_unmet_result()

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(dup_r)
        cm3, s3 = _make_session(unmet_r)

        async def _commit_populates_id():
            s2.add.call_args[0][0].id = 42

        s2.commit = AsyncMock(side_effect=_commit_populates_id)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2, cm3]

        update, context = _make_update(
            user_id=5718409587, text="/dodaj_usluga", args=["Farbanje", "60", "35"]
        )
        context.bot_data["_sessionmaker"] = sm

        await cmd_add_service(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "(ID: 42)" in msg

    async def test_adds_service_auto_notifies_interested(self):
        owner_r = _make_owner_result(1)
        dup_r = MagicMock()
        dup_r.scalar_one_or_none.return_value = None

        demand = MagicMock(spec=UnmetDemand)
        demand.client_telegram_id = 12345
        demand.is_notified = False
        unmet_r = _make_unmet_result([demand])

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(dup_r)
        cm3, s3 = _make_session(unmet_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2, cm3]

        update, context = _make_update(
            user_id=5718409587, text="/dodaj_usluga", args=["Masaža", "60", "1500"]
        )
        context.bot_data["_sessionmaker"] = sm
        context.bot.send_message = AsyncMock()

        await cmd_add_service(update, context)
        context.bot.send_message.assert_awaited_once_with(
            chat_id=12345,
            text="Dobra vest! Salon sada nudi Masaža.\nZakažite termin: /start",
        )
        assert demand.is_notified is True
        s3.commit.assert_awaited_once()
        msg = update.message.reply_text.call_args[0][0]
        assert "Obavešteno 1" in msg


class TestCmdRemoveService:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, text="/obrisi_usluga", args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_remove_service)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_requires_id_arg(self):
        update, context = _make_update(user_id=5718409587, text="/obrisi_usluga", args=[])
        await cmd_remove_service(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /obrisi_usluga" in msg
        assert "Primer: /obrisi_usluga" in msg

    async def test_rejects_non_numeric_id(self):
        update, context = _make_update(user_id=5718409587, text="/obrisi_usluga", args=["abc"])
        await cmd_remove_service(update, context)
        update.message.reply_text.assert_awaited_once_with("ID mora biti broj.")

    async def test_removes_service(self):
        owner_r = _make_owner_result(1)

        service = MagicMock()
        service.name = "Test usluga"
        svc_r = MagicMock()
        svc_r.scalar_one_or_none.return_value = service

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(svc_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]

        update, context = _make_update(user_id=5718409587, text="/obrisi_usluga", args=["42"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_remove_service(update, context)
        assert service.is_active is False
        s2.commit.assert_awaited_once()
        update.message.reply_text.assert_awaited_once_with("Usluga 'Test usluga' je obrisana.")

    async def test_not_found(self):
        owner_r = _make_owner_result(1)
        svc_r = MagicMock()
        svc_r.scalar_one_or_none.return_value = None

        cm1, _ = _make_session(owner_r)
        cm2, s2 = _make_session(svc_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]

        update, context = _make_update(user_id=5718409587, text="/obrisi_usluga", args=["99"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_remove_service(update, context)
        update.message.reply_text.assert_awaited_once_with("Usluga nije pronađena.")


class TestCmdListServices:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999, text="/lista_usluga", args=[])
        context.bot_data["_sessionmaker"] = None
        await require_owner(cmd_list_services)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_no_db(self):
        update, context = _make_update(user_id=5718409587, text="/lista_usluga", args=[])
        context.bot_data["_sessionmaker"] = None
        await cmd_list_services(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    async def test_owner_not_found(self):
        owner_r = MagicMock()
        owner_r.scalar_one_or_none.return_value = None
        cm1, _ = _make_session(owner_r)
        sm = MagicMock()
        sm.side_effect = [cm1]
        update, context = _make_update(user_id=5718409587, text="/lista_usluga", args=[])
        context.bot_data["_sessionmaker"] = sm
        await cmd_list_services(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen u bazi."
        )

    async def test_shows_empty_message(self):
        owner_r = _make_owner_result(1)
        svcs_r = MagicMock()
        svcs_r.scalars.return_value.all.return_value = []

        cm1, _ = _make_session(owner_r)
        cm2, _ = _make_session(svcs_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]

        update, context = _make_update(user_id=5718409587, text="/lista_usluga", args=[])
        context.bot_data["_sessionmaker"] = sm

        await cmd_list_services(update, context)
        update.message.reply_text.assert_awaited_once_with("Nema aktivnih usluga.")

    async def test_lists_services(self):
        owner_r = _make_owner_result(1)

        svc = MagicMock()
        svc.id = 3
        svc.name = "Šišanje"
        svc.duration_minutes = 30
        svc.price = 15.0
        svcs_r = MagicMock()
        svcs_r.scalars.return_value.all.return_value = [svc]

        cm1, _ = _make_session(owner_r)
        cm2, _ = _make_session(svcs_r)

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]

        update, context = _make_update(user_id=5718409587, text="/lista_usluga", args=[])
        context.bot_data["_sessionmaker"] = sm

        await cmd_list_services(update, context)
        msg = update.message.reply_text.call_args[0][0]
        assert "Aktivne usluge" in msg
        assert "Šišanje" in msg
        assert "ID: 3" in msg
        assert "30 min" in msg
        assert "15 RSD" in msg
