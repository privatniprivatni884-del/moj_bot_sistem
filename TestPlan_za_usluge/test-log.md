# Test Log

---

## Backlog

### B001 — Multi-currency system
**Opis:** Pored EUR, dodati RSD (din) kao podrazumevanu valutu. Sistem treba da podržava više valuta istovremeno, sa opcijom biranja po servisu ili globalno.

### B002 — Multi-language system
**Opis:** Dodati podršku za više jezika (srpski, engleski, itd.). Sistem treba da detektuje ili omogući biranje jezika, sa prevodima za sve korisničke poruke.

---

## 2026-07-30 — Sesija: Paralelni agenti (testiranje)

**Fokus:** `/setup` wizard, unos usluga, radno vreme, zaposleni  
**Sistem:** Child bot (SalonLepote_bot) + Father (8001)  
**Owner:** 5718409587

### T012 — `/setup` wizard: unos usluge ne prihvata zarez u ceni

**Status:** ✅ POPRAVLJENO

**Opis:** Unos "Pranje kose 25,700" (sa zarezom) odbijen jer parser nije podržavao zarez kao decimalni separator.

**Fix:** `_wizard_add_service` u `guidance_owner.py` — `price_clean = price_str.replace(",", ".")` i ažurirana poruka.

---

### T013 — `/setup` wizard: gubitak sesije pri restartu bota

**Status:** ⚠️ POZNATO OGRANIČENJE

**Opis:** Bot nema persistence — `user_data` se gubi pri svakom restartu. `/setup` wizard mora da se pokrene ponovo.

**Rešenje:** Dodati PicklePersistence ili DB-backed persistence (u backlog-u).

---

### T014 — `/setup` wizard: korisnik dobija "neispravan format" uprkos ispravnom unosu (nepoznat uzrok)

**Status:** 🔍 U TOKU

**Opis:** Korisnik prijavljuje da "sta god da upisem" dobija poruku o grešci. Mogući uzroci:
1. Stari .pyc keš (✅ obrisan)
2. Format poruke nije dovoljno jasan
3. Problem sa rsplit-om kod višerečnih imena

**Fix u pripremi:** dodato debug logovanje, restartovan bot sa svežim kešom.

> ⚠️ **OBAVEZAN DEO PROCEDURE** — Svaka izmena, popravka ili novi feature zahteva testiranje. Svaki test se OBAVEZNO upisuje ovde pre nego što se posao smatra završenim.
>
> Hronoloski dnevnik svih testova. Svaki unos sadrzi datum, test ID, opis, status, problem i resenje.

---

### T010 — `client_history` relation error pri startu (race condition)

**Status:** ⚠️ PRIVREMENO — tabela postoji nakon starta

**Opis:** Pri startu child bota (PID 18403), posle `Database synced` loga, pojavila se greška `relation "client_history" does not exist`.

**Problem:** Verovatno race condition — background task (`no_show_loop` ili `questions_loop`) je pokušao da pristupi `client_history` tabeli pre nego što je `create_all` završio ili pre nego što je `search_path` bio aktivan na toj konekciji.

**Rešenje:** Bot je nastavio da radi, tabela postoji u bazi. Nije zahtevalo intervenciju.

**Za ostale botove:** Ovo se ne bi trebalo ponoviti jer `search_path` event listener i `create_all` rade ispravno. Ako se ponovi, dodati `await asyncio.sleep(2)` pre pokretanja background taskova.

---

### T011 — booking_horizon_days sa 90 na 30

**Status:** ✅ IZMENJENO

**Datum:** 2026-07-29

**Opis:** Korisnik je primetio da se termini prikazuju za više od 30 dana unapred. Podrazumevana vrednost u `src/config.py` bila je `booking_horizon_days: int = 90`.

**Promena:** `booking_horizon_days: int = 90` → `booking_horizon_days: int = 30` u `src/config.py:36`.

**Za ostale botove:** ✅ Automatski — `config.py` je zajednički za sve child botove.

---

## 2026-07-29

### T001 — Database: provera da li child bot tabele postoje u `frizer_e276ed25` šemi

**Status:** ❌ FAIL (prvi put) → ✅ RESENO

**Opis:** Pokrenut child bot `frizer-e276ed25`. Bot je startovao ali su background taskovi (booking, pitanja) padali sa `relation does not exist` greškama.

**Problem:** Sledece tabele nisu postojale u `frizer_e276ed25` šemi:
- `employee_services`
- `employee_schedules`
- `locations`
- `child_bot_questions`
- `child_bot_answers`
- `recurring_rules`
- Kolone: `appointments.recurring_rule_id`, `appointments.payment_status`, `services.currency`, `client_history.last_notified_at`, `owners.accepts_online_payment`

**Resenje:** Ručno kreirane sve tabele i dodate kolone direktno u PostgreSQL uz pomoć `database_ddl.sql` templejta.

---

### T002 — Database: `search_path` nije postavljen na pool konekcijama

