# Spec dizajna: hibridna komunikacija child ↔ father + Q&A loop za vlasnika

> **Status:** DRAFT — na potvrdi vlasnika pre implementacije.
> **Datum:** 2026-08-06
> **Uslov skaliranja:** father servis mora da radi sa **1000 child botova**.

Ovaj spec proizilazi iz `docs/analiza-komunikacije.md` i dizajn sesije sa
vlasnikom. Sve odluke označene ✅ su potvrđene na sesiji.

## 1. Odluke usaglašene na sesiji

| # | Odluka | Zaključak |
|---|--------|-----------|
| D1 | Arhitektura | ✅ **Hibrid**: event log (`BotEvent`) + vodostaj (`last_analyzed_at`) umesto O(N) skena šema |
| D1b | Crew stack | ✅ **Novi** (`src/crews/father/*` + `src/crews/godfather/*`); stari (`src/father/*`) se uklanja |
| D2 | Dostava vlasniku | ✅ **Direktno, što pre** — pitanje za vlasnika ide odmah, uz identitet klijenta |
| D3 | Real-time vs batch | ✅ Pitanja **odmah**; analize/alerti jednom dnevno uz izveštaj |
| Q1 | Kad se prosleđuje | ✅ **Samo kad bot ne zna** (fallback `unknown`/`out_of_domain`) |
| Q2 | Kako vlasnik odgovara | ✅ **Inline dugmad**: [Odgovori klijentu] i [Odgovori svima sa istim pitanjem] |
| Q3 | Izveštaji | ✅ **Odvojene poruke** (dnevni pregled, mesečni presek) + mesečni izveštaj dobija metrike pitanja/odgovora i "ušao ali nije zakazao" |
| Q4 | Metrika "ušao al' nije zakazao" | ✅ Klijent koji je ušao, pogledao meni/opcije, a **nije zakazao** |
| Q5 | KB caching odgovora | ✅ **Da, uz opciju vlasniku** — dugme "Neka bot ubuduće sam odgovara" → čuva u KB |
| Q6 | Grupisanje pitanja | ✅ **Bag-of-words + prag sličnosti** |
| Q7 | Konkurentnost | ✅ Father orkestrira **mnogo klijenata i vlasnika istovremeno** → per-bot izolacija, bez deljenog globalnog stanja |

## 2. Cilj

Omogućiti zatvoren Q&A loop: klijent pita → bot odgovori ako zna → ako ne zna,
prosledi vlasniku odmah sa identitetom klijenta → vlasnik odgovori pojedinačno
ili grupno (isto pitanje više klijenata) → odgovor stigne klijentu. Uz to,
dnevni i mesečni pregled aktivnosti, i sve da skalira na 1000 botova.

## 3. Hibrid: event log + vodostaj

### 3.1 Trenutni problem
`ai_monitor_loop` svakih 60s zove `get_owners_with_changes` koji skenira **svih
1000 šema** (upit po botu) da bi odabrao 10 — O(N) svaki ciklus, starvacija
pri 1000 botova (`src/crews/father/db.py:97`).

### 3.2 Rešenje
1. **Child šalje event** na značajne akcije (`/api/event` već postoji,
   `src/father/routes/events.py`). Proširiti set tipova (videti §5).
2. **Father** upisuje u `BotEvent` i ažurira `last_event_at` na `BotRegistry`.
3. **`ai_monitor_loop`** čita jednu tabelu umesto 1000 šema:
   `BotEvent WHERE processed = false GROUP BY bot_id` → dobije listu botova sa
   promenama → analizira **samo njih** → `processed = true`, `last_analyzed_at = now`.
4. **Throttle/dedup:** bot se ne analizira češće od konfigurisanog prozora
   (predlog: 15 min) — čuva LLM trošak; identičan insigt se ne upisuje ponovo.

### 3.3 Data model (father šema)
- `BotEvent` — dodati kolonu `processed BOOLEAN DEFAULT false` (ako ne postoji).
- `BotRegistry` — koristiti postojeće `last_report_at`; dodati
  `last_event_at`, `last_analyzed_at` (vodostaji).

### 3.4 Pouzdanost event-ova (ne smeju se izgubiti)
Event je trenutno fire-and-forget — ako father padne, događaj se izgubi i
hibrídna detekcija preskoči taj bot. Rešenje:
- **Child-side pending queue:** child upisuje event lokalno
  (`pending_events` u child šemi, `sent=false`), šalje father-u; pri uspehu
  markira `sent=true`. Retry (uz backoff) na svaki ciklus.
- **Idempotencija:** father primenjuje `processed`/`event_id` da dupli retry ne
  izazove duplu analizu ili duplu eskalaciju.
