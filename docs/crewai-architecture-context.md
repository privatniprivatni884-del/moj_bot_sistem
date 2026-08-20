# CrewAI Architecture Context — Session 2026-07-24

## Trenutna arhitektura (pre CrewAI)

```
🏛️ GRAND-GRANDFATHER → ❌ NE POSTOJI

👑 GODFATHER → src/bot/godfather.py (port 8002)
                ├── HTTP REST API (aiohttp)
                ├── Background: _check_silent_fathers()
                ├── Endpointi: /api/dashboard, /api/cross-analytics, /api/templates,
                │              POST /api/register-father, POST /api/system-report,
                │              POST /api/feature-request, POST /api/propagate-template
                └── DB: godfather šema (FatherRegistry, SystemReport, FeatureRequestLog)

🤵 FATHER → src/bot/father.py (port 8001)
              ├── HTTP REST API (aiohttp)
              ├── Background: _check_silent_bots(), monthly_report_loop()
              ├── Endpointi: POST /api/register-bot, POST /api/daily-report, GET /api/health
              └── DB: father šema (BotRegistry, DailyReport, MonthlyReport...)

🤵 BOT → src/bot/child/ (svaki child bot = poseban proces)
           ├── Telegram Bot (python-telegram-bot, polling)
           ├── Background: reminder_loop(), no_show_loop(), daily_report_loop()
           ├── 30+ handlera (booking, cancel, edit, import/export, wizard, guidance...)
           └── DB: child_bot_X šema (Owner, Service, Appointment, Employee...)
```

## Mapiranje novog koncepta na postojeći kod

| Novi koncept | Postojeći kod / Novi modul | Status |
|-------------|---------------------------|--------|
| 🏛️ Grand-Grandfather | `src/crews/reviewers/grand_grandfather.py` | ★ NOVO |
| 👑 Godfather (AI) | `src/crews/crews/supervisor_crew.py` (u father.py background-u) + `src/bot/godfather.py` (API) | ★ NOVO + Postoji |
| 🤵 Bot (ruter) | `src/bot/father.py` + `src/bot/child/` | Postoji (dodajemo `ai_monitor_loop`) |
| 👥 Owner Crew | `src/crews/crews/owner_crew.py` | ★ NOVO |
| 👥 Client Crew | `src/crews/crews/client_crew.py` | ★ NOVO |

## Ključni princip

Ne pravimo nove procese. CrewAI agenti su Python moduli koje postojeći `father.py` i `godfather.py` importuju i pokreću kao background taskove (isto kao `_check_silent_bots()` i `monthly_report_loop()`).

## Interaktivni feedback loop (Father → Bot → Vlasnik/Klijent)

Svaka komunikacija sa vlasnikom ILI klijentom ide isključivo kroz njegov Child Bot — nikada direktno.

```
FATHER (AI monitor) detektuje problem/priliku
       │
       ↓ upisuje u child bot bazu
FATHER → bot_questions tabela: {"question", "status": "pending"}
       │
       ↓
CHILD BOT → questions_loop() → pročita tabelu → pošalje poruku VLASNIKU
       │
       ↓
VLASNIK odgovori child bot-u
       │
       ↓
CHILD BOT → obradi odgovor → upiše u bot_answers + izvrši akciju
       │
       ↓
FATHER vidi promenu u DB → sistem se poboljšao
```

### Nove tabele (u child bot šemi)

| Tabela | Opis |
|--------|------|
| `bot_questions` | Pitanja: `{"question", "status": "pending|answered", "asked_at", "answered_at"}` |
| `bot_answers` | Odgovori: `{"question_id", "answer", "action_taken", "created_at"}` |

### Novi background task u child bot-u

- `questions_loop()` — čeka pending pitanja, šalje ih vlasniku, obrađuje odgovore

## Self-improving sistem

1. CrewAI detektuje obrazac (problem, priliku, anomaliju)
2. Father kreira pitanje u `bot_questions` ili direktnu akciju
3. Child Bot prosleđuje vlasniku/klijentu
4. Vlasnik/klijent odgovara
5. Po odgovoru: sistem se automatski konfiguriše / poboljšava

## Father Bot — operativni AI menadžer

Father Bot obrađuje sve informacije i brine o svim botovima:

