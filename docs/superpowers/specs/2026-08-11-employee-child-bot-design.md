# Radnički deo child bota — Dizajn dokument

**Datum:** 2026-08-11
**Status:** DIZAJN (nije implementirano)

**Povezani dokumenti:** [2026-08-10-button-redesign-design.md](2026-08-10-button-redesign-design.md) (emoji/izlaz konvencija), [2026-08-09-owner-child-bot-dizajn.md](../plans/2026-08-09-owner-child-bot-dizajn.md) (vlasnički deo, uzor).

## Goal

Radnički meni dovesti na isti nivo kao vlasnički: **2×2 meni** sa 🧑‍🔧 Moj profil, konzistentan emoji stil, **izlazna dugmad** na svim radničkim prikazima, **termini grupisani po danu**, i **puni profil** radnika sa skrivenom (zaključanom) mogućnošću izmene.

## Opseg

- **Child bot — radnički deo** (zaposleni + vlasnik u radničkom modu).
- **Nije u opsegu:** notifikacije radniku pri izmeni rasporeda (kasnije), aktivna izmena profila (zaključano do feature flag-a), klijentski deo, godfather.

## Trenutno stanje (polazna tačka)

- Radnički meni: `MENU_LAYOUT["employee"] = [["my_schedule", "my_appts"], ["my_services"]]` — 3 stavke, nema profil.
- Prikazi u `src/handlers/guidance_employee_view.py`: `show_employee_schedule`, `show_employee_appointments`, `show_employee_services` — **prosti tekstualni prikazi, bez izlaznih dugmića**.
- `_resolve_worker_identity` već rešava i zaposlenog i vlasnika u radničkom modu (iz button-redesign Task 10).
- Emoji konvencija i back-chain pravila definisani u button-redesign spec-u (❌ Zatvori, ◀️ Nazad, ✅ Potvrdi).

## Dizajn

### 1. Radnički meni — 2×2

```
🗓 Moj raspored    📅 Moji termini
🛠 Moje usluge     🧑‍🔧 Moj profil
```

- `MENU_LAYOUT["employee"]` → `[["my_schedule", "my_appts"], ["my_services", "my_profile"]]`
- Novi ključ `my_profile` u `MENU_LABELS`:
  - sr: `"🧑‍🔧 Moj profil"`, en: `"🧑‍🔧 My profile"`
- Ruta u `on_menu_text` (handlers.py): `my_profile` → `show_employee_profile`

### 2. Izlaz na svim radničkim prikazima

- Svi radnički prikazi (raspored, termini, usluge, profil) vraćaju `reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Zatvori", callback_data="sub:close")]])`.
- `sub:close` handler već postoji (vlasnički deo) i radi za sve role — potvrditi da ne ograničava na owner.
- Koristi `BUTTON_LABELS["close"]["sr"]` (već postoji u ui_labels.py).

### 3. Termini grupisani po danu

`show_employee_appointments` — umesto ravne liste, grupiše termine po `appointment_date`:

```
📅 Vaši termini:

🗓 Danas (11.08.2026):
  • 10:00 — Marko
  • 14:30 — Ana

🗓 Sutra (12.08.2026):
  • 09:00 — Pera

🗓 15.08.2026:
  • 11:00 — Maja
```

- Grupa "Danas" (date.today()), "Sutra" (today+1), ostalo po `dd.mm.yyyy`.
- Sortirano po datumu, pa vremenu (već postoji ORDER BY).

### 4. 🧑‍🔧 Moj profil — puni prikaz

`show_employee_profile(update, context)` prikazuje:

```
🧑‍🔧 Profil: <ime>

👤 Telegram ID: <id>
🛠 Usluge:
  • Šišanje — 30min
  • Brada — 15min
🗓 Raspored:
  pon: 09:00 — 17:00
  sre: 09:00 — 17:00
  (ili "koristi se globalni raspored")
```

- **Oznaka vlasnik-radnik:** kad je `_resolve_worker_identity.is_owner_as_worker` True, dodaje red `👑 Vlasnik (radnički mod)`.
- **Skrivena izmena:** feature flag `EDIT_PROFILE_ENABLED` (default `False`).
  - Kad je `False` → dugme izmene se NE prikazuje (samo ❌ Zatvori).
  - Kad se flag aktivira → pojavljuje se dugme `✏️ Izmeni profil` (placeholder, handler se dodaje kasnije).
  - Flag se čita iz `context.bot_data` ili config-a; za sada konstanta u modulu je dovoljna (default False).

### 5. Fajlovi

| Fajl | Promena |
|------|---------|
| `src/commands/spec_data.py` | `MENU_LAYOUT["employee"]` 2×2, `MENU_LABELS["my_profile"]` |
| `src/handlers/guidance_employee_view.py` | `show_employee_profile`, grupisanje termina, Zatvori dugmad |
| `src/bot/child/handlers.py` | ruta `my_profile` u `on_menu_text` |
| `src/bot/child/ui_labels.py` | (ako treba) `my_profile` ključ |
| `tests/unit/test_menu.py` | meni 2×2, ruta my_profile |
| `tests/unit/test_employee_view.py` | profil, grupisanje, izlaz dugme |

## Kućna pravila

- Bez komentara u kodu; fajlovi ≤ 400 linija; coverage ≥ 90%; suite zelen; ruff čist.
- Korisnički vidljive poruke srpski; emoji prefiks na svim dugmićima; `sub:close` izlaz.

## Testiranje

- Meni 2×2: `test_employee_menu_layout` — 4 stavke u 2 reda.
- Ruta `my_profile` → poziva `show_employee_profile`.
- Profil: prikazuje ime, usluge, raspored, Telegram ID; vlasnik-radnik oznaka.
- Skrivena izmena: flag OFF → nema dugmeta izmene; flag ON → dugme postoji.
- Grupisanje termina: "Danas", "Sutra", datum grupe.
- Izlaz: svi radnički prikazi imaju "❌ Zatvori".

## Van opsega (future)

- Notifikacije radniku pri izmeni rasporeda/usluga od strane vlasnika.
- Aktivna izmena profila (kad se feature flag aktivira).
- Radnički kalendar (kao vlasnički) — za sada grupisanje po danu.