- **Safety-net:** `_check_silent_bots` (postoji) i dalje hvata botove bez
  `last_event_at`/`last_report_at` — neka tiho pali bot ne prođe nezapaženo.

## 4. Q&A loop (klijent → vlasnik)

### 4.1 Escalation (samo kad bot ne zna)
1. Klijent šalje slobodan tekst na child bota → `fallback_handler`
   (`src/handlers/fallback.py`) šalje father `/api/fallback`.
   - **Dopuna payload-a:** uz `bot_id` i `text` dodati `sender_id`,
     `sender_name`, `role` (da father zna ko pita).
2. Father odgovori (KB → LLM):
   - `type=answer` → child odgovori klijentu, kraj.
   - `type=unknown|out_of_domain` → **eskalacija** (§4.2).
3. `fallback_handler` sada šalje i `BOT_MASTER_KEY` (fallback je trenutno
   jedini endpoint bez auth, `src/father/routes/fallback.py:180`).
4. **Kopija ka klijentu:** pri eskalaciji child odgovori klijentu
   "Prosleđujem vaše pitanje vlasniku, javićemo se." — klijent nije ostavljen
   bez poruke.

### 4.2 Eskalacija i rutiranje (child-side, jer child drži Telegram bot vlasnika)
1. Child upiše pitanje u **child šemu**: `BotQuestion(status=pending)`
   + novi atribut `client_telegram_id` (+ normalizovan tekst pitanja za grupisanje).
2. Child pošalje father event `client_question` (za evidenciju/stats).
3. Postojeći `questions_loop` (`src/bot/child/startup.py:83`) dostavi vlasniku:
   - poruka: `Klijent {ime} pita: {pitanje}`
   - **kontekst (iz fallback response-a):** detektovana usluga/radno vreme ako
     ih je LLM prepoznao — vlasnik bolje odgovara bez dodatnog traženja.
   - inline dugmad: `[Odgovori klijentu] [Odgovori svima sa istim pitanjem]`
4. **Grupisanje:** ako već postoji otvoreno `BotQuestion` sa istim
   normalizovanim tekstom → ne šalje se nova poruka vlasniku, već se klijent
   dodaje u grupu (članovi grupe = klijenti sa istim pitanjem u otvorenom prozoru).
5. **Rutiranje odgovora (novi child handleri) — reply sesija sa timeout-om:**
   - `[Odgovori klijentu]` / `[Odgovori svima...]` → child odgovori
     "Ukucajte odgovor." i postavi `context.user_data["_reply_target"] =
     {question_id, mode: single|group, expires_at}` (npr. 10 min).
   - **Samo sledeći** slobodan tekst vlasnika unutar prozora tretira se kao
     odgovor (hvata `handle_bot_answer`, `src/bot/child/startup.py:122`) →
     šalje se ciljnom klijentu / grupi preko child bota → `BotQuestion.status=
     answered`, `BotAnswer` upis → event `question_answered` father-u.
   - Ako prozor istekne ili se ne klikne dugme → tekst vlasnika ide normalno
     (fallback/vodič), ne guta se — **nema konflikta sa vlasnikovim pitanjima botu**.
   - **KB caching (Q5):** posle odgovora vlasniku se ponudi dugme
     **"Neka bot ubuduće sam odgovara"** → odgovor se čuva u child `KnowledgeBase`
     (normalizovano pitanje + odgovor) → sledeći put fallback odgovori iz KB
     bez eskalacije.
6. Pitanje koje nije odgovoreno ostaje `pending/asked` i ulazi u dnevni pregled.
7. **Podsetnik vlasniku:** ako je pitanje `asked` a neodgovoreno duže od N sati
   (predlog: 4h radnog vremena), child pošalje kratak podsetnik. Nakon kraja
   dana → u dnevnom pregledu.

### 4.3 Izveštaji
- **Dnevni pregled pitanja** (odvojena poruka, recimo uz postojeći dnevni
  izveštaj 22h): lista pitanja sa statusom (odgovoreno/neodgovoreno) +
  broj po normalizovanom pitanju.
- **Mesečni presek poruka** (odvojena poruka): ukupno pitanja, odgovoreno,
  grupisano po pitanju.
- **Mesečni izveštaj** (postojeći, `src/services/monthly_report.py`) dobija:
  broj pitanja, broj odgovora, **"ušao na bota ali nije zakazao"**.
- Izvor za mesecne metrike: father agregira `client_question`/`question_answered`
  event-e (father šema) — bez skeniranja child šema.