- **Owner side**: prati vlasnike (onboarding, podaci, aktivnost)
- **Client side**: prati klijente (nedoumice, problemi, teškoće sa terminima)
- **Cross-bot koordinacija**: ako više botova iste delatnosti prijavi isti problem
  (npr. manjak materijala) → Father koordinira nabavku za celu grupu
- **Kampanje i promocije**: predlaže akcije na osnovu analize (pad termina,
  sezonski trendovi, neaktivni klijenti)
- **Pitanja child bot-u**: Father kaže child bot-u šta da traži od vlasnika
  (edukacija, unapređenje usluga, optimizacija rasporeda)

## Godfather — strateški AI (1x nedeljno)

- Father mu dostavi sve prikupljene informacije (ai_insights, ai_recommendations,
  trendove, zahteve, feature request-e iz svih botova)
- Godfather sumira: šta se desilo, šta je bitno, gde idemo
- Odlučuje o novim funkcionalnostima na osnovu stvarnih potreba vlasnika
- Vrši kontrolu: da li je sve ispraćeno kako treba (quality assurance sistema)
- Odluke idu nazad u sistem → Father izvršava

## Vizija

CrewAI se uvodi kao AI sloj u postojeću trostepenu arhitekturu (Child → Father → Godfather),
bez rewrite-a. Postojeći nivoi ostaju i uklapaju se u novi koncept kroz logiku i minimalne
izmene neophodne za evoluciju.

## Koncept

```
🏛️ Grand-Grandfather (AI model, retko — 1x nedeljno)
    └── Vrhovni čuvar ideologije
        └── Veto na "korporativne" odluke
            |
    👑 Godfather (AI model, 1x dnevno ili na zahtev)
        ├── Strateg / Finansijski kontrolor
        ├── Cost Gate — prati potrošnju API tokena
        └── Safety Gate — proverava bezbednost i legalnost predloga
            |
    🤵 BOT (Python — postojeći kod)
        ├── Child Bot — Telegram bot za vlasnike i klijente
        ├── Father Bot — HTTP REST API, background taskovi
        ├── Godfather Bot — HTTP REST API, dashboard
        └── Baza — PostgreSQL (3 šeme: child, father, godfather)
            |
    👥 CrewAI Posade (rade UVIEK, ne samo na zahtev)
        ├── Owner Crew (Mentor, QA/Edukator)
        │   └── Prati vlasnike kroz wizard-e, proverava podatke, edukuje
        └── Client Crew (Koordinator, Analitičar)
            └── Prati klijente, otkazivanja, unmet demand, trendove
```

## Principi

1. **Postojeći nivoi ostaju** — samo se ugrađuju u novi koncept
2. **CrewAI se ugrađuje u postojeći Father/Godfather proces** — nije poseban servis
3. **Pokreće se u background tasku** (kao `_check_silent_bots`, `monthly_report_loop`)
4. **Ima pristup istoj bazi** — čita podatke, upisuje uvide
5. **Posade rade stalno** — ne samo na zahtev, prate svaki korak, analiziraju, procenjuju

## Predlog strukture modula

```
src/crews/
├── __init__.py
├── base.py                    # Base agent + task factory, LLM config
├── owner_crew.py              # Mentor + QA/Edukator
├── client_crew.py             # Koordinator + Analitičar
├── godfather_crew.py          # Strateg, Cost Gate, Safety Gate
├── grand_grandfather.py       # Weekly review agent
├── insights.py                # Funkcije za upis u DB
└── monitor.py                 # Background loop za kontinuiranu analizu
```

## DB nove tabele (u `father` šemi)

| Tabela | Opis | Ko piše | Ko čita |
|--------|------|---------|---------|
| `ai_insights` | Uvidi: "pad termina 20%", "klijent X se žalio" | CrewAI | Bot (šalje poruku vlasniku) |
| `ai_recommendations` | Preporuke: "dodaj večernji termin" | CrewAI | Bot / Godfather dashboard |
| `ai_decisions` | Odluke: "Godfather je odobrio template Y" | Godfather AI | Bot (izvršava) |

## Integracija u postojeći kod

**Father Bot** (`src/bot/father.py`):
- Dodati `ai_monitor_loop` u `_start_background_tasks`

