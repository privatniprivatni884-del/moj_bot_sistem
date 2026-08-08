# Migracija na Python 3.12 + Supervisor sa CrewAI — Design

> Datum: 2026-08-08
> Status: Design — čeka odobrenje vlasnika pre implementacije

## 1. Problem (remediation — zašto se radi)

Postojeće stanje:
- Sistem radi na **Python 3.14.6** (jedini interpreter na sistemu; provereno `which python3*`).
- Vlasnik želi supervisor sistem: podaci se agregiraju ("sami slažu"), a **CrewAI agenti** (Strateg + Safety Gate) ih obrađuju u izveštaje/analize.
- **CrewAI se ne može instalirati na Python 3.14.6** — verifikovano `pip install --dry-run crewai==0.11.2`:
  - CrewAI 0.11.2 vuče `langchain>=0.1.0,<0.2.0` → `langchain 0.1.20`.
  - `langchain 0.1.20` zahteva `numpy<2,>=1` → `numpy 1.26.4`.
  - `numpy 1.26.4` **nema precompiled wheel za cp314** (postoji samo numpy 2.5.1+ za py3.14).
  - pip pokušava da kompajlira numpy iz source → sistem **nema `g++`/`clang++`** (samo `gcc`) → `metadata-generation-failed`.
  - Čak i sa `g++`, stari numpy na Python 3.14 ima C-API rizik.
- Sistem nema `pyenv`, `uv`, niti drugi Python na PATH-u; `dnf` (Fedora 44) nudi `python3.12` i `python3.11` pakete.

**Remedijacija:** prelazak celog sistema na **Python 3.12** — jedini interpreter sa precompiled wheel-ovima za ceo dep set (uključujući numpy 1.26.4) i zvanično podržan od strane CrewAI 0.11.2 (`requires-python >=3.10,<4.0`).

## 2. Mitigation (kako se ublažavaju rizici)

| Rizik | Mitigacija |
|-------|-----------|
| Zamenjen interpreter pokvari postojeći kod | Backup punog dep seta (`pip freeze`), pun test suite pre/posle, `check_house_rules.sh` gate |
| Botovi u produkciji padnu tokom zamene | Stari `.venv` se ne briše dok novi ne prođe ceo suite; restart botova tek posle zelenih testova |
| Backup skripta / crontab / deploy zavise od `.venv` putanje | Inventar svih referenci (već nađeno: `deploy.sh`, `setup-system.sh`, `check_system.sh`, `child-bot@.service`) — ažurira se u istom task-u |
| Cryptography/pydantic (osetljivi dep) nova verzija | Pin-ovi iz `pyproject.toml` se zadržavaju; bez nadogradnje verzija — samo ponovna instalacija istih na 3.12 |
| Groq rate-limit (100k tokena/dan) i dalje aktivan | Supervisor LLM putanja ostaje iza `FATHER_AI_ENABLED` flag-a (default `false`); heuristika radi u međuvremenu |
| CrewAI povlači stare langchain/numpy verzije | Testira se `pip install crewai` na 3.12; ako i tu pukne, padamo na `AsyncGroq` plan (plan B, sekcija 8) |
| WSL environment (bez systemd) — `/opt/moj_bot_sistem` ne postoji | Systemd template se ne aktivira; dokumentuje se da je za produkcijski Linux server, ne za WSL dev |

## 3. Procena trajanja

| Faza | Trajanje |
|------|----------|
| Instalacija python3.12 + kreiranje novog venv-a | ~10-15 min |
| Instalacija svih deps na 3.12 (12 direktnih + ~40 tranzitivnih) | ~10-20 min (mreža) |
| Full test suite na 3.12 + kućni red | ~5-10 min |
| CrewAI instalacija + verifikacija | ~10-15 min |
| Supervisor implementacija (TDD) | ~1-2 sata (3 faze: dnevno/nedeljno/mesečno) |
| Restart botova na 3.12 + verifikacija | ~15 min |
| **Ukupno (sve)** | **~2.5-3.5 sata** |

## 4. Arhitektura

```
Python 3.12 (jedini interpreter, .venv zamenjen)
│
├── Godfather (8002) ── godfather_ai_loop (WeeklyReview)      [ostaje]
├── Father (8001) ──┬── ai_monitor_loop (heuristika/LLM)      [ostaje, gated]
│                   └── supervisor_loop (NOVO)                [dnevno/nedeljno/mesečno]
│                        ├── agregacija (DB) → SupervisorReport
│                        ├── heuristika (rules.py) → items/critical
│                        └── CrewAI (Strateg+Safety) → AiDecision  [gated FATHER_AI_ENABLED]
└── Child (frizer-*) ── novi kod fix-ovi                        [ostaje]
```

