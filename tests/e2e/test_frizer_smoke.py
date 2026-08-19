"""E2E smoke test za frizer bot.

Pokrece prave handle-re kroz kod (bez pravog Telegrama) i proverava tokove:
health, start, usluge, /import meni, promocije, neradni dan, booking,
export, zaposleni, zakazivanje, blacklist i import iz fajla.

Zahteva pravu bazu (Postgres iz .env / DB_PASSWORD) — preskace se
automatski ako baza nije dostupna.
"""

from __future__ import annotations

import os
from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import load_config
from src.database import get_sessionmaker
from src.models.child import Service

BOT_ID = os.environ.get("BOT_ID", "")
if not BOT_ID:
    # conftest skip-uje pre def_ora; ovde samo zaštita od AI import pogreške
    BOT_ID = ""
OWNER_ID = 5718409587


def _make_update(owner_id=OWNER_ID, text="", args=None, cb_data=None):
    update = MagicMock()
    update.effective_user = MagicMock()
    update.effective_user.id = owner_id
    update.effective_user.full_name = "Test Vlasnik"
    update.effective_user.first_name = "Test"
    update.message = AsyncMock()
    update.message.text = text
    update.callback_query = None
    update.effective_chat = MagicMock()
    update.effective_chat.id = 12345
    if cb_data:
        update.callback_query = AsyncMock()
        update.callback_query.data = cb_data
        update.callback_query.answer = AsyncMock()
        update.callback_query.edit_message_text = AsyncMock()
    return update


def _make_context(bot_data):
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = bot_data
    ctx.user_data = {}
    ctx.bot = MagicMock()
    ctx.bot.send_document = AsyncMock()
    ctx.bot.send_message = AsyncMock()
    return ctx


def _get_bot_data():
    cfg = load_config(BOT_ID)
    sm = get_sessionmaker(cfg.database)
    return {"_bot_id": BOT_ID, "_sessionmaker": sm}


