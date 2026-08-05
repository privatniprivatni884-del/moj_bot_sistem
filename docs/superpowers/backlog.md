# Backlog — moj_bot_sistem

> Sve što je ostalo da se uradi, zabeleženo 2026-07-27.
> Prioriteti i redosled se definišu po potrebi.

---

## Faza 5 — Preostale stavke

### 1. Online plaćanje — placeholder
**Checklista:** `[x] Online plaćanje — placeholder`
**Opis:** Placeholder/mock za online plaćanje. Klijent vidi opciju "Plati online" pri zakazivanju, ali dobija poruku da funkcionalnost dolazi uskoro.

### 2. Admin panel / Godfather dashboard (spojeno)
**Checklista:** `[ ] Admin panel (ti vidiš sve botove i analitiku)`
**Opis:** Pregled svih botova u sistemu sa analitikom. Ovo se preklapa sa Godfather engine dashboard-om — predlog je da se odmah implementira kao deo Godfather-a, a ne kao zaseban F5 feature.
**Status:** Deo Godfather engine-a (vidi dole — dashboard endpointi postoje, UI fali).

---

## Faza 6 — Godfather Bot

### 3. Father → Godfather data forward
**Checklista:** `[x] Father → Godfather data forward`
**Opis:** Father Bot šalje aggregated system reports i feature request-e ka Godfather-u (API-first, DB-fallback). HTTP klijent, forwarder logika, background task (3600s), ručni trigger endpointi.
**Implementirano 2026-07-27:**
- `src/services/godfather_client.py` — HTTP klijent sa 3s timeout-om
- `src/services/godfather_forwarder.py` — agregacija, API + DB fallback
- `src/father/routes/forwarder.py` — ručni trigger (auth-om zaštićen)
- `src/bot/father.py` — background task `_godfather_forward_loop`
- `src/database.py` — `get_godfather_sessionmaker()`
- Testovi: 3 (database), 4 (client), 7 (forwarder), 2 (routes) = 16 novih

**Godfather API verifikacija** (2026-07-27):
- ✅ `POST /api/system-report` i `POST /api/feature-request` postoje i rade
- ✅ Data format se poklapa sa onim što forwarder šalje
- ✅ Dashboard (`GET /api/dashboard`), cross-analytics (`GET /api/cross-analytics`), i summary (`GET /api/system-reports/summary`) čitaju iz `SystemReport` i `FeatureRequestLog` tabela
- 🐛 **Bug fix:** `receive_system_report` je pozivao `scalar_one_or_none()` pa `scalar_one()` na istom `Result` objektu (SQLAlchemy ga troši posle prvog poziva). Fix: čuvamo rezultat iz `scalar_one_or_none()` i koristimo ga direktno.
- 47 godfather testova prolazi
- Zatvoren krug: Father forwarder → Godfather API → DB → Dashboard/Analytics

### 4. Godfather engine — dashboard
**Checklista:** `[ ] Godfather engine (globalni dashboard)`
**Stvarni status:** ~45% urađeno (data forward radi, dashboard endpointi postoje).
**Već postoji:**
- `src/godfather/auth.py` — HMAC auth
- `src/godfather/services.py` — template listing, system report handling
- `src/godfather/routes/bots.py` — list fathers, details, takeover, system-report endpoints
- `src/godfather/routes/auth.py` — dashboard, cross-analytics, system-report-summary endpoints
- `src/godfather/routes/settings.py` — feature-request, template, feature-management endpoints
- `src/godfather/routes/health.py`
- HTTP server sa svim rutama
**Nedostaje:**
- Dashboard UI/prikaz (da li kroz Telegram bot ili web?)
- Agregacija analitike sa svih Father-a (endpointi postoje, testirani)
- Pregled child botova kroz Father-e

### 5. Template management — master template-ovi i propagacija
**Checklista:** `[ ] Template management — master template-ovi i propagacija`
**Opis:** Godfather čuva master template-e po delatnostima (frizer.toml, zubar.toml...), ažurira ih i propagira izmene na sve Father-e → Child botove.
**Zavisnost:** Zahteva #4 (engine) da postoji.

### 6. Feature propagation — Godfather → Father → Child
**Checklista:** `[ ] Feature propagation — Godfather → Father → Child`
**Opis:** Godfather prima FeatureRequest-e agregirane od Father-a, predlaže tebi da dodaš feature, i ako odobriš — propagira kroz hijerarhiju.
**Postoji osnova:** FeatureRequest sistem u child/father već radi.

### 7. Cross-Father analitika i predlozi
**Checklista:** `[ ] Cross-Father analitika i predlozi`
**Opis:** "60% child botova u kategoriji 'frizer' ima zahtev za masažom", "Isti klijent blokiran na 2 child bota", template optimizacija.

### 8. Father Bot orkestracija
**Checklista:** `[ ] Father Bot orkestracija (kreiranje, takeover)`
**Opis:** Godfather kreira novog Father-a kad jedan dostigne limit, prati stanje, preuzima ako padne.

---

## Infrastruktura i kvalitet

### 8. Onboarding — definisati i dovršiti
**Checklista:** `[x] Onboarding proces (delimično)`
**Problem:** Obeležen kao ✅ ali sa "delimično".
**Šta fali:** Nije definisano šta tačno znači "DONE" za onboarding. Treba:
- [ ] Definisan DONE kriterijum
- [ ] Integracija sa create_bot.sh
- [ ] Welcome flow za novog vlasnika
- [ ] Vodič kroz prve korake (dodaj uslugu, raspored, testiraj booking)