### Ključne odluke iz brainstorminga
1. **Venv strategija:** zamena postojećeg `.venv` (py3.14) novim na 3.12 — jedan interpreter, bez paralelnih venv-a.
2. **CrewAI:** uključen u ovaj plan (vlasnik je izabrao "sve"). LLM/agent putanja gated preko `FATHER_AI_ENABLED` (default `false`), heuristika je aktivan put.
3. **Supervisor izlaz:** samo DB za sada (`supervisor_reports` tabela + `AiInsight` + eskalacije); Telegram slanje vlasniku dolazi sa godfather dashboard-om kasnije.
4. **Supervisor nivo:** father-operativni (dnevno/nedeljno/mesečno); godfather `WeeklyReview` ostaje zaseban (strateški). Mesečni supervisor čita postojeće `MonthlyReport`/`DailyReport` tabele i radi analize — ne duplira upise.

## 5. Komponente

### 5.1 Migracija na Python 3.12
- `dnf install python3.12` (sudo).
- Kreiranje novog `.venv` na 3.12 (stari se čuva do zelenog suite-a).
- `pip install -e .` + `pip install -e ".[dev]"` (zadržavaju se pin-ovi iz `pyproject.toml`).
- `crewai==0.11.2` dodat u `pyproject.toml` kao opcionalna zavisnost (`[project.optional-dependencies]` → `ai = ["crewai==0.11.2", ...]`).
- Ažuriranje svih referenci na `.venv` putanju (nađene: `scripts/deploy.sh`, `scripts/setup-system.sh`, `scripts/check_system.sh`, `scripts/systemd/child-bot@.service`).
- Full suite + `scripts/check_house_rules.sh` na 3.12.
- Restart botova na 3.12 u redu godfather → father → child (vlasnikova potvrda).

### 5.2 Supervisor (novi modul `src/crews/father/supervisor.py`)
- **Registar perioda** (deklarativno):
  ```python
  SUPERVISOR_PERIODS = {
      "daily":   {"interval": 86400,   "aggregate": "aggregate_daily",   "rules": "build_daily_items"},
      "weekly":  {"interval": 604800,  "aggregate": "aggregate_weekly",  "rules": "build_weekly_trends"},
      "monthly": {"interval": 2592000, "aggregate": "aggregate_monthly","rules": "build_monthly_proposals"},
  }
  ```
- Jedna generička petlja (`supervisor_loop(app)`), grana po `father_ai_enabled()`.
- **`SupervisorReport` dataclass** (period, period_start/end, total_bots, total_appointments, total_insights, total_escalations, silent_bots, feature_requests, items, critical_items, summary).
- **`rules.py` dodaci:** `build_daily_items(stats)`, `build_weekly_trends(cur, prev)`, `build_monthly_proposals(stats, feature_requests)` — čiste, bez I/O.
- **`db.py` dodaci:** `aggregate_daily`, `aggregate_weekly`, `aggregate_monthly`, `save_supervisor_report`.
- **DB:** nova tabela `supervisor_reports` u `src/models/father.py`; kritične stavke → postojeće `save_escalation` (AiDecision); stavke → `AiInsight`.
- **CrewAI putanja** (gated): `src/crews/father/crew_supervisor.py` sa Strateg + Safety agentima; izlaz u `AiDecision` formatu (`StrategistDecision`-kompatibilno).
- **`src/bot/father.py`:** `_start_background_tasks` menja stari `_supervisor_loop` (Groq) → novi `supervisor_loop`; stari `src/father/supervisor_crew.py` se uklanja.

## 6. Data flow

```
svakih 24h / 7d / 30d ──► supervisor_loop
    ├── period = registry lookup
    ├── aggregate_{period}(db_cfg) → stats (DB čitanje)
    ├── rules.build_{period}(stats) → items[], critical[]
    │       ├── critical → save_escalation (AiDecision)
    │       └── items   → AiInsight
    ├── save_supervisor_report (supervisor_reports tabela)
    └── FATHER_AI_ENABLED=true? → CrewAI (Strateg+Safety) → AiDecision  [rezervisano]
```

## 7. Testiranje

- Migracija: pun suite zelen na 3.12 (`--cov-fail-under=90`), `check_house_rules.sh` bez regresije.
- Supervisor: `tests/unit/test_supervisor.py` (agregacije + model), dodaci u `test_crews_rules.py` i `test_crews_father_db.py`; TDD.
- CrewAI: `tests/unit/test_crew_supervisor.py` (Strateg+Safety struktura, izlaz AiDecision) — testira se mock-ovano, bez stvarnih Groq poziva.

## 8. Plan B (fallback)

Ako CrewAI pukne i na Python 3.12 (npr. numpy/langchain inkompatibilnost uprkos wheel-ovima), supervisor LLM putanja koristi **postojeći `AsyncGroq` (`src/father/groq_client.py:18 chat_completion`)** — ista vizija, bez CrewAI dep-a. Odluka se donosi na osnovu rezultata Task 2 (instalacija crewai na 3.12), pre Task 3 (supervisor implementacija).

## 9. Posle migracije (out of scope, zabeleženo)

- Godfather dashboard (7-27 dizajn) — konzumira `supervisor_reports`.
- Groq tier/model odluka (dev tier 100k limit) pre uključivanja LLM/CrewAI putanje.
- Systemd za botove na produkcijskom serveru (`/opt/moj_bot_sistem`), rotacija `/tmp/bot_*.log`.