**Godfather Bot** (`src/bot/godfather.py`):
- Dodati `weekly_review_loop` u `_start_background_tasks`

## Kako `ai_monitor_loop` radi

```
svakih 15-30 minuta:
  1. Čita iz baze: DailyReport, UnmetDemand, Appointment, Blacklist, itd.
  2. Prosleđuje CrewAI posadama:
     - OwnerCrew → novi vlasnici u onboarding-u, sumnjivi podaci
     - ClientCrew → novi klijenti, otkazivanja, unmet demand
     - GodfatherCrew → na kraju dana, sumira
  3. Uvidi se upisuju u ai_insights, ai_recommendations
  4. Bot čita te tabele i po potrebi šalje poruke
```

## Opis posada

### Owner Crew (radi stalno)
- **Mentor**: vidi gde je vlasnik u wizard-u → sugeriše sledeći korak
- **QA/Edukator**: proverava logičnost podataka (usluga traje 5 min? cena 0?) → `ai_insights`

### Client Crew (radi stalno)
- **Koordinator**: analizira otkazivanja, no-show, unmet demand → predlaže akcije
- **Analitičar**: trendovi (najprometniji dani, koji klijenti odlaze)

### Godfather Crew (1x nedeljno)
- **Strateg**: sumira stanje svih botova, predlaže nove funkcionalnosti
- **Cost Gate**: prati potrošnju tokena
- **Safety Gate**: proverava predloge
- **Quality Assurance**: proverava da li su svi problemi ispraćeni kako treba

### Grand-Grandfather (1x nedeljno)
- Pregleda odluke Godfather-a
- Veto ako zvuči "korporativno"

---

## Otvorena pitanja — za sledeću sesiju

### 1. Employee Crew
Da li treba poseban Crew za zaposlene? Ko nema raspored, ko kasni, ko ima preklapanje?

### 2. Pristup child podacima
Kako CrewAI u Father-u čita podatke iz child_bot_X šema?
- Opcija A: Direktno preko iste PostgreSQL instance (SET search_path)
- Opcija B: Child botovi push-uju više podataka kroz API

### 3. LLM provider
- Ollama (lokalno, besplatno, privatno) ?
- OpenAI API (plaća se, brzo) ?
- Hibrid (Ollama za svakodnevno, OpenAI za Grand-Grandfather) ?

### 4. Cost Gate (za razmatranje)
Trenutno nije potreban — svaki poziv je mali (~200-500 tokena). Ako u budućnosti agenti sami odlučuju šta da analiziraju, onda dodati wrapper za brojanje tokena i dnevni limit.

### 5. Feedback mehanizam za AI greške
Dodati `was_helpful` (👍/👎) u `bot_answers` da bi se sistem sam popravljao.

### 6. Prioriteti uvida
- 🔴 Critical — odmah
- 🟡 Warning — danas
- 🔵 Info — kad stigne

### 7. Human-in-the-loop
Koje odluke NE smeju biti automatske:
- Blokiranje klijenata?
- Promena cena?
- Slanje masovnih poruka?
- Gašenje bota?

## LLM Provider — mogućnosti

Lokalno (Ollama) nije opcija — mašina ne podržava.

| Provider | Početak | Cena | Napomena |
|----------|---------|------|----------|
| **OpenAI** (`gpt-4o-mini`) | API ključ | ~0.15$/1M tokena | Najlakši setup |
| **Groq** | API ključ (free tier) | Besplatno (rate limited) | Brz, Llama 3 / Mixtral |
| **OpenRouter** | API ključ | Plaća se po modelu | Unified API za sve modele |
| **GitHub Models** | GitHub account | Besplatno | GPT-4o, Llama, Mistral |
| **Google Gemini** | API ključ | Besplatno (60 zahteva/min) | Dobar za analitiku |

## Kako se LLM odgovor povezuje sa akcijom

```
CrewAI agent → LLM poziv → strukturirani odgovor (JSON) → Python parsira → akcija
```

Primer strukturiranog odgovora:
```json
{
  "agent": "Mentor",
  "action": "ask_owner",
  "target": "owner",
  "message": "Vlasnik nema unetih usluga",
  "severity": "warning"
}
```

Python onda:
- `action == "ask_owner"` → upiše u `bot_questions`
- `action == "alert"` → loguje upozorenje
- `action == "nothing"` → preskače