**Status:** ❌ FAIL (prvi put) → ✅ RESENO

**Opis:** Iako je `search_path` postavljen prilikom inicijalne konekcije u `database.py`, nove konekcije iz connection pool-a nisu imale `search_path` → SQLAlchemy engine bi video pogrešnu šemu.

**Problem:** `get_engine()` je postavljao `search_path` samo na `engine.url` (connection string), ali SQLAlchemy pool konekcije ne koriste taj URL parametar.

**Resenje:** Dodat SQLAlchemy event listener `@event.listens_for(sync_engine, "connect")` koji poziva `_set_search_path()` na svakoj novoj konekciji. Implementirano u `src/database.py`.

---

### T003 — Father bot: registracija kod Godfather-a

**Status:** ❌ FAIL (prvi put) → ✅ RESENO

**Opis:** Father bot je startovan na portu 8001, ali se nije pojavljivao u Godfather web UI na `/fathers`.

**Problem:** `FatherRegistry` tabela u `father` šemi nije imala rekord za ovog father bota. Funkcija `_insert_system_report_db()` u `godfather_forwarder.py` samo je ubacivala report u `SystemReport` tabelu, ali nije kreirala/updatovala `FatherRegistry` unos.

**Resenje:** Izmenjena `_insert_system_report_db()` da radi upsert u `FatherRegistry` sa poljima `child_bot_count` i `last_report_at`.

---

### T004 — Komanda `/pomoc` nije registrovana

**Status:** ❌ FAIL (prvi put) → ✅ RESENO

**Opis:** Bot na `/pomoc` ne reaguje, iako `/help` radi. Korisnik očekuje da `/pomoc` (srpski) bude alias za `/help`.

**Problem:** U `src/handlers/guidance.py` postoji samo `CommandHandler("help", cmd_help)`. Nema handlera za `"pomoc"`.

**Resenje:** Dodat `CommandHandler("pomoc", cmd_help)` u `build_app()` u `src/bot/child/main.py` (linija 128). Pošto `build_app()` koriste **svi** child botovi, ovo važi univerzalno — svaki novi bot će automatski imati `/pomoc`.

---

### T005 — Network: Telegram API nedostupan (ConnectTimeout)

**Status:** ❌ FAIL

**Opis:** Nakon svih izmena, pokušan restart child bota. Bot ne može da se poveže na `api.telegram.org`.

**Problem:** `httpcore.ConnectTimeout` — server ne može da uspostavi TCP konekciju ka Telegram API. Proverom preko `curl` isto vreme izlaza. Firewall/DNS blokada.

**Resenje:** Nije rešeno. Potreban je proxy (SOCKS5/HTTP) za Telegram API, ili pokretanje bota na drugoj mašini.

---

### T006 — Godfather forward interval

**Status:** ⚠️ IZMENJENO

**Opis:** Godfather forward interval je bio 3600 sekundi (1h), što je previše retko za testiranje.

**Promena:** Smanjen na 900 sekundi (15 minuta) u `src/bot/father.py` — `GODFATHER_FORWARD_INTERVAL = 900`.

---

### T007 — Web UI: Godfather login

**Status:** ✅ PASS

**Opis:** Godfather web UI na portu 8002 prikazuje login stranicu.

**Rezultat:** Login stranica se učitava. Za prijavu je potreban `BOT_MASTER_KEY`.

---

### T008 — Web UI: Father lista

**Status:** ✅ PASS (nakon T003 fix-a)

**Opis:** Provera da li se father bot prikazuje u Godfather web UI na `/fathers`.

**Rezultat:** Nakon T003 fix-a, father bot se pojavljuje u listi sa `child_bot_count: 1`.

---

### T009 — Database: Template dodati

**Status:** ✅ DODATO

**Opis:** Potrebni template fajlovi za nove tipove botova.

**Dodato:** `templates/zubar.toml` i `templates/profesor.toml`.

---

## 2026-07-30 — Sesija 2

**Fokus:** Stanje sistema nakon restartova, Godfather connectivity, stabilnost child bota  
**Sistem:** Child bot (SalonLepote_bot) + Father (8001) + Godfather (8002)  
**Owner:** 5718409587

### T015 — Godfather (8002) nedostupan

**Status:** ❌ FAIL

**Opis:** Father bot (8001) ne može da se poveže na Godfather (8002). Greška: `Cannot connect to host 127.0.0.1:8002 ssl:default [Connect call failed]`. Prvi put primećeno u 20:49:00, potvrđeno u 21:04:00.

**Problem:** Godfather servis nije pokrenut ili nije dostupan na portu 8002. Father bot nastavlja da radi (prebacuje na `method: db` fallback), ali web UI na 8002 nije dostupan.

**Rešenje:** Pokrenuti Godfather servis (`godfather.service` ili ručno).

---

### T016 — Child bot restartovano 2 puta pre nego što je uspešno startovao

**Status:** ✅ TRENUTNO RADI

