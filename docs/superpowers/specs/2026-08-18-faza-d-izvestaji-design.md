# Dizajn: Faza D — izveštaji i metrike (dnevni pregled, mesečni presek, client_visit)

Datum: 2026-08-18

## Problem / zaostatak

Faza D iz spec-a hibridne komunikacije (`docs/plans/2026-08-06-hibrid-komunikacija-child-father.md`,
§4.3 i §8) nije implementirana. Tri stavke iz backloga (`docs/superpowers/backlog.md`):

- **D-7** — client metrics u mesečni izveštaj.
- **D-8** — dnevni pregled pitanja.
- **D-9** — `client_visit` metrika.

Dodatno (dogovoreno na pregledu 2026-08-18): u obuhvat ulazi i **mesečni presek
poruka** (§4.3) i **provera quiet hours** za dnevni pregled (§4.7).

## Cilj

Vlasnik kroz izveštaje dobija kompletnu sliku aktivnosti bota:

1. **Dnevni pregled pitanja** — odvojena poruka uz postojeći dnevni izveštaj:
   lista pitanja tog dana sa statusom (odgovoreno/neodgovoreno) i brojem po
   normalizovanom pitanju.
2. **Mesečni presek poruka** — odvojena poruka: ukupno pitanja, odgovoreno,
   grupisano po pitanju.
3. **Mesečni izveštaj** dobija: broj pitanja, broj odgovora,
   `clients_with_bookings`, `clients_with_cancellations`, `cancellation_rate` i
   metriku „ušao na bota ali nije zakazao” (`visited_not_booked`).
4. **`client_visit`** event iz child-a + father agregacija za metriku
   „ušao ali nije zakazao”.

## Postojeći stanje (verifikovano u kodu)

- Event plumbing: `send_event_to_father` (child) → `POST /api/event` → `BotEvent`
  (father šema).
- Father: `BotQuestion`/`BotAnswer` modeli, `DailyReport`, `MonthlyReport`,
  `BotRegistry`. `GET /api/client-metrics` sa `aggregate_client_metrics`
  (`src/father/client_metrics.py`) već postoji i računa `clients_with_bookings`,
  `clients_with_cancellations`, `cancellation_rate` iz `appointment_booked` /
  `appointment_cancelled` event-ova.
- Child: `BotQuestion` (Q&A loop), `questions_loop`, `handle_bot_answer`,
  quiet hours mehanizam (`src/services/question_utils.py`), dnevni izveštaj
  (`src/services/reporter.py` `daily_report_loop`).
- **Ne postoji nigde:** `client_visit` event (ni child ni father), mesečni presek
  poruka, dnevni pregled pitanja, kolone metrika na `MonthlyReport`.

## Dizajn

### Deo 1 — D-9 `client_visit` (temelj za „ušao nije zakazao")

**Child — slanje event-a** (`src/bot/child/handlers.py`, start tok):
- Posle uspešnog `/start` i prve meni interakcije šalje
  `send_event_to_father(..., "client_visit", payload={"client_telegram_id",
  "client_name"})`.
- Dedup: samo prvi put po klijentu po danu (čuva se marker, npr. u
  `context.user_data` uz vremenski pečat; odlučuje se na implementaciji).

**Father — prijem i agregacija** (`src/father/routes/events.py` + novi modul):
- `client_visit` ulazi u `BotEvent` kao i ostali tipovi (ništa novo na prijemu).
- Nova funkcija `compute_visit_metrics(sm, start, end)`:
  - distinct `client_telegram_id` iz `client_visit` event-a po botu u periodu;
  - minus klijenti sa `appointment_booked` u istom periodu;
  - rezultat `visited_not_booked` po botu.
- Nova ruta `GET /api/visit-metrics?start&end` (ili proširenje postojeće
  `client-metrics`) — odlučuje se na planu.

### Deo 2 — D-7 Client metrics u mesečni izveštaj

**Model** (`src/models/father.py`, `MonthlyReport`):
- Nove kolone: `questions_total`, `questions_answered`,
  `clients_with_bookings`, `clients_with_cancellations`,
  `cancellation_rate` (Float, nullable), `visited_not_booked`.

**Agregacija** (`src/services/monthly_report.py` `_aggregate_and_save`):
- Postojeća agregacija iz `DailyReport` ostaje.
- Dodatno: upiti nad `BotQuestion` (total/answered za mesec, po botu) i nad
  `BotEvent` (`appointment_booked`/`appointment_cancelled` → distinct klijenti
  sa bookingom/otkazom; `client_visit` minus booked → `visited_not_booked`).
- Period meseca po `created_at` (UTC), kako već radi za `DailyReport`.

**Format** (`_format_report`):
- Dodati redove pored postojećih (ukupno termina, novih klijenata, prihod).

**Kućni red:** `monthly_report.py` je 129 linija; novi modul za agregaciju metrika
(npr. `src/services/monthly_metrics.py`) ako sadržaj pređe granice fajla (≤400).

### Deo 3 — D-8 Dnevni pregled pitanja + mesečni presek + quiet hours

**Dnevni pregled pitanja** (child strana, `src/services/reporter.py`):
- Nova poruka uz postojeći dnevni izveštaj (`daily_report_loop`).
- Izvor: child `BotQuestion` za taj dan (po `created_at`).
- Format: lista po normalizovanom pitanju + broj + status
  (odgovoreno/neodgovoreno).

**Mesečni presek poruka** (father strana):
- Agregacija `BotQuestion` po mesecu/botu (father šema), grupisano po pitanju.
- Šalje se kao **odvojena poruka** uz mesečni izveštaj (spec §4.3).
- Deo `monthly_report.py` (ili `monthly_metrics.py`) — odlučuje se na planu.

**Quiet hours:**
- **Reper odluke (2026-08-18, Plan C): izabrana opcija B** — **nema nove**
  quiet-hours kapije na dnevni pregled pitanja. Obrazloženje: `daily_report_loop`
  već šalje izveštaj u 22h; quiet-hours kapija već postoji za eskalacije u
  `questions_loop` (`src/services/question_utils.py`). Pregled se šalje kao
  odvojena poruka odmah uz postojeći dnevni izveštaj, bez dodatnog odlaganja.

## Redosled implementacije (3 plana)

1. **Plan A** — D-9: `client_visit` (child event + father agregacija + ruta). Samostalno. ✅ Završeno.
2. **Plan B** — D-7: `MonthlyReport` kolone + agregacija + format. ✅ Završeno.
3. **Plan C** — D-8: dnevni pregled + mesečni presek + quiet hours. ✅ Završeno (2026-08-18).

Svaki plan: TDD, ruff čist, coverage ≥90%, ledger/health-score ažuriranje.

## Otvorena pitanja (razrešava se na planu, ne menjaju dizajn)

- Tačan mehanizam dedup-a `client_visit`
  (user_data marker vs child šema). → **Razrešeno (Plan A):** marker u
  `context.user_data` uz vremenski pečat (jedan event po klijentu po danu).
- Da li `visit-metrics` ide kao nova ruta ili proširenje `client-metrics`.
  → **Razrešeno (Plan A):** nova ruta `GET /api/visit-metrics`.
- Format `cancellation_rate` u Telegram poruci (procenat vs decimalni).
  → **Razrešeno (Plan B):** procenat (`.1%`).
- Da li se mesečni presek šalje kroz postojeći Telegram send (`send_telegram`).
  → **Razrešeno (Plan C):** da, kroz `send_telegram` kao odvojena poruka.
