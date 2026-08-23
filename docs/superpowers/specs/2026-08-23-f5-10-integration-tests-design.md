# Dizajn: F5-10 Integration testovi — dva ključna lanca

**Datum:** 2026-08-23
**Status:** Realizovano (2026-08-23, grana `feat/f5-10-integration-tests`; PG varijanta descopovana u F5-10a)
**Poreklo:** backlog F5-10 "e2e/integration testovi (nastavak)", Srednji prioritet
**Obim:** 2 lanca; meni tokovi ostaju na unit nivou (van opsega)

## Cilj

Integration testovi koji pokrivaju **kompletne tokove kroz više modula** (dispatch →
servisi → baza → Telegram izlaz), ne pojedinačne funkcije kao unit testovi. Bez mreže i
bez docker-a za default run.

## Infrastruktura

### Baza — hibridni model
- **SQLite (uvek):** fajl u `tmp_path` po testu. Child fixture uzima **sve** tabele
  child modela iz `Base.metadata` (uklj. `appointments`, `employee_services`,
  `client_history`, `blacklist`, `persistence_entries`) — robusnije od filtriranja
  po imenu kao publisher test. Sve tabele (child plain, father/godfather
  schema-qualified) idu u JEDAN SQLite fajl; father/godfather alijsi se ATTACH-uju
  na svaku konekciju (listener na engine.sync_engine), pa schema-kvalifikovani upiti rade.
- **Postgres (opciono):** marker `postgres`; fixture traži `TEST_DATABASE_URL` env,
  skip ako nije postavljen. Marker se registruje u `pyproject.toml`
  `[tool.pytest.ini_options] markers`. Pokretanje: `pytest -m postgres`.
- Zajednički fixture-i idu u `tests/integration/conftest.py`.

### Startup kontrakt (bitno — post_init strane efekti)
Produkcijski `post_init` (`_on_startup`, `src/bot/child/startup.py:55`) radi HTTP
`register_with_father`, pokreće reminder/no_show/report petlje i tek onda puni
`bot_data`. Integration test to **ne pokreće**: poziva samo `app.initialize()`,
pa ručno seeduje `bot_data` po startup ugovoru:
`_bot_id`, `_sessionmaker` (na test SQLite), `_owner_id`, `_owner_db_id`,
`_owner_is_worker`. Pozadinski taskovi ostaju unit-pokriveni (van opsega).

### Telegram sloj
- Child `Application` se gradi produkcijskim `build_app(bot_id)` sa **test konfigom**
  (test TOML fajl; config putanja monkeypatch-ovana).
- Ulaz: pravi PTB `Update.de_json(...)` objekti kroz `app.process_update(update)`
  → pokriva rutiranje/filtere.
- Izlaz: `app.bot` metode (`reply_text`, `edit_message_text`, `reply_document`,
  `send_message`) zamenjene `AsyncMock`-om koji beleži pozive.

### Godfather API sloj (Lanac 2)
- Pravi aiohttp `web.Application` sa produkcijskim rutama + `db_cfg` na GF SQLite;
  pokrenut kao `aiohttp.test_utils.TestServer` na ephemeral portu (loopback, bez
  eksternog okruženja). Auth radi produkcijski (`@require_auth` + API key iz testa).

## Lanac 1 — Booking flow (`tests/integration/test_booking_flow.py`)

**Ulaz:** seed podaci (owner, service, employee + raspored, location). Sekvenca
callback update-a kroz postojeći wizard:

1. `svc:<id>` → prikaz kalendara/datuma
2. `date:<datum>` → slotovi
3. `slot:<vreme>` → izbor zaposlenog
4. `emp:<id>` (ili `emp:any`) → potvrda
5. `book_confirm` → zapis

**Asertacije:**
- Red u `appointments` tabeli sa očekivanim service/employee/date/time/status
- `reply_document` pozvan sa `.ics` sadržajem: `VEVENT`, ispravno vreme, filename `termin.ics`
- `edit_message_text`/`reply_text` sadrži potvrdu termina
- Notifikacija: `_send_booking_notifications` (booking_notifications.py) je deo toka
  potvrde — asertuje se poziv ka klijentu i zaposlenom (send_message/reply_document)

## Lanac 2 — Father→Godfather report (`tests/integration/test_report_chain.py`)

1. Seed: father registrovan u GF bazi (`FatherRegistry`)
2. Seed father SQLite baze: `bot_registry` + `daily_reports` redovi — **agregacija
   čita father šemu** (`_aggregate_system_report`, `godfather_forwarder.py:36-46`,
   modeli `src/models/father.py`), ne child appointment-e
3. Usmeravanje forwardera na test server: monkeypatch `_godfather_api_url` /
   `_godfather_api_key` modula `godfather_forwarder` (ili fabrikan app config koji
   `_load_config` čita) → ephemeral port aiohttp `TestServer`
4. Poziv `forward_system_report(app)` (father strana)
5. HTTP put do in-process godfather servera: `/api/system-report` sa API key-em
6. **Asertacije:**
   - `SystemReport` red u GF bazi sa očekivanim poljima (total_bots, revenue...)
   - Godfather `cmd_reports` handler (sa mock Update/Context, prava baza) vraća
     tekst koji sadrži brojeve iz reporta — zatvara krug do korisnika
7. **Negativan slučaj:** report za neregistrovanog father_id → 404, bez upisa

DB fallback grana (`_insert_system_report_db`) ostaje pokrivena unit testovima
(van opsega ovog integration para).

## Pokretanje & CI

- Default suite: SQLite integration (~sekunda-dve), bez eksternih zavisnosti
- Postgres varijanta ručno: `TEST_DATABASE_URL=... pytest -m postgres`
- Bez izmena produkcijskog koda — samo test infrastruktura

## Van opsega

- Meni tokovi (/start, wizard-i van bookingu) — unit nivo
- Pravi Telegram network e2e (postojeći `test_frizer_smoke.py` BOT_ID-gated ostaje)
- PDF/web dashboard export, LLM putevi (FATHER_AI_ENABLED=false u produkciji)
