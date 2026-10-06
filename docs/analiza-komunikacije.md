# Analiza komunikacije child ↔ father ↔ godfather

Status: **DRAFT — za dizajn sesiju sa vlasnikom (2026-08-06).**

Svrha dokumenta: kompletna analiza postojećih tokova komunikacije između
child botova, father servisa i godfather servisa, uključujući **uslov skaliranja
na 1000 child botova**, kao osnova za dizajn sesiju o regulisanju tih tokova.

Sve tvrdnje su **potvrđene** čitanjem koda i proverom pokrenutih procesa
(osim gde je izričito označeno kao procena).

## 1. Arhitektura — 3 nivoa

- **Child** — Telegram bot jednog biznisa (`python -m src.bot.child.main <bot_id>`),
  svaka šema u bazi. Vlasnik i klijenti komuniciraju sa ovim botom.
- **Father** — aiohttp servis na `127.0.0.1:8001` (jedna šema `father`).
  Registruje child botove, skuplja izveštaje, vrti crews, šalje mesečne
  izveštaje, prati tihe botove. (`src/bot/father.py`)
- **Godfather** — aiohttp na `127.0.0.1:8002` + **opcioni Telegram bot**
  (token iz `cfg.godfather`), šema `godfather`. Cross-analitika, feature
  requesti, šabloni, AI revizija eskalacija. (`src/bot/godfather.py`)

## 2. Kanali komunikacije

### 2.1 Child → Father (HTTP, auth: `BOT_MASTER_KEY` u `X-API-Key`)

| Kanal | Endpoint | Kada | Status |
|---|---|---|---|
| Registracija | `POST /api/register` | na startu childa (`src/bot/child/startup.py:61`) | ✅ radi |
| Dnevni izveštaj | `POST /api/report` | 22:00 + `/izvestaj` (`src/services/reporter.py:62`) | ✅ radi |
| Analitika | `POST /api/aggregate` | — | ⛔ niko ne poziva (`send_analytics_to_father` nema caller-a) |
| Dogadjaji | `POST /api/event` | otkazivanja, notifikacije (`src/handlers/cancel.py:109`, `booking_notifications.py:118`) | ✅ radi |
| Pitanje→odgovor | `POST /api/fallback` | slobodan tekst vlasnika (`src/handlers/fallback.py:11`) | ✅ radi, **bez auth** |

### 2.2 Father → Owner (father šalje direktno preko child bot tokena)

- Mesečni izveštaj: `_send_telegram(bot.token_encrypted, owner_id)` — `src/services/monthly_report.py:80`.
- Ovo je **jedini** pravac gde father sam dopire do vlasnika.

### 2.3 Father → Godfather (svakih 1h)

- System report (`POST /api/system-report`) i feature requesti
  (`POST /api/feature-request`), sa fallback-om na direktan DB upis
  (`src/services/godfather_forwarder.py`).

### 2.4 Godfather → Owner (preko godfather Telegram bota)

- Komande: `/start /dashboard /fathers /analytics /features /templates
  /propagiraj /toggle_father /alert` (`src/godfather/telegram/__init__.py`).
- Alerti: tihi fatheri (`src/godfather/telegram/alerts.py`).

### 2.5 Child → Owner (unutar childa)

- Dnevni izveštaj, podsetnici, no-show, promocije, pitanja
  (`questions_loop`, `src/bot/child/startup.py:83`).

## 3. Tok "otkucam → dobijem odgovor" (radi)

Slobodan tekst vlasnika u child botu → nije komanda/meni/vodič → pada na
`fallback_handler` (registrovan poslednji, `src/bot/child/main.py:195`) →
`POST /api/fallback` → father gradi biznis-kontekst iz vlasnikove šeme,
proveri Knowledge Base, inače Groq LLM → odgovor na srpskom
(`src/father/routes/fallback.py`). Dobri odgovori se keširaju u KB.

To je jedini živi tok "pitanje → odgovor".

