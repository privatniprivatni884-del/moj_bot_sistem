# Roles, Employee Invite & Booking Notifications — Design

Datum: 2026-07-31

## Problem

1. Role dodela je nejasna: `start()` koristi `resolve_scope` (auth.py) koji
   poznaje samo OWNER/CLIENT, pa zaposleni dobija klijentski meni. `resolve_role`
   (guidance.py) već ispravno razlikuje owner/employee/client, ali ga `start()`
   ne koristi.
2. Radnik ne zna da bot postoji. Telegram pravilo: bot NE MOŽE da pošalje poruku
   korisniku (obaveštenje, ICS) dok korisnik prvi ne pritisne Start. Zato
   vlasnikovo dodavanje radnika sa Telegram ID-om ne uspeva — bot ne može da
   kontaktira radnika.
3. Pri zakazivanju termina bot šalje poruku samo klijentu. Radnik i vlasnik ne
   dobijaju obaveštenje da je termin zakazan.
4. `/dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>` traži ID-eve koje
   vlasnik ne zna (lista usluga sa ID-evima se nigde ne prikazuje).

## Rešenje

### 1. Automatsko prepoznavanje uloga

`start()` (src/bot/child/handlers.py:59) prelazi sa `resolve_scope` na
`resolve_role` (src/services/guidance.py:57) koji već radi DB lookup:

- vlasnik (config.bot.owner_id) → OWNER_KEYBOARD
- radnik (Employee.telegram_id == user.id, is_active) → EMPLOYEE_KEYBOARD
- ostali → CLIENT_KEYBOARD

Novi `EMPLOYEE_KEYBOARD`:

```
🗓 Moj raspored     📅 Moji termini
```

Handler-i za "Moj raspored" i "Moji termini" već postoje u
src/handlers/guidance.py (`_handle_employee_help_action`, HELP_MENUS["employee"]).
`_maybe_start_onboarding` se poziva samo za vlasnika.

### 2. Pozivni link sa kodom za radnika

- Nova kolona `invite_code` (VARCHAR(64), nullable, unique) u `employees`.
- `/dodaj_zaposlenog <ime>` bez Telegram ID-a: kreira radnika, generiše kod
  (secrets.token_urlsafe), i vlasnik dobije poruku:
  `Podelite ovaj link radniku: t.me/SalonLepote_bot?start=zaposleni_<kod>`
- Kad radnik klikne link i pritisne Start: `start()` čita `context.args[0]`,
  traži `Employee.invite_code == kod`, upisuje radnikov `telegram_id`, čisti kod,
  i pozdravlja ga kao radnika (EMPLOYEE_KEYBOARD).
- Ako kod nije nađen ili je isteklo vreme (opciono: expired_at), šalje se
  neutralna klijentska poruka + loguj warning.
- Ako je radnik već uneo telegram_id ručno, Start preko linka samo potvrđuje ulogu.
- Podržava i `/dodaj_zaposlenog <ime> <telegram_id>` (ručni unos) kao i danas.

### 3. Obaveštenja pri zakazivanju (radnik + vlasnik)

U `_confirm_booking` (src/handlers/booking/booking_core.py, posle commit-a):

- Radnik (ako appointment ima employee_id i radnik ima telegram_id):
  `📅 Novi termin: <usluga> — <datum> <vreme>, klijent <ime>`
- Vlasnik: ista poruka (uvek, sve je njegovo).
- Ako radnik nema telegram_id ili nije Start-ovao → loguj warning, vlasnik dobije
  poruku (obaveštenje vlasniku se ne gubi).
- Greške slanja se hvataju pojedinačno (ne ruše booking flow).

### 4. Povezivanje usluga sa radnikom preko menija

- Novi flow (komanda ili deo menija "Podešavanja"): izbor zaposlenog → izbor
  usluge preko inline keyboard-a, bez ručnog unosa ID-eva.
- Postojeće `/dodaj_uslugu_zaposlenom <id> <id>` ostaje kao low-level komanda.
- Setup wizard (guidance_owner.py) posle dodavanja zaposlenog prikazuje listu
  usluga sa ID-evima ako korisnik želi da koristi ID komandu.

## Fajlovi

| Fajl | Promena |
|---|---|
| src/bot/child/handlers.py | start() koristi resolve_role; EMPLOYEE_KEYBOARD; obrada `?start=zaposleni_<kod>` |
| src/models/child.py | Employee.invite_code kolona |
| src/handlers/employees.py | generisanje koda + link u cmd_add_employee |
| src/handlers/booking/booking_core.py | notifikacije radniku i vlasniku u _confirm_booking |
| src/handlers/employee_services.py | meni sa dugmadima za povezivanje |
| src/handlers/guidance_owner.py | lista usluga sa ID-evima posle dodavanja zaposlenog |
| src/models/father.py | nova tabela BotEvent (`bot_events`) |
| src/father/routes/events.py | nova ruta `POST /api/event` (X-API-Key auth) |
| src/services/registry_client.py | `send_event_to_father(bot_id, event_type, payload)` |

## Migracija

Alembic migracija: `ALTER TABLE employees ADD COLUMN invite_code VARCHAR(64)`
(+ unique constraint). Za SQLite test bazu isto.

### 5. Father bot prati događaje (event log)

Sve je jedan proces koji se beleži i o kom Father vodi računa.

- Nova tabela `bot_events` u father šemi:
  `id, bot_id, event_type, payload_json (Text), created_at`.
- Nova Father ruta `POST /api/event` (autentikacija X-API-Key) koja upisuje
  događaj u `bot_events`.
- Child bot šalje događaj na Father pri svakom bitnom momentu (best-effort,
  ne ruši flow; loguj warning ako Father nije dostupan):
  - `appointment_booked` — payload: service, date, time, employee_name, client_name
  - `appointment_cancelled` — payload: appointment id, date, time
  - `employee_added` — payload: employee name, invite link aktiviran ili ručni unos
  - `employee_invite_activated` — payload: employee name, telegram_id
- Pomoćna funkcija `send_event_to_father(bot_id, event_type, payload)` u
  src/services/registry_client.py (isti pattern kao postojeće funkcije).
- Dashboard može kasnije prikazati ove događaje (nije obavezno u ovom planu,
  tabela se puni odmah).

## Migracija

- `ALTER TABLE employees ADD COLUMN invite_code VARCHAR(64)` (+ unique constraint)
- father šema: `CREATE TABLE bot_events (...)`
- Za SQLite test bazu isto.

## Testiranje

- start() daje radniku employee meni (resolve_role), vlasniku owner, drugima client
- start() sa `zaposleni_<kod>` upisuje telegram_id i pozdravlja kao radnika
- nepoznat kod → klijentska poruka
- booking šalje poruku radniku i vlasniku; radnik bez telegram_id → vlasnik ipak dobije
- povezivanje usluga preko menija (izbor zaposlenog → izbor usluge)
- Father /api/event upisuje događaj; child šalje appointment_booked, employee_added,
  employee_invite_activated; Father nedostupan → loguje warning i ne ruši flow
- svaka promena ima test (pravilo AGENTS.md)