### 4.4 Razrešenje overlap-a handlera (dupli odgovor klijentu)
Trenutno klijentov slobodan tekst prolazi kroz OBA handlera:
`unmet_demand_handler` (odgovori "Izvinite, nisam razumeo") **i**
`fallback_handler` (father LLM odgovor) → klijent dobije dve poruke
(`src/handlers/unmet_demand.py:103`, `src/bot/child/main.py:146`+`195`).

Rešenje u Q&A loop-u:
- `fallback_handler` preuzima klijentski poslovni tekst (KB → LLM → eventualna
  eskalacija). `unmet_demand` se svodi na: logovanje `UnmetDemand` + detekcija
  feature-requesta + kratka kopija kad father nije dostupan — **bez generičke
  poruke** koja bi se duplirala.
- Tačno razdvajanje odgovornosti (ko šta hvata) se definiše na implementaciji,
  uz test koji osigurava tačno **jedan** odgovor klijentu po poruci.

### 4.5 Anti-spam / flood zaštita
Da vlasnik ne bude preplavljen i da LLM trošak ne izmakne kontroli:
- **Per-client throttling:** isti klijent max X eskalacija/dan (predlog: 3),
  max Y fallback poziva/dan (predlog: 10).
- **Cap eskalacija po botu:** max Z otvorenih/neodgovorenih pitanja isto
  vremeno (predlog: 5); preko toga se ne eskalira, samo se loguje.
- **Dedup otvorenih:** isto normalizovano pitanje istog klijenta u otvorenom
  prozoru → bez nove poruke vlasniku.
- Rate limiteri žive per-bot/per-client (bez globalnog stanja, §8a).

### 4.6 LLM budžet i monitoring
- **Budžet po botu/dan:** konfigurisan cap (predlog: N poziva ili M EUR); pri
  prekoračenju fallback odgovara iz KB, bez LLM-a, dok se budžet ne resetuje.
- **Monitoring:** koristiti postojeći `AiCostLog`; godfather već ima
  `/api/ai/cost` i `/api/ai/circuit-breaker` — prikazati fallback uspešnost,
  latenciju i trošak po botu. Alert na pad uspešnosti ispod praga.

### 4.7 Quiet hours za vlasnika
- Konfigurisan interval (predlog: 22h–9h) u kome se **eskalacije ne šalju
  odmah** — grupišu se i dostave na početku radnog vremena (uz napomenu
  "pristiglo tokom noći").
- Dnevni pregled i podsetnici se takođe ne šalju u quiet hours.
- Sve ostalo (izveštaji po rasporedu) ostaje kako je.

## 5. Event vocabulary (child → father)

| Tip | Payload | Pali change-detection za crews? |
|-----|---------|---------------------------------|
| `new_booking` | appointment_id, service, datetime | ✅ |
| `cancellation` | appointment_id | ✅ |
| `no_show` | appointment_id | ✅ |
| `client_question` | question_text, normalized, client_telegram_id, client_name | ✅ |
| `question_answered` | question_id, answer_text, mode, target_count | ✅ |
| `owner_config_change` | vrstа izmene (services/schedule/employees) | ✅ |
| `client_visit` | client_telegram_id, client_name | ne (samo za metriku "ušao al' nije zakazao") |

Napomena: postojeći pozivi `send_event_to_father` (cancel/booking) ostaju;
dogovaramo tačan skup na implementaciji.

## 6. Skaliranje na 1000 botova

| Mera | Rešava |
|------|--------|
| Change detection (dogovoren) | O(N) sken šema → samo botovi sa promenama |
| **Deljeni engine** za fallback: jedan engine + `SET search_path` po sesiji / kvalifikovana imena umesto engine po child šemi | ~15.000 konekcija → ~15 |
| **Per-bot rate limit + per-bot circuit breaker** u fallback-u | globalni CB guši svih 1000 |
| **Auth na fallback** (BOT_MASTER_KEY) | bezbednost |
| **Sanitizacija bot_id pri registraciji** (allowlist `[a-z0-9-]+`) | SQL injection kroz `SET search_path` |
| **asyncio.gather + semaphore** za pull petlje i Telegram slanje | sekvencijalno → paralelno |
| **Per-bot izolacija i konkurentnost (Q7)** | father istovremeno orkestrira mnogo klijenata i vlasnika: bez deljenog globalnog stanja (globalni CB = anti-pattern), rate limit po botu, throttling po vlasniku, vezane konekcije |
| **Verifikacija auth na svim rutama (i godfather)** | pregledati da li svaka ruta ima `require_auth`; fallback dobija auth (poč. §4.1); godfather rute proveriti i dopuniti |
| **Load test 1000 botova** | smoke/stress test (simulacija N botova, konkurentni fallback+event) — deo acceptance kriterijuma pre merge-a |
| **Benchmark/health-score za nove fajlove** | novi fajlovi ≤400 linija (kućni red); benchmark.sh se proširuje na nove komponente |
| Konsolidacija stack-a + brisanje mrtvog koda | dupli LLM trošak, konfuzija |