Svaki mogući `action` je unapred definisan u kodu — LLM ne pokreće akcije direktno, samo predlaže.

## OpenCode uloga

OpenCode je **development tool** — pišemo kod, planiramo, review-ujemo. U produkciji sistem radi samostalno (child, father, godfather procesi). Nije deo runtime okruženja.

---

## Odluke koje treba doneti (Decision Points)

### D1: Pristup child podacima — KAKO CrewAI čita podatke?
✅ **ODLUČENO: Opcija A** — direktan DB pristup

Father čita direktno iz child_bot_X šemi preko PostgreSQL. Ako je Father bio down, kad se vrati — pokupi sve što fali. Nema gubitka podataka, nema retry mehanizma.

SQLite samo u testovima (brz, ne zahteva Docker). Produkcijski kod već na PostgreSQL.

`get_owners_for_review()` koristi običan `SELECT` bez šeme — radi na obe baze.
U produkciji konekcija dobije `SET search_path` pre upita.
Kad se pređe na PostgreSQL u potpunosti: samo obrisati `aiosqlite` iz zavisnosti i zameniti SQLite URL-ove u testovima — 5 min posla.

### D2: Gde živi SupervisorCrew?
✅ **ODLUČENO: U Father-u**

CrewAI posade su čist Python modul — ne zavise od procesa u kom su pokrenute.
Ako zatreba preseljenje u Godfather → 2 reda koda (ukloniti import iz father.py, dodati u godfather.py).
Nema izmene u supervisor_crew.py, db.py, modelima.

### D3: Migracije — Alembic
✅ **ODLUČENO: Alembic od starta**

Alembic je u zavisnostima ali nije inicijalizovan (nema alembic.ini, env.py). Biće **Task 0** u implementation planu pre bilo kakvih novih tabela. Sve nove tabele (ai_insights, ai_decisions, bot_questions, bot_answers) idu kroz migracije.

## DB strategija: Test vs Produkcija

| Sloj | Test (pytest) | Produkcija |
|------|--------------|------------|
| **Driver** | aiosqlite (SQLite) | asyncpg (PostgreSQL) |
| **Šeme** | Ignorisane (SQLite nema šeme) | `child_bot_X`, `father`, `godfather` |
| **Pristup podacima** | Sve tabele u istom namespace-u | `SET search_path` po potrebi |
| **Prednost** | Brz, bez zavisnosti, izolovan | Schema support, produkcijski ready |
| **Migracija** | — | Samo obrisati aiosqlite i zameniti URL-ove |

## Gap-ovi

### G1: LLM provider
✅ **ODLUČENO: Groq** — besplatan, brz, Llama 3 / Mixtral. API ključ. Kasnije po potrebi OpenAI/Claude za Grand-Grandfather.

### G2: Kada se pale posade — scheduling strategija
✅ **ODLUČENO: Event-driven + throttled polling**

**Princip: Ne radi ako nema potrebe.**

> **SUPERSEDED (2026-08-20):** ovaj tok je uklonjen u F5-14.
> Vidi `ai_monitor_loop` (`src/crews/father/monitor.py`) i
> `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.

Father u background petlji:
```
while True:
    owners = get_owners_with_changes()     # updated_at > last_crew_run
    clients = get_clients_with_changes()
    
    for owner in owners[:MAX_PER_CYCLE]:
        OwnerCrew(owner).run()
    
    for client in clients[:MAX_PER_CYCLE]:
        ClientCrew(client).run()
    
    await asyncio.sleep(CYCLE_INTERVAL)   # 60s
