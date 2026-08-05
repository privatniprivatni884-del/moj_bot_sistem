# Calendar Picker & Promotions — Design

Datum: 2026-08-02

## Problem

1. `/neradni_dan <datum>` i `/neradni_period <od> <do>` (src/handlers/schedule_override.py)
   traže ručni tekstualni unos datuma. Vlasnik ne vidi kalendar i lako pogreši format.
2. `/promocija <tekst>` (src/handlers/promotion.py) šalje poruku svim klijentima odmah,
   bez pojma datuma. Nema period važenja, nema popusta, nema izbora usluga.
3. Vlasnik želi kalendar meni u kom se klikom bira dan(e), sa dugmadima „Primeni"/„Otkazi".

## Cilj

Reusable mesečni kalendar picker + promocije sa periodom, popustom i izabranim uslugama.

## Odluke iz brainstorminga (odgovori korisnika)

1. **Kalendar pristup:** Pristup A — pravi mesečni kalendar (mreža dana, navigacija mesecima,
   togglovanje dana, „Primeni"/„Otkazi"). Reusable za `/neradni_dan` (jedan dan) i
   `/promocija` (2+ dana).
2. **Promocija — šta je:** Period datuma (početak–kraj). Klijenti je vide na ulasku u bot
   (poruka) i mogu da rezervišu termin dok ima slobodnih mesta.
3. **Vidljivost:** Klijent dobija poruku da je za taj period promocija; nakon isteka perioda
   promocija nestaje (ne prikazuje se više).
4. **Umanjenje cene:** Sve kombinacije — procenat (npr. 10% niža cena), fiksni iznos,
   konkretna cena. Vlasnik bira vrstu za svaku promociju (ne možemo znati unapred šta će želeti).
5. **Opseg:** Promocija važi samo za **izabrane usluge** (vlasnik bira jednu ili više).
6. **Tok zakazivanja:** Automatski po usluzi — klijent bira uslugu normalno; ako usluga ima
   aktivnu promociju u izabranom periodu, vidi promo cenu i potvrđuje po njoj.

## Rešenje

### 1. Reusable mesečni kalendar picker (`src/handlers/calendar.py`)

- Callback protokol: `cal:{token}:{action}:{payload}`
  - token identifikuje sesiju (čuva stanje u `context.user_data["calendar"]`)
  - action: `nav` (mesec, prev/next), `day` (togglovanje dana), `done` (primeni), `cancel`
- Režim: `single` (neradni dan) ili `multi` (promocija, min 2 dana)
- Prikaz: mesečna mreža, pon–ned kolone, brojač izabranih, „Primeni"/„Otkazi"
- API: `start_calendar(update, context, mode, title, min_days, max_days)`,
  `handle_calendar_callback(update, context) -> list[date] | None` (None = otkazano)

### 2. `/neradni_dan` sa kalendarom (`src/handlers/schedule_override.py`)

- `cmd_non_working_day` bez argumenata otvara kalendar (mode=single).
- Datum iz kalendara ide u postojeći `ScheduleOverride` zapis (is_closed=True).

### 3. Promocije (`src/models/child.py` + `src/handlers/promotion.py` + scheduler/booking)

- Novi model `Promotion`: id, owner_id, title, description, start_date, end_date,
  discount_type (percent|amount|fixed_price), discount_value, is_active, created_at.
- Veza usluga: `promotion_services` (many-to-many sa Service preko `PromotionService`).
- `/promocija` vodi kroz wizard: tekst → kalendar (2+ dana) → vrsta umanjenja →
  vrednost → izbor usluga → potvrda → čuva se.
- Klijentska vidljivost: na `/start` i booking koracima, ako postoji aktivna promocija
  (start_date <= danas <= end_date, is_active), prikazuje se poruka o promociji.
- Nestajanje: upit filtrira po datumu — nakon isteka ne postoji aktivna promocija.
- Booking: `_get_available_slots`/konfirmacija koristi promo cenu ako izabrana usluga
  ima aktivnu promociju na dan termina; klijent vidi promo cenu i potvrduje.

## Format testiranja / usklađivanje

- Testovi jedinični uz `pytest` (fake update/context kao u postojećim testovima).
- Postojeći tests koriste `unittest.mock` i fabric `context.bot_data`.

## Napomene

- Father/godfather ne učestvuju — feature je child bot.
- `schedule_override` tabela već postoji; `ScheduleOverride.is_closed` sprečava slotove.