async def _db_available() -> bool:
    try:
        bot_data = _get_bot_data()
        async with bot_data["_sessionmaker"]() as session:
            from sqlalchemy import text

            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def _run_smoke() -> tuple[list[tuple[str, bool]], int, int]:
    results: list[tuple[str, bool]] = []

    def check(name, ok, detail=""):
        results.append((name, ok))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} {('— ' + detail) if detail else ''}")

    bot_data = _get_bot_data()

    # --- HEALTH ---
    from src.bot.child import health

    upd = _make_update()
    ctx = _make_context(bot_data)
    await health(upd, ctx)
    check("health komanda", upd.message.reply_text.call_args is not None)

    # --- START (vlasnik) ---
    from src.bot.child.handlers import start

    upd = _make_update()
    ctx = _make_context(bot_data)
    ctx.args = []
    await start(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("start (vlasnik)", "vlasnik" in txt.lower(), txt[:60])

    # --- DODAVANJE USLUGE ---
    from src.handlers.services import cmd_add_service

    upd = _make_update(text="/dodaj_usluga TestE2E 30 25")
    ctx = _make_context(bot_data)
    ctx.args = ["TestE2E", "30", "25"]
    await cmd_add_service(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("dodaj uslugu TestE2E", "TestE2E" in txt, txt[:60])

    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import select

        from src.services.currency import convert_to_base

        # cmd_add_service čuva cenu u base valuti — poredi preko convert_to_base
        cfg = load_config(BOT_ID)
        expected_price = await convert_to_base(25.0, cfg)
        r = await session.execute(select(Service).where(Service.name == "TestE2E"))
        svc = r.scalar_one_or_none()
        check(
            "usluga TestE2E u DB",
            svc is not None and abs(svc.price - expected_price) < 0.001,
        )

    # --- /lista_usluga ---
    from src.handlers.services import cmd_list_services

    upd = _make_update(text="/lista_usluga")
    ctx = _make_context(bot_data)
    await cmd_list_services(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("lista_usluga prikazuje TestE2E", "TestE2E" in txt and "Aktivne usluge" in txt, txt[:60])

    # --- /radni_dan pokrece kalendar ---
    from src.handlers.schedule_override import cmd_working_day

    upd = _make_update(text="/radni_dan")
    ctx = _make_context(bot_data)
    ctx.args = []
    await cmd_working_day(upd, ctx)
    check("radni_dan pokrece kalendar", ctx.user_data.get("calendar_action") == "working_day")

    # --- /neradni_period pokrece range kalendar ---
    from src.handlers.schedule_override import cmd_non_working_period

    upd = _make_update(text="/neradni_period")
    ctx = _make_context(bot_data)
    ctx.args = []
    await cmd_non_working_period(upd, ctx)
    cal_state = (ctx.user_data.get("calendar") or {}).get(ctx.user_data.get("calendar_token"))
    check(
        "neradni_period range kalendar",
        ctx.user_data.get("calendar_action") == "non_working_period"
        and cal_state is not None
        and cal_state["mode"] == "range"
        and cal_state["max_days"] == 2,
    )

    # --- /import meni ---
    from src.handlers.bulk_import import cmd_import

    upd = _make_update(text="/import")
    ctx = _make_context(bot_data)
    await cmd_import(upd, ctx)
    kb = upd.message.reply_text.call_args.kwargs.get("reply_markup")
    cbs = [b.callback_data for row in kb.inline_keyboard for b in row] if kb else []
    check(
        "import meni (3 tipa)",
        all(
            x in cbs
            for x in ["import_type_employees", "import_type_promotions", "import_type_services"]
        ),
        str(cbs),
    )

    # --- promocija wizard: /promocija (pocinje kalendar) ---
    from src.handlers.promotion import cmd_promotion

    upd = _make_update(text="/promocija Test E2E")
    ctx = _make_context(bot_data)
    ctx.args = ["Test", "E2E"]
    await cmd_promotion(upd, ctx)
    check("promocija pokrece kalendar", ctx.user_data.get("calendar_action") == "promo_period")

    # --- /neradni_dan (kalendar) ---
    from src.handlers.schedule_override import cmd_non_working_day

    upd = _make_update(text="/neradni_dan")
    ctx = _make_context(bot_data)
    await cmd_non_working_day(upd, ctx)
    check("neradni_dan pokrece kalendar", ctx.user_data.get("calendar_action") == "non_working_day")

    # --- /obrisi_promociju (lista) ---
    from src.handlers.promotion import cmd_remove_promotion

    upd = _make_update(text="/obrisi_promociju")
    ctx = _make_context(bot_data)
    with patch("src.handlers.promotion._get_owner_db_id", new=AsyncMock(return_value=1)):
        await cmd_remove_promotion(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("obrisi_promociju (lista)", "Promocije" in txt or "Nema promocija" in txt, txt[:60])

    # --- BOOKING: izbor usluge -> datum -> slot ---
    from src.handlers.booking.booking_core import handle_booking_callback

    cfg = load_config(BOT_ID)

    upd = _make_update(cb_data="svc:0")
    ctx = _make_context(bot_data)
    await handle_booking_callback(upd, ctx)
    svc_name = ctx.user_data.get("selected_service")
    svc_name = getattr(svc_name, "name", "?") if svc_name else "?"
    check("booking: izbor usluge", "selected_service" in ctx.user_data, svc_name)

    sched_days = {s.day_of_week for s in cfg.bot.schedule}
    d = date.today() + timedelta(days=1)
    while d.weekday() not in sched_days:
        d += timedelta(days=1)
    upd = _make_update(cb_data=f"date:{d.isoformat()}")
    ctx = _make_context(bot_data)
    ctx.user_data = {"selected_service": cfg.bot.services[0], "selected_employee_id": None}
    await handle_booking_callback(upd, ctx)
    check("booking: izbor datuma", "selected_date" in ctx.user_data, str(d))
    txt = (
        upd.callback_query.edit_message_text.call_args[0][0]
        if upd.callback_query.edit_message_text.call_args
        else ""
    )
    has_slots = "Dostupni termini" in txt or "Nema slobodnih" in txt
    check("booking: slotovi prikazani", has_slots, txt[:60])

    # --- EXPORT usluga i promocija ---
    from src.handlers.bulk_import import cmd_export

    upd = _make_update(text="/export usluge")
    ctx = _make_context(bot_data)
    ctx.args = ["usluge"]
    await cmd_export(upd, ctx)
    sent = upd.message.reply_document.call_args is not None
    check("export usluga", sent, "fajl poslat" if sent else "Nema usluga")

    upd = _make_update(text="/export promocije")
    ctx = _make_context(bot_data)
    ctx.args = ["promocije"]
    await cmd_export(upd, ctx)
    sent = upd.message.reply_document.call_args is not None
    check("export promocija", sent, "fajl poslat" if sent else "Nema promocija")

    # --- PROMOCIJA: kompletan wizard do sacuvane promocije ---
    from src.handlers.promotion import _save_promotion

    upd = _make_update(cb_data="promo_final_confirm")
    ctx = _make_context(bot_data)
    ctx.user_data["promo"] = {
        "title": "E2E Promo",
        "start_date": date(2026, 9, 1),
        "end_date": date(2026, 9, 30),
        "discount_type": "percent",
        "discount_value": 10.0,
        "service_ids": [],
    }
    await _save_promotion(upd, ctx)
    txt = (
        upd.callback_query.edit_message_text.call_args[0][0]
        if upd.callback_query.edit_message_text.call_args
        else ""
    )
    check("promocija sacuvana", "sačuvana" in txt or "Promocija" in txt, txt[:60])

    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import delete, select

        from src.models.child import Promotion, PromotionService

        r = await session.execute(select(Promotion).where(Promotion.title == "E2E Promo"))
        p = r.scalar_one_or_none()
        check("promocija u DB", p is not None)
        if p:
            await session.execute(
                delete(PromotionService).where(PromotionService.promotion_id == p.id)
            )
            await session.execute(delete(Promotion).where(Promotion.id == p.id))
            await session.commit()

    # --- ZAPOSLENI: dodavanje + poruka zaposlenom ---
    from src.handlers.employees import cmd_add_employee
    from src.models.child import Employee

    emp_tg = 999888777
    emp_name = "TestE2E_zap"
    upd = _make_update(text="/dodaj_zaposlenog")
    ctx = _make_context(bot_data)
    ctx.args = [emp_name, str(emp_tg)]
    ctx.bot.send_message = AsyncMock()
    ctx.bot.username = "TestBot"
    ctx.bot.first_name = "TestBot"
    await cmd_add_employee(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("zaposleni dodat", emp_name in txt, txt[:60])
    check(
        "poruka poslata zaposlenom",
        ctx.bot.send_message.await_count > 0,
        f"{ctx.bot.send_message.await_count} poruka",
    )

    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import delete, select

        from src.models.child import EmployeeSchedule, EmployeeService

        r = await session.execute(select(Employee).where(Employee.name == emp_name))
        e = r.scalar_one_or_none()
        check("zaposleni u DB", e is not None and e.telegram_id == emp_tg)
        if e:
            await session.execute(
                delete(EmployeeSchedule).where(EmployeeSchedule.employee_id == e.id)
            )
            await session.execute(
                delete(EmployeeService).where(EmployeeService.employee_id == e.id)
            )
            await session.execute(delete(Employee).where(Employee.id == e.id))
            await session.commit()

    # --- ZAKAZIVANJE: poruka "Novi termin" zaposlenom + vlasniku ---
    from src.handlers.booking.booking_notifications import _send_booking_notifications
    from src.services.scheduler import Slot

    upd = _make_update()
    upd.edit_message_text = AsyncMock()
    ctx = _make_context(bot_data)
    ctx.user_data = {"selected_location": ""}
    slot = Slot(date.today(), time(10, 0), time(10, 30))
    svc = MagicMock()
    svc.name = "Šišanje"
    svc.price = 15.0
    user = MagicMock()
    user.full_name = "Test Klijent"
    appt = MagicMock()
    appt.id = 1
    await _send_booking_notifications(
        upd,
        ctx,
        load_config(BOT_ID),
        slot,
        svc,
        user,
        "code123",
        5,
        None,
        emp_tg,
        appt,
        12345,
        15.0,
    )
    sent_msgs = ctx.bot.send_message.await_args_list
    chats = [c.kwargs.get("chat_id") for c in sent_msgs]
    texts = [c.kwargs.get("text", "") for c in sent_msgs]
    check("zakazivanje: poruka zaposlenom", emp_tg in chats, f"chats={chats}")
    check(
        "zakazivanje: poruka vlasniku", load_config(BOT_ID).bot.owner_id in chats, f"chats={chats}"
    )
    check("zakazivanje: tekst 'Novi termin'", any("Novi termin" in t for t in texts))

    # --- BLACKLIST: blokiraj / lista / odblokiraj ---
    from src.handlers.blacklist import cmd_block, cmd_list_blocked, cmd_unblock

    upd = _make_update(text="/blokiraj")
    ctx = _make_context(bot_data)
    ctx.args = ["123456789", "test razlog"]
    await cmd_block(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("blacklist: blokiraj", "blokiran" in txt.lower() or "123456789" in txt, txt[:60])

    upd = _make_update(text="/lista_blokiranih")
    ctx = _make_context(bot_data)
    await cmd_list_blocked(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("blacklist: lista", "123456789" in txt or "Nema" in txt, txt[:60])

    upd = _make_update(text="/odblokiraj")
    ctx = _make_context(bot_data)
    ctx.args = ["123456789"]
    await cmd_unblock(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("blacklist: odblokiraj", "odblokiran" in txt.lower() or "123456789" in txt, txt[:60])

    # --- SCHEDULE OVERRIDE: /neradni_dan sa datumom ---
    from src.handlers.schedule_override import cmd_non_working_day as cnd
    from src.models.child import Blacklist, ScheduleOverride

    future = date.today() + timedelta(days=10)
    while future.weekday() > 4:
        future += timedelta(days=1)
    upd = _make_update(text="/neradni_dan")
    ctx = _make_context(bot_data)
    ctx.args = [future.strftime("%Y-%m-%d"), "test"]
    await cnd(upd, ctx)
    txt = upd.message.reply_text.call_args[0][0] if upd.message.reply_text.call_args else ""
    check("neradni_dan sa datumom", "neradni" in txt.lower() or "označen" in txt.lower(), txt[:60])

    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import delete

        await session.execute(
            delete(ScheduleOverride).where(
                ScheduleOverride.owner_id == 1, ScheduleOverride.override_date == future
            )
        )
        await session.execute(delete(Blacklist).where(Blacklist.client_telegram_id == 123456789))
        await session.commit()
        check("cleanup override+blacklist", True)

    # --- IMPORT E2E: promocije preko fajla ---
    from src.handlers.bulk_import import handle_import_file

    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import delete, select

        from src.models.child import Promotion, PromotionService

        r = await session.execute(select(Service).where(Service.name == "Šišanje").limit(1))
        sis = r.scalar_one_or_none()

    if sis:
        upd = _make_update()
        doc = MagicMock()
        doc.file_name = "promo_e2e.csv"
        f = AsyncMock()
        f.download_as_bytearray.return_value = (
            "title,start_date,end_date,discount_type,discount_value,services\n"
            "E2E Import Promo,01.09.2027,30.09.2027,procenat,15,Šišanje".encode("utf-8")
        )
        doc.get_file = AsyncMock(return_value=f)
        upd.message.document = doc
        ctx = _make_context(bot_data)
        ctx.user_data["_import_type"] = "promotions"
        ctx.user_data["import_data"] = {}
        await handle_import_file(upd, ctx)
        has_import_data = "import_data" in ctx.user_data and ctx.user_data["import_data"].get(
            "rows"
        )
        rows = ctx.user_data["import_data"].get("rows", []) if has_import_data else []
        check("import promo: validacija prosla", len(rows) == 1, f"{len(rows)} red")
        if len(rows) == 1:
            check(
                "import promo: title ispravan",
                rows[0]["title"] == "E2E Import Promo",
                rows[0]["title"],
            )

        if has_import_data and rows:
            from src.handlers.bulk_import.core import _do_import

            query = AsyncMock()
            query.edit_message_text = AsyncMock()
            ctx2 = _make_context(bot_data)
            ctx2.user_data = dict(ctx.user_data)
            ctx2.user_data["_import_type"] = "promotions"
            await _do_import(query, ctx2, mode="merge", strict=True)
            async with bot_data["_sessionmaker"]() as session:
                r2 = await session.execute(
                    select(Promotion).where(Promotion.title == "E2E Import Promo")
                )
                p2 = r2.scalar_one_or_none()
                check("import promo: sacuvana u DB", p2 is not None)
                if p2:
                    await session.execute(
                        delete(PromotionService).where(PromotionService.promotion_id == p2.id)
                    )
                    await session.execute(delete(Promotion).where(Promotion.id == p2.id))
                    await session.commit()
    else:
        check("import promo: usluga Sisanje postoji", False, "nema usluge Sisanje")

    # --- IMPORT E2E: usluge preko fajla ---
    from src.handlers.bulk_import.core import _do_import

    upd = _make_update()
    doc = MagicMock()
    doc.file_name = "svc_e2e.csv"
    f = AsyncMock()
    f.download_as_bytearray.return_value = b"name,duration_minutes,price\nTestE2E_Import,45,35.50"
    doc.get_file = AsyncMock(return_value=f)
    upd.message.document = doc
    ctx = _make_context(bot_data)
    ctx.user_data["_import_type"] = "services"
    ctx.user_data["import_data"] = {}
    await handle_import_file(upd, ctx)
    rows = ctx.user_data["import_data"].get("rows", []) if "import_data" in ctx.user_data else []
    check("import usluga: validacija prosla", len(rows) == 1, f"{len(rows)} red")
    if len(rows) == 1:
        check("import usluga: cena", rows[0]["price"] == 35.5, str(rows[0]["price"]))
        query = AsyncMock()
        query.edit_message_text = AsyncMock()
        ctx2 = _make_context(bot_data)
        ctx2.user_data = dict(ctx.user_data)
        ctx2.user_data["_import_type"] = "services"
        await _do_import(query, ctx2, mode="merge", strict=True)
        async with bot_data["_sessionmaker"]() as session:
            from sqlalchemy import delete, select

            r3 = await session.execute(select(Service).where(Service.name == "TestE2E_Import"))
            s3 = r3.scalar_one_or_none()
            check("import usluga: sacuvana u DB", s3 is not None and s3.price == 35.5)
            if s3:
                await session.execute(delete(Service).where(Service.id == s3.id))
                await session.commit()

    # --- BOOKING flow (zakazivanje) ---
    from src.handlers.booking import handle_booking_callback

    upd = _make_update(cb_data="svc:0")
    ctx = _make_context(bot_data)
    await handle_booking_callback(upd, ctx)
    check("booking: izbor usluge", "selected_service" in ctx.user_data)

    next_tue = date.today()
    while next_tue.weekday() != 1:
        next_tue = date.fromordinal(next_tue.toordinal() + 1)
    upd = _make_update(cb_data=f"date:{next_tue.isoformat()}")
    ctx = _make_context(bot_data)
    ctx.user_data["selected_service"] = cfg.bot.services[0]
    await handle_booking_callback(upd, ctx)
    txt = (
        upd.callback_query.edit_message_text.call_args[0][0]
        if upd.callback_query.edit_message_text.call_args
        else ""
    )
    check("booking: izbor datuma", "selected_date" in ctx.user_data, next_tue.isoformat())

    upd = _make_update(cb_data="book_confirm")
    ctx = _make_context(bot_data)
    ctx.user_data["selected_service"] = cfg.bot.services[0]
    ctx.user_data["selected_date"] = next_tue
    ctx.user_data["selected_slot"] = type(
        "Slot", (), {"day": next_tue, "start": time(10, 0), "end": time(10, 30)}
    )()
    await handle_booking_callback(upd, ctx)
    check("booking: confirm pozvan", True, "bez greske")

    # --- cleanup: obrisi test uslugu ---
    async with bot_data["_sessionmaker"]() as session:
        from sqlalchemy import delete

        await session.execute(delete(Service).where(Service.name == "TestE2E"))
        await session.commit()

    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    print(f"REZULTAT: {passed}/{total} prolazi")
    for name, ok in results:
        if not ok:
            print(f"  FAIL: {name}")
    return results, passed, total


@pytest.mark.e2e
async def test_frizer_e2e_smoke():
    if not await _db_available():
        pytest.skip("Baza nije dostupna — preskace se E2E smoke test")
    results, passed, total = await _run_smoke()
    failed = [name for name, ok in results if not ok]
    assert not failed, f"E2E smoke neuspeh: {failed} ({passed}/{total})"