```

**Detalji:**
- `MAX_PER_CYCLE = 10` — maks LLM poziva po ciklusu (ne pravi backlog ako se vratiš posle downtime-a)
- `CYCLE_INTERVAL = 60` sekundi — ne kolidira sa prošlim ako je ciklus još aktivan (jedan po jedan)
- Skipujemo svakog owner-a/client-a čiji se podaci nisu menjali od `last_crew_run_at` — ovo je **ključna optimizacija za skaliranje**
- Ako LLM poziv failuje (timeout, rate limit, 5xx) → log + skip, ne ruši ceo ciklus
- Groq rate limit: implementirati simple throttle (max N poziva/min) da ne bi dobijali 429

**SupervisorCrew — potpuno odvojen:**
- Firi jednom dnevno (03:00), nezavisno od per-owner petlje
- Poseban `asyncio.create_task` u Father-u

**Catch-up posle downtime-a:**
- Ako je Father bio down 2 sata i ima 50 promena → ne pokreće 50 LLM poziva odjednom
- `MAX_PER_CYCLE` ograničava to: prvih 10 u prvom minutu, sledećih 10 u drugom, itd.

**Monitoring:**
- Logovati: broj LLM poziva po ciklusu, prosečno trajanje, koliko je skip-ovano
- Ovo omogućava tuning parametara bez nagađanja

### G3: Definicija akcija za insight actions
✅ **ODLUČENO: Sve ide u DB, notifikacije posle MVP**

| Action | Sada (MVP) | Kasnije |
|--------|-----------|---------|
| `alert` | Upiše u `ai_decisions` sa `severity=captical` | + Telegram/Discord notifikacija tebi |
| `ask_owner` | Upiše u `bot_questions` (`target="owner"`) | + Notifikacija vlasniku kad otvori bot |
| `suggest_reminder` | Upiše u `bot_questions` (`target="client"`) | + Automatski podsetnik kad se klijent javi |
| `nothing` | Samo log | — |

Ključno: **LLM ne izvršava akcije direktno** — samo predlaže. Father parsira action i izvršava.

### G4: was_helpful feedback
✅ **ODLUČENO: Samo čuvaj za MVP. Kasnije auto-retune.**

- Sada: samo upis u `ai_decisions.was_helpful`, nema akcije
- Kasnije: ako `was_helpful=False > 3` za isti tip odluke → automatski revidiraš prompt za taj agent
- `was_helpful=False` ne znači nužno loša odluka — client je mogao ignorisati dobar savet

### G5: Prioriteti uvida — destinacije
✅ **ODLUČENO: Isti sistem, tri nivoa, različita destinacija**

| Nivo | Ko dobija | Kad |
|------|-----------|-----|
| 🔴 Critical | Ti (hitna notifikacija) | Odmah po detekciji |
| 🟡 Warning | Daily digest | 1x dnevno |
| 🔵 Info | Samo baza + prikaz na zahtev | — |

Za MVP: svi nivoi idu u bazu, samo 🔴 i 🟡 imaju različitu oznaku.

### G6: Kada bot odgovara na pitanja — scope filter
✅ **ODLUČENO: Samo poslovna pitanja. Dvoslojni filter + monitoring.**

Bot (ClientCrew) odgovara **samo** na pitanja vezana za posao (usluge, termini, cene, pitanja vlasniku). Ne troši tokene na:

- "Kako si?", "Šta ima?" — small talk
- "Ispričaj vic" — zabava
- "Koji je tvoj omiljeni film?" — lična pitanja
- Bilo šta van definisanog biznis konteksta

**Mehanizam — dvoslojni filter:**

1. **Brzi pre-filter (regex/keyword)** — pre LLM poziva, Father proverava:
   - Ako pitanje očigledno nije poslovno → odmah "Pitajte me samo poslovna pitanja"
   - **Nula tokena potrošeno**
2. **LLM klasifikacija** — ako pre-filter nije siguran, LLM klasifikuje kao `BUSINESS` ili `NON_BUSINESS`
   - Ako `NON_BUSINESS` → ne ulazi u crew

**U prompt-u agenta:**
```
Ti si poslovni asistent za [biznis].
Odgovaraš ISKLJUČIVO na pitanja vezana za usluge, termine, cene i kontakt sa vlasnikom.
Ako pitanje nije poslovno — kažeš: "Pitajte me nešto u vezi mog poslovanja."
Ne praviš izuzetke.
```

**Filter se nadgleda u istom bot sistemu (SupervisorCrew u Father-u):**
Filter nije "podesi pa zaboravi". Isti sistem koji ga izvršava mora da prati njegovu efikasnost. Zato SupervisorCrew (živi u Father-u) dnevno analizira:

| Šta se prati | Gde se upisuje | Ko gleda |
|-------------|---------------|----------|
| Broj NON_BUSINESS uhvaćenih od strane pre-filtera (0 tokena) | `ai_insights` (tip: filter_stats) | SupervisorCrew (dnevno) |
| Broj NON_BUSINESS uhvaćenih od strane LLM klasifikacije (potrošeno tokena) | `ai_insights` | SupervisorCrew |
| Broj lažno pozitivnih (BUSINESS pogrešno označen kao NON_BUSINESS) | `ai_decisions.was_helpful` | SupervisorCrew |
| Potrošnja tokena na NON_BUSINESS koji su ipak prošli | `ai_insights` | SupervisorCrew |

**SupervisorCrew na osnovu ovoga predlaže:**
- "Pre-filter je previše agresivan — dodaj X u whitelist"
- "LLM klasifikacija troši previše na NON_BUSINESS — pooštri pre-filter"
- "Filter radi optimalno — nema promena"

Ovo je upravo razlog zašto **G6 (filter) i SupervisorCrew idu ruku pod ruku** — filter nije jednom postavljen, već se kontinuirano podešava na osnovu stvarnih podataka.

## CrewAI biblioteka — migracija

Trenutno: **lightweight wrapper** sa istim API-jem (Agent, Task, Crew) ali bez `crewai` paketa.

**Razlog:** Python 3.14 nije podržan od strane crewai (sve verzije zahtevaju `<3.14` ili `<3.13`). Numpy 1.26.x (zavisnost langchain <0.2) nema precompiled wheel za 3.14 niti C++ compiler za build.

**TODO — proveravati povremeno:**
- `pip index versions crewai` — kad se pojavi verzija koja podržava Python 3.14
- Tada: instalirati `crewai`, zameniti `src/father/crew.py` → `from crewai import Agent, Task, Crew`
- Ostali kod (owner_crew.py, client_crew.py, supervisor_crew.py) ostaje isti — samo se import menja

---

## Implementation Plan — Taskovi

### Task 0: Alembic inicijalizacija
- `alembic init` → alembic.ini, env.py
- Prva migracija: `ai_insights`, `ai_decisions`, `bot_questions`, `bot_answers`
- Test: migracija se pokreće i rollback radi

### Task 1: Scope filter (`src/father/scope_filter.py`)
- Pre-filter (regex/keyword) + LLM klasifikacija
- Integracija u Father-ov message handler
- Test: business/non-business poruke

### Task 2: DB pristup za crew-ove (`src/father/crew_db.py`)
- `get_owners_with_changes()`, `get_clients_with_changes()`
- `save_insight()`, `save_decision()`, `save_question()`

### Task 3: OwnerCrew (`src/father/owner_crew.py`)
- CrewAI posada za vlasnika
- LLM → strukturirani odgovor → DB
- Test: mock LLM, proveri upis

### Task 4: ClientCrew (`src/father/client_crew.py`)
- Isto, ali za klijente
- Scope filter se poziva pre ulaska u crew
- Test: mock LLM, proveri upis + filter

### Task 5: SupervisorCrew (`src/father/supervisor_crew.py`)
- Dnevna analiza filter statistike
- Predlog za podešavanje filtera
- Test: mock podaci, proveri predlog

### Task 6: Father integracija (`src/bot/father.py`)
- Background task za crew loop
- Groq SDK setup
- Config (API key, MAX_PER_CYCLE, CYCLE_INTERVAL)

### Task 7: Groq dependency + config
- `pyproject.toml`: + `groq` SDK
- `config/` + `.env.template`: Groq API key

## Pregled izmena

| Tip | Fajl | Task |
|-----|------|------|
| ✅ Izmena | `src/bot/father.py` | Task 6 |
| ✅ Izmena | `src/models/father.py` | Task 0 (Alembic generiše) |
| ✅ Izmena | `pyproject.toml` | Task 7 |
| ✅ Izmena | `.env.template` | Task 7 |
| 🆕 Novo | `src/father/scope_filter.py` | Task 1 |
| 🆕 Novo | `src/father/crew_db.py` | Task 2 |
| 🆕 Novo | `src/father/owner_crew.py` | Task 3 |
| 🆕 Novo | `src/father/client_crew.py` | Task 4 |
| 🆕 Novo | `src/father/supervisor_crew.py` | Task 5 |
| 🆕 Novo | Alembic fajlovi | Task 0 |