> **SUPERSEDED (2026-08-20):** sekcije 4-5 opisuju stari `_crew_loop` / stare crew
> module koji su uklonjeni u F5-14. Vidi `ai_monitor_loop`
> (`src/crews/father/monitor.py`) i
> `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.

## 4. Ključne rupe (tokovi)

**A. Proaktivne poruke iz crews nikad ne stignu do vlasnika.** Sve se upiše u
DB, ništa se ne dostavi:
- `OwnerCrew.run()` → `AIDecision` (`action: ask_owner`) — niko ne čita
  (`src/father/owner_crew.py`).
- `ai_monitor_loop` → `AIInsight` — niko ne čita (`src/crews/father/monitor.py`).
- `ClientCrew.analyze_and_save` → father šema `BotQuestion` — niko ne čita
  (`src/father/client_crew.py`).
- `SupervisorCrew` → `AIInsight` (supervisor_analysis) — niko ne čita
  (`src/father/supervisor_crew.py`).

**B. Child ask-owner flow je mrtav kod.** `questions_loop` + `handle_bot_answer`
postoje (`src/bot/child/startup.py`), ali niko ne kreira
`BotQuestion(status="pending")` u child šemi → vlasnik nikad ne dobije pitanje.

**C. Klijentska pitanja ne idu vlasniku uživo.** Neprepoznat tekst klijenta →
`UnmetDemand` + generički odgovor (`src/handlers/unmet_demand.py`); vlasnik vidi
samo broj u dnevnom izveštaju ili `/neostvareni_zahtevi`. Nema prosleđivanja.

**D. Dva paralelna crew stack-a se ne dodiruju** (`src/father/*` stari vs
`src/crews/father/*` novi): drugačije tabele, drugačiji modeli. Stari
`ClientCrew` se u `_crew_loop` čak ni ne poziva (samo se instancira,
`src/bot/father.py:118-123`).

**E. Fallback endpoint nije zaštićen** — jedini `/api/fallback` bez
`@require_auth`.

**F. Tihi pad** — child ne odgovori ništa kad father nije dostupan
(`src/handlers/fallback.py:34-39`); nema rate-limita na child strani.

**G. Bez memorije** — fallback je one-shot, bez follow-up konteksta.

## 5. Skalabilnost na 1000 child botova

### 5.1 Konekcije na bazu — kritično

`_get_child_sm` u fallback-u pravi **po-child engine** (`src/father/routes/fallback.py:165`)
kroz `get_engine`, koji kešira po `(url, db_schema)` sa `pool_size=5, max_overflow=10`
(`src/database.py:29`). Na 1000 botova → 1000 keširanih engine-a × do 15 konekcija
= do ~15.000 konekcija. Postgres default je ~100. Keš (`_engines`/`_sessionmakers`)
se nikad ne čisti (`src/database.py:13-14`). Fallback sa 1000 botova → ispumpavanje
konekcija.

### 5.2 Crews bez change-detection

`get_owners_with_changes` (`src/crews/father/db.py:97`) — **nema filtriranja
promena**: svakih 60s skenira SVH 1000 šema (1000 upita/ciklus) da bi odabrao
prvih 10. Uz `MAX_PER_CYCLE=10` pun krug kroz 1000 botova traje ~100 min —
pri 60s ciklusu nikad ne stižeš do kraja (starvacija). I `_crew_loop` i
`ai_monitor_loop` analiziraju iste vlasnike istovremeno → dupli LLM trošak
(~28.800 poziva/dan pri full scale) i spam istih insigta (nema dedup).

### 5.3 Pull petlje O(N), sekvencijalne

`_feature_request_pull_loop` svakih 1h: 1000 sekvencijalnih upita
(SET search_path po sesiji, `src/bot/father.py:169-189`). `monthly_report_loop`
1. u mesecu: 1000 sekvencijalnih Telegram HTTP poziva (`src/services/monthly_report.py:140-141`).
Bez batch/concurrency → minuti do sati zablokiranog loop-a.

### 5.4 Globalni circuit breaker

Fallback circuit breaker je jedan za ceo father (`src/father/routes/fallback.py:29-31`).
Jedan child bot sa LLM greškama → svih 1000 botova dobija "ne mogu da odgovorim"
5 min. Nema ni per-bot rate limita.

### 5.5 SQL injection rizik raste sa brojem botova

`bot.bot_id.replace("-", "_")` se ubacuje u `SET search_path` / `{q}.` u sirovom
SQL-u (`src/bot/father.py:171`, `src/crews/father/db.py:102`). Sa 1000 registrovanih
botova (registracija na startu, bez sanitizacije ID-a) — jedan pokvaren/zlonamerni
bot može da upiše proizvoljan `bot_id` → injekcija pri pull-ovanju.

### 5.6 Rast podataka

AiInsight spam (nema dedup), 1000 DailyReport/dan, KB i BotQuestion po pitanju.
Agregacije na dashboard-u ostaju OK, ali insigti nekontrolisano rastu.

## 6. Kako 1000 botova menja dizajn

| Oblast | Trenutno | Potrebno za 1000 |
|---|---|---|
| Analiza vlasnika | pun sken svih šema svakih 60s | event-driven (child već šalje `/api/event`) + `last_analyzed_at` diff |
| LLM trošak | 2 loop-a, bez dedup | jedan stack, throttling po severity+vremenskom prozoru, dedup |
| Konekcije | engine po child šemi | jedan deljeni engine (kvalifikovana imena) umesto po-šema |
| Fallback zaštita | globalni CB | per-bot rate limit + CB + auth |
| Pull/Telegram | sekvencijalno | asyncio.gather + semaphore |
| bot_id | neproveren | validacija/sanitizacija pri registraciji |

## 7. Otvorena pitanja za dizajn sesiju

1. Šta vlasnik sme da očekuje: (a) pasivno pitanje→odgovor (postoji),
   (b) proaktivna pitanja bota (treba dostavljati), (c) klijentska pitanja
   prosleđena vlasniku (treba uvezati).
2. **Event-driven arhitektura ili batch skeniranje** — ovo diktira sve ostalo
   (change detection, konekcije, trošak).
3. Jedan dostavni mehanizam: komponenta koja čita insigte/pitanja i šalje
   vlasniku preko child tokena (uz throttling i dedup).
4. Koji crew stack ostaje: `src/father/*` ili `src/crews/father/*`.
5. Auth, rate-limit i tihi pad za fallback.
6. Memorija razgovora — da li treba konverzacija sa follow-up.