## 7. Konsolidacija (D1b)

- Ostaje: `src/crews/father/*` (ai_monitor_loop, owner/client crew,
  escalation, cost tracking) i `src/crews/godfather/*`.
- Uklanja se iz `src/bot/father.py`: `_crew_loop` i `_supervisor_loop`
  (stari `OwnerCrew`/`ClientCrew`/`SupervisorCrew` iz `src/father/*`).
- Brišu se: `src/father/owner_crew.py`, `src/father/client_crew.py`,
  `src/father/crew_db.py`, `src/father/supervisor_crew.py` (posle migracije
  na novi `AiInsight`/`AiDecision` model set).
- Mrtav kod za čišćenje: `send_analytics_to_father` + `/api/aggregate`,
  stara `AIDecision`/`AIInsight`/father-`BotQuestion` tabela.

## 8. Metrika "ušao na bota ali nije zakazao" — rešeno (Q4)

Definicija (potvrđena): klijent koji je **ušao, pogledao meni/opcije, a ništa
nije zakazao**.

Trenutno **ne postoji izvor**: `ClientHistory` se ažurira tek pri zakazivanju/
no-show (nema praćenja poseta, `src/bot/child/handlers.py:99` start handler ne
loguje). Rešenje:
- Child pri `/start` **i prvoj interakciji** klijenta šalje event `client_visit`
  (`client_telegram_id`, `client_name`, `action`).
- Metrika po periodu: **distinct klijenti sa aktivnošću** (start/meni/interakcija)
  minus **klijenti sa potvrđenim terminom** u periodu.
- Father agregira iz `client_visit` event-ova (father šema) — bez skeniranja
  child šema.

## 8a. Konkurentnost (Q7)

Father mora da orkestrira **dosta klijenata i vlasnika u isto vreme**:
- **Bez deljenog globalnog stanja** — globalni circuit breaker (`fallback.py:29`)
  se zamenjuje **per-bot** CB-om i rate limitom (jedan kvar ne sme da guši ostale).
- Svi per-request resursi (rate limiter, CB, košarice) žive po `bot_id` ključu
  (dict sa LRU eviction, ne rastu beskonačno).
- Konkurentno izvršavanje preko asyncio (gather + semaphore); izbegavati
  sekvencijalne petlje po botu unutar jednog task-a bez ograničenja.
- Konekcije vezane (bounded pool), bez engine-a po child šemi (§6).

## 9. Faze implementacije (predlog)

1. **Faza A — hibrídna detekcija:** `processed` na `BotEvent`, vodostaji,
   `ai_monitor_loop` na event log, sanitizacija bot_id, **child-side event
   queue + retry (§3.4)**.
2. **Faza B — fallback hardening:** auth, per-bot CB/rate limit, **anti-spam
   (§4.5)**, deljeni engine, tihi pad, proširen payload (sender_id/sender_name/role),
   **razrešenje duplog odgovora (§4.4)**, **LLM budžet + monitoring (§4.6)**.
3. **Faza C — Q&A loop:** child `BotQuestion` sa client identity, inline
   dugmad, **reply sesija sa timeout-om (§4.2.5)**, rutiranje (single/group),
   event-i `client_question`/`question_answered`, **quiet hours (§4.7)**,
   podsetnik vlasniku, kopija klijentu, KB caching dugme.
4. **Faza D — izveštaji:** dnevni pregled, mesečni presek, metrike u mesečnom
   izveštaju + `client_visit` metrika.
5. **Faza E — konsolidacija:** uklanjanje starog stack-a, mrtvog koda,
   verifikacija auth na svim rutama (uklj. godfather).

Svaka faza: testovi (po kućnom redu), ruff, coverage ≥90%, ledger update,
**load test 1000 botova kao acceptance kriterijum**.

## 10. Otvorena pitanja

Sve stavke sa dizajn sesije su rešene (Q1–Q7) + dodaci dogovoreni na pregledu
(dupli odgovor, pouzdanost event-a, reply sesija, anti-spam, LLM budžet,
quiet hours, podsetnik, kontekst u eskalaciji, auth verifikacija, load test).
Preostaje samo potvrda spec-a od strane vlasnika pre početka implementacije.
Sitnice koje se detaljišu na implementaciji (ne menjaju dizajn): tačan skup
event tipova (§5), prag sličnosti za bag-of-words, parametri throttle/quiet
hours prozora i budžeta.