### 9. Deployment skripte za Father i Godfather
**Opis:** `create_bot.sh` postoji samo za child bot. Nedostaju skripte za deployment Father bota i Godfather bota.

### 10. e2e i integration testovi
**Opis:** `tests/e2e/` i `tests/integration/` postoje ali su prazni (samo `__init__.py`).
**Potrebno:**
- Integration testovi za booking flow (child → db → .ics → Telegram)
- Integration testovi za Father → child komunikaciju
- e2e testovi za kompletne flows

### 11. Monitoring
**Opis:** Plan.md poglavlje 8 definiše monitoring (systemd, health check, log rotation), ali nije eksplicitna stavka ni u jednoj fazi.
**Potrebno:**
- systemd jedinice za sva 3 nivoa (child, father, godfather)
- Health check endpointi
- Dnevni health check izveštaj
- Log rotacija (7 dana)

### 12. Godfather Telegram bot — token konfiguracija
**Opis:** Godfather Telegram bot (vlasničke komande /dashboard, /fathers, /features, /toggle_father, /propagiraj) se ne pokreće jer je `[godfather].token_encrypted` prazan u `config/config.toml`. Web API na 8002 radi; Telegram polling ne startuje (`src/bot/godfather.py:79`).
**Potrebno:**
- [ ] Uneti token godfather bota (od @BotFather, čist token) u `[godfather].token_encrypted` — `src/bot/godfather.py:45` koristi token direktno, bez `decrypt_token`
- [ ] Restartovati godfather i verifikovati `Application started` + vlasničke komande
- **Napomena:** Father bot ne koristi Telegram token (čisto web API, port 8001) — nije potrebna promena.

### 13. Kalendar u /radni_dan, /neradni_period i /raspored_override
**Zabeleženo:** 2026-08-05
**Opis:** Uključiti postojeći kalendar picker (`src/handlers/calendar.py`, `start_calendar`) u sledeće komande u `src/handlers/schedule_override.py`, da se datum bira klikom umesto ručnog unosa:
- **`/radni_dan`** — kad se pozove bez argumenata, otvoriti kalendar za izbor datuma; zatim upit za vreme (od/do) (danas: traži `<datum> <od> <do>`, greška ako nema argumenata)
- **`/neradni_period`** — kad se pozove bez argumenata, otvoriti kalendar u `mode="range"` (dva izbora: od/do) (danas: traži `<od> <do>`, greška ako nema argumenata)
- **`/raspored_override`** — kad se pozove bez argumenata, otvoriti kalendar za izbor datuma (danas: samo lista izuzetaka)
- Napomena: `/neradni_dan` već ima kalendar (primer za slediti) — `context.user_data["calendar_action"]` + `_handle_calendar_pick`
**Status:** [x] Završeno (komit `0defeca`, 2026-08-05) — kalendar u sve tri komande + `/lista_usluga`
**Potrebno:** ~~(završeno)~~

### 14. Konsolidacija obrade klijent poruka: ClientCrew / fallback / Supervisor
**Zabeleženo:** 2026-08-05
**Problem:** Dve stvari dupliraju (i jedna je mrtva) ideju "prikupljanje poruka + čuvanje pitanja/zahteva + LLM odgovor":
- **`src/father/client_crew.py`** — `analyze_and_save()` (scope filter + LLM → klasifikacija, odgovor, `save_decision`/`save_question`) se **nikad ne poziva**; u `_crew_loop` (`src/bot/father.py:116-123`) se samo instancira i loguje "ready" → mrtav/skeleton kod.
- **`src/father/routes/fallback.py`** (`POST /api/fallback`) — stvarno obrađuje klijent poruke: business kontekst, KB lookup, LLM odgovor, `_log_question`, `_save_to_knowledge_base`, `_log_cost`. To je pravi tok.
- **`src/father/supervisor_crew.py`** — dnevna analiza (24h) generiše preporuke LLM-om ali sa **generičkim promptom** koji ne čita nijednu poruku/pitanje/odluku iz baze → kontura.

**Potrebno odlučiti/urađeno:**
- [ ] Izabrati: obrisati mrtvi `ClientCrew` (fallback je dovoljan) ili ga povezati sa fallback handler-om u jedinstveni tok
- [ ] Dati `SupervisorCrew._generate_recommendations` stvarni kontekst (učitati pitanja, odluke, feature request-e iz baze pre LLM poziva)
- [ ] Razmotriti da li `ClientCrew` treba LLM uopšte — "prikupljanje i čuvanje poruka" ne zahteva LLM; LLM služi za razumevanje/odgovaranje
- [ ] Testovi za novo stanje


---

## Napomene

- **Godfather status je pogrešno prikazan u context.md:** piše samo "PostgreSQL modeli", a zapravo ima kompletan HTTP API sa auth-om, rutama i servisima (~40% gotov).
- **Admin panel (F5) i Godfather dashboard (F6) su isti feature** — predlog da se rade kao jedno.
- **Redosled izvođenja** se definiše po potrebi, ali logičan početak je Online plaćanje placeholder (mali feature) pa Godfather engine.
