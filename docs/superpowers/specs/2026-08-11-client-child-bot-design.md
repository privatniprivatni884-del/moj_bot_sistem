# Klijentski deo child bota — Dizajn dokument

**Datum:** 2026-08-11
**Status:** DIZAJN (nije implementirano)

**Povezani dokumenti:** [2026-08-10-button-redesign-design.md](2026-08-10-button-redesign-design.md) (emoji/izlaz konvencija), [2026-08-11-employee-child-bot-design.md](2026-08-11-employee-child-bot-design.md) (radnički deo, uzor), [2026-08-09-owner-child-bot-dizajn.md](../plans/2026-08-09-owner-child-bot-dizajn.md) (vlasnički deo, uzor).

## Goal

Klijentski meni dovesti na isti nivo kao vlasnički/radnički: **3×2 meni** sa 6 stavki, konzistentan emoji stil, **izlazna dugmad** na svim prikazima, **prikaz usluga sa promocijama**, i **akcije u "Moji termini"** — zahtev za izmenu termina i ponovno zakazivanje.

## Opseg

- **Child bot — klijentski deo** (svi korisnici koji nisu vlasnik/zaposleni).
- **Nije u opsegu:** online plaćanje (placeholder postoji), ocenjivanje/recenzije, godfather.

## Trenutno stanje (polazna tačka)

- Klijentski meni: `MENU_LAYOUT["client"] = [["services", "book", "cancel_apt"]]` — 3 stavke u JEDNOM redu.
- `show_services` (handlers.py:181) — prost tekstualni prikaz usluga, bez izlaza, bez promocija.
- Booking tok (`show_services_for_booking`) — već ima dugmad i back-chain (iz button-redesign).
- `show_my_appointments` (cancel.py:139) — pregled + otkazivanje (myapt:confirm), ali nema "❌ Zatvori" i nema akcija izmena/rebook.
- Edit tok (`src/handlers/edit/`) je **owner-driven** — vlasnik predlaže, klijent prihvata/odbija. Klijent nema način da sam zatraži izmenu.
- `close_markup()` zajednički helper postoji (iz cleanup refaktora).
- `send_language_keyboard` (handlers.py) i `/jezik` komanda postoje, ali nisu u klijentskom meniju.
- Promocije se prikazuju pri `/start` (via `_append_promotions_text`), ne u "Usluge" stavci.

## Dizajn

### 1. Klijentski meni — 3×2

```
📋 Usluge          📅 Zakaži termin
❌ Otkaži termin   📅 Moji termini
ℹ️ Info            🌐 Jezik
```

- `MENU_LAYOUT["client"]` → `[["services", "book"], ["cancel_apt", "my_appts"], ["info", "language"]]`
- Novi ključevi u `MENU_LABELS`:
  - `info`: sr `"ℹ️ Info"`, en `"ℹ️ Info"`
  - `language`: sr `"🌐 Jezik"`, en `"🌐 Language"`
  - `my_appts` već postoji (`📅 Moji termini`) — sada se dodaje i u klijentski layout
- Rute u `on_menu_text`: `info` → `show_client_info`, `language` → `send_language_keyboard`, `my_appts` → `show_my_appointments_view` (klijentski pregled)

### 2. Prikazi

#### 📋 Usluge (`show_services`)
- Lista usluga (naziv, trajanje, cena) kao sada
- **Dodati aktivne promocije/akcije** ispod (reuse `_get_active_promotions` iz promotion modula)
- `reply_markup=close_markup()` (❌ Zatvori)

#### 📅 Zakaži termin (`show_services_for_booking`)
- Postojeći booking wizard — **bez promene** (već ima dugmad + potvrdu)

#### ❌ Otkaži termin (`show_my_appointments`)
- Postojeći tok — dodati `close_markup()` na listu termina (uz postojeće `myapt:cancel` dugme)

#### 📅 Moji termini (`show_my_appointments_view` — novo, bez otkazivanja)
- Pregled klijentovih potvrđenih termina **grupisan po danu** (kao radnik: Danas/Sutra/datum)
- **Pored svakog termina dugmad: `✏️ Izmeni` + `🔄 Zakaži ponovo`**
- Na dnu: `❌ Zatvori`

#### ℹ️ Info (`show_client_info` — novo)
- Adresa, telefon, radno vreme, lokacija salona (iz `cfg.bot`)
- `reply_markup=close_markup()`

#### 🌐 Jezik (`send_language_keyboard`)
- Postojeći prikaz izbora jezika — reuse, bez promene

### 3. ✏️ Zahtev za izmenu termina (`edit_request`)

- Klijent klikne `✏️ Izmeni` pored termina u "Moji termini"
- Pokreće **isti edit tok** koji vlasnik koristi, ali u **klijentskom smeru**: klijent bira novo datum/vreme → bot šalje vlasniku **zahtev** na odobrenje (postojeći `edit_submit` tok — vlasnik dobije predlog, klijent prihvata/odbija)
- Reuse postojećih `edit_*` handlera gde je moguće; samo se ulazni tok prilagodi (klijent pokreće, umesto vlasnika)

### 4. 🔄 Ponovno zakazivanje (`rebook`)

- Klijent klikne `🔄 Zakaži ponovo` pored termina
- Preuzima `service_id`/`employee_id` iz tog termina, preselektuje ih u booking tok i odmah ulazi u izbor datuma/termina
- `context.user_data["selected_service"]`/`["selected_employee_id"]` se postavljaju pre ulaska u `show_services_for_booking` tok

### 5. Fajlovi

| Fajl | Promena |
|------|---------|
| `src/commands/spec_data.py` | `MENU_LAYOUT["client"]` 3×2, `MENU_LABELS["info"]`/`["language"]` |
| `src/bot/child/handlers.py` | rute `info`/`language`/`my_appts`; `show_services` + promocije + close |
| `src/bot/child/client_views.py` (novi) | `show_client_info`, `show_my_appointments_view`, `show_services` (ako handlers.py naraste preko 400) |
| `src/handlers/edit/` | `edit_request` ulaz (klijentski smer) |
| `src/handlers/booking/booking_core.py` | `rebook` ulaz |
| `tests/unit/` | meni 3×2, info, jezik, promocije, izmena, rebook, izlaz |

## Kućna pravila

- Bez komentara u kodu; fajlovi ≤ 400 linija (split u `client_views.py` gde treba); coverage ≥ 90%; suite zelen; ruff čist.
- Emoji prefiks na svim dugmićima; `close_markup()` deljen; `sub:close` radi za sve role (već popravljeno).
- Korisnički vidljive poruke srpski.

## Testiranje

- Meni 3×2: `test_client_menu_layout` — 6 stavki u 3 reda po 2.
- Rute: `info`/`language`/`my_appts` pozivaju odgovarajuće handler-e.
- Usluge: prikazuju usluge + aktivne promocije + ❌ Zatvori.
- Moji termini: grupisano po danu; pored svakog termina dugmad ✏️ i 🔄; ❌ Zatvori.
- Info: adresa/telefon/radno vreme.
- Jezik: pokreće `send_language_keyboard`.
- Izmena: klik ✏️ → edit tok u klijentskom smeru.
- Rebook: klik 🔄 → booking tok sa preselektovanom uslugom.

## Van opsega (future)

- Online plaćanje (placeholder postoji).
- Ocenjivanje/recenzije klijenata.
- Godfather bot (van ovog bot-a).