**Opis:** Pre trenutne stabilne instance (PID 145361, start 21:14:52), child bot je restartovan 2 puta:
1. **21:03:40** — `exit status 1` (bez ikakvog log izlaza — odmah pao)
2. **21:04:22** — `ModuleNotFoundError: No module named 'src'` — pokrenut iz pogrešnog radnog direktorijuma

**Problem:** Servis nije imao ispravan `WorkingDirectory` ili `PYTHONPATH` u systemd unit fajlu. Prvi fail bez loga sugeriše da je varijabla sredine ili `sys.path` bila nedovoljna.

**Rešenje:** Popravljen systemd unit (WorkingDirectory podešen na ispravan put). Trenutna instanca radi korektno.

---

### T017 — Godfather forward interval: `method: db` fallback aktivan

**Status:** ⚠️ POZNATO

**Opis:** Father bot šalje system report na Godfather, ali pošto je Godfather DOWN, koristi `method: db` fallback. Ovo je očekivano ponašanje.

**Problem:** Report-i se upisuju samo u DB, ne stižu do Godfather web UI (koji je nedostupan).

**Rešenje:** Pokrenuti Godfather (isto kao T015).

---

### T018 — Stanje sistema u 21:16h

**Status:** ✅ SVI SISTEMI (OSIM GODFATHER) RADE

**Opis:** Konačna provera stanja:

| Komponenta | Status | Detalji |
|------------|--------|---------|
| Child bot (frizer-e276ed25) | ✅ RADI | PID 145361, pokrenut 21:14:52 |
| Father bot (8001) | ✅ RADI | Prima child registracije, šalje reporte |
| Godfather (8002) | ❌ DOWN | Nije dostupan od početka sesije |
| Database (frizer_e276ed25) | ✅ RADI | 1 owner, 3 services, 3 appts (1 danas), 0 employees |
| Telegram API | ✅ DOSTUPAN | Sve getUpdates 200 OK, no timeout-a |
| search_path fix (T002) | ✅ RADI | Nema "relation does not exist" grešaka |
| Background taskovi | ✅ RADE | reminder, no-show, daily report, questions loop |

**Napomena:** Database monitor pokazuje 0 employees — potencijalno nedovršen `/setup` wizard ili još nije unet zaposleni.

---

### T019 — Periodična provera: stanje sistema u 22:23h

**Status:** ✅ STABILNO (bez promene od T018)

**Opis:** Provera sistema ~1h nakon T018 (22:23h). Nema novih aktivnosti.

| Komponenta | Status | Detalji |
|------------|--------|---------|
| Child bot (frizer-e276ed25) | ✅ RADI | PID 153080, getUpdates polling normalan, 200 OK |
| Father bot (8001) | ✅ RADI | PID 127907, prima child registracije, health check prolazi |
| Godfather (8002) | ❌ DOWN | I dalje nedostupan — poslednji WARNING u 22:19:00 |
| Database | ✅ ISTO | 1 owner, 3 services, 3 appts, 0 employees (nepromenjeno od 20:49h) |
| Telegram API | ✅ DOSTUPAN | Sve getUpdates 200 OK, bez timeout-a |

**Zapažanja iz father log-a (`report_father.log`):**
- **Godfather forward:** konstantno pada na `method: db` fallback — zadnji pokušaj u 22:19:00
- **Child registracije:** redovno — `/api/register` 200 OK (npr. 21:26, 21:31, 22:23)
- **401 na curl:** ručni testovi bez auth tokena (`/api/register` 401)
- **Jedan `/api/report`:** u 22:00:00 (200 OK) — child daily report

**Korisničke komande:** Nema — ni wizard, ni `/start`, ni `/setup`, ni `/pomoc` — sistem miruje. Nema sendMessage poziva u child log-u.

---

### T020 — Child bot restart (22:33:22) — promene u bazi

**Status:** ✅ RADI (novi PID 181193)

**Opis:** Child bot je restartovan od strane systemd u 22:33:22. Nova instanca (PID 181193) startovala je uspešno u 22:33:24.

**Promene u bazi u odnosu na T018/T019:**

| Stavka | T018 (21:16h) | T019 (22:23h) | Sada (22:34h) |
|--------|---------------|---------------|---------------|
| Services | 3 | 3 | **4** (+Pranje kose 650 EUR) |
| Employees | 0 | 0 | **1** (Maya, active) |
| Appointments | 3 | 3 | **4** (1 confirmed, 3 cancelled) |

**Zapažanja:**
- Dodata usluga "Pranje kose" 650 EUR — cena je u RSD iznosu ali valuta je EUR (moguć bug u dodeli valute, ili korisnik uneo 650,00 EUR)
- Dodat zaposleni "Maya" (telegram_id 8903963407) — `/setup` wizard je dovršen za zaposlene
- 1 potvrdjen termin + 3 otkazana (ranije 3 ukupno, sada 4)
- Godfather i dalje DOWN
