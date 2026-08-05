# CrewAI Integration Design Spec

> **Datum:** 2026-07-28
> **Status:** Draft
> **Projekat:** moj_bot_sistem
> **Vodi:** Godfather AI kao strateg i orkestrator, Father AI kao operativni izvršilac

## 1. Arhitektura — Pregled

Troslojna AI arhitektura sa tiered escalation:

```
GRAND-GRANDFATHER (1x nedeljno)
  Pregleda Godfather-ove odluke, veto ako treba
        │ čita ai_decisions
GODFATHER AI — STRATEŠKI NIVO (src/crews/godfather/)
  ├─ Strateg: detaljna analiza + predlog rešenja
  ├─ Safety Gate: proverava predloge
  ├─ Orkestrator: šalje instrukcije Father-u
  └─ Prima eskalacije od Father-a → vraća odluku
        │ čita predloge, upisuje odluke
FATHER AI — OPERATIVNI NIVO (src/crews/father/)
  ├─ Owner Crew: onboarding, podaci, edukacija
  ├─ Client Crew: trendovi, anomalije
  ├─ Escalation Manager: šalje gapove Godfather-u
  └─ Samostalno: info uvidi; Eskalira: template, safety, multi-bot
        │ čita/piše u child bazu
CHILD — GLASNIK (src/bot/child/)
  ├─ questions_loop: pita vlasnika
  └─ prenosi odgovore nazad u sistem
```

### Data flow — eskalacija

```
FATHER otkrije gap
  → upiše u father.ai_decisions {status: "pending", ...}
  → GODFATHER čita pending, analizira, predlaže rešenje
  → upiše odluku {status: "approved"/"rejected"/"need_human"}
  → FATHER izvršava
```

## 2. Modul struktura

### Novi fajlovi

```
src/crews/
├── __init__.py
├── father/
│   ├── __init__.py
│   ├── config.py           # LLM setup (Groq)
│   ├── db.py               # DB helperi
│   ├── monitor.py           # background loop
│   ├── owner_crew.py       # Mentor + QA
│   ├── client_crew.py      # Koordinator + Analitičar
│   └── escalation.py       # Escalation Manager
├── godfather/
│   ├── __init__.py
│   ├── config.py           # LLM setup (Groq)
│   ├── db.py               # DB helperi
│   ├── weekly_review.py    # background loop
│   ├── strategist_crew.py  # Strateg + Safety Gate
│   ├── analyst.py          # Detaljna analiza + predlog rešenja
│   ├── orchestrator.py     # Šalje instrukcije Father-u
│   ├── circuit_breaker.py  # Pragovi, alarmi
│   └── cost_tracker.py     # Beleži LLM pozive
└── models.py               # Pydantic output modeli
```

### Izmenjeni fajlovi

| Fajl | Izmena |
|------|--------|
| `pyproject.toml` | Dodati: `crewai`, `groq` |
| `src/bot/father.py` | Dodati `ai_monitor_loop` u background tasks |
| `src/bot/godfather.py` | Dodati `godfather_ai_loop` u background tasks, API endpointi |
| `src/bot/child/startup.py` | Dodati `questions_loop` |
| `src/models/father.py` | Dodati: `AiInsight`, `AiDecision`, `AiCostLog`, `AiDecisionLog` |
| `src/models/child.py` | Dodati: `BotQuestion`, `BotAnswer` |
| `src/models/__init__.py` | Export novih modela |
| `src/godfather/routes/__init__.py` | Dodati AI rute |
| `.env.example` | Dodati Groq API key |

### Novi test fajlovi

```
tests/unit/test_crews_father_config.py
tests/unit/test_crews_father_db.py
tests/unit/test_crews_owner.py
tests/unit/test_crews_client.py
tests/unit/test_crews_escalation.py
tests/unit/test_crews_father_monitor.py
tests/unit/test_crews_godfather_config.py
tests/unit/test_crews_godfather_db.py
tests/unit/test_crews_strategist.py
tests/unit/test_crews_analyst.py
tests/unit/test_crews_orchestrator.py
tests/unit/test_crews_circuit_breaker.py
tests/unit/test_crews_cost_tracker.py
tests/unit/test_crews_weekly_review.py
tests/unit/test_crews_models.py
tests/unit/test_godfather_ai_routes.py
```

## 3. DB modeli

### father šema — nove tabele

```sql
-- father.ai_insights
CREATE TABLE father.ai_insights (
    id SERIAL PRIMARY KEY,
    bot_id VARCHAR(255) NOT NULL,
    insight_type VARCHAR(50) NOT NULL,  -- ask_owner, alert, suggest_reminder
    severity VARCHAR(20) DEFAULT 'info', -- critical, warning, info
    title VARCHAR(255) DEFAULT '',
    message TEXT DEFAULT '',
    action_required BOOLEAN DEFAULT FALSE,
    dismissed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- father.ai_decisions
CREATE TABLE father.ai_decisions (
    id SERIAL PRIMARY KEY,
    decision_type VARCHAR(50) NOT NULL,  -- strategy, feature_request, template, safety
    status VARCHAR(20) DEFAULT 'pending', -- pending, approved, rejected, need_human, executed
    summary TEXT DEFAULT '',
    details JSONB DEFAULT '{}',          -- sirovi podaci koji su doveli do odluke
    solution JSONB DEFAULT '{}',          -- predlog rešenja (od Godfather-a)
    reviewed_by VARCHAR(50) DEFAULT 'father', -- father, godfather, grand_grandfather
    escalated_to VARCHAR(50),             -- godfather, human
    human_override BOOLEAN DEFAULT FALSE,
    risk_level VARCHAR(20) DEFAULT 'info', -- info, warning, critical, human_only
    executed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- father.ai_cost_log
CREATE TABLE father.ai_cost_log (
    id SERIAL PRIMARY KEY,
    agent_role VARCHAR(100),
    model VARCHAR(100),
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cost NUMERIC(10,8) DEFAULT 0,
    duration_ms INTEGER DEFAULT 0,
    success BOOLEAN DEFAULT TRUE,
    error_message TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- father.ai_decision_log (audit trail)
CREATE TABLE father.ai_decision_log (
    id SERIAL PRIMARY KEY,
    decision_id INTEGER REFERENCES father.ai_decisions(id),
    event_type VARCHAR(50) NOT NULL,    -- created, escalated, approved, rejected, executed, overridden
    previous_status VARCHAR(20),
    new_status VARCHAR(20),
    actor VARCHAR(50) NOT NULL,          -- father, godfather, grand_grandfather, human
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### child šema — nove tabele

```sql
-- child_bot_X.bot_questions
CREATE TABLE bot_questions (
    id SERIAL PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES owners(id),
    question TEXT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending', -- pending, asked, answered
    source VARCHAR(50) DEFAULT 'father',   -- father, godfather
    asked_at TIMESTAMPTZ,
    answered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- child_bot_X.bot_answers
CREATE TABLE bot_answers (
    id SERIAL PRIMARY KEY,
    question_id INTEGER NOT NULL REFERENCES bot_questions(id),
    answer TEXT NOT NULL,
    action_taken VARCHAR(255) DEFAULT '',
    was_helpful BOOLEAN,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

## 4. LLM Config

### Provider — Groq (svi nivoi, inicijalno)

| Nivo | Provider | Model |
|------|----------|-------|
| Godfather Strateg | Groq | llama3-70b-8192 |
| Godfather Safety | Groq | llama3-70b-8192 |
| Father Owner/Client | Groq | llama3-70b-8192 |
| Grand-Grandfather | Groq | llama3-70b-8192 |

Konfigurabilno kroz `.env`:

```
GROQ_API_KEY=gsk_...

FATHER_AI_MODEL=llama3-70b-8192
GODFATHER_AI_MODEL=llama3-70b-8192
```

### Strukturirani izlaz

Svaki LLM poziv vraća Pydantic model (JSON):

```python
class MentorInsight(BaseModel):
    action: str  # ask_owner, alert, escalate, nothing
    message: str
    target: str  # owner, client, system
    severity: str  # critical, warning, info

class StrategistDecision(BaseModel):
    decision: str  # approved, rejected, need_human
    summary: str
    analysis: str  # detaljna analiza
    solution: str  # predlog rešenja
    alternatives: list[str]
    risks: list[str]
    impact: str  # očekivani efekat
    cost_estimate: str  # procena troška implementacije

class WeeklyReview(BaseModel):
    week_start: str
    total_decisions: int
    approved: int
    vetoed: int
    summary: str
    concerns: list[str]  # šta Grand-Grandfather primećuje
```

## 5. Father AI — Operativni nivo

### Owner Crew (2 agenta)

| Agent | Prompt | Akcije |
|-------|--------|--------|
| **Mentor** | Prati vlasnike u onboarding wizard-u, sugeriše sledeći korak | `ask_owner` → `bot_questions` |
| **QA** | Proverava logičnost podataka (usluga traje 5min? cena 0?) | `alert` → `ai_insights` |

### Client Crew (2 agenta)

| Agent | Prompt | Akcije |
|-------|--------|--------|
| **Koordinator** | Analizira otkazivanja, no-show, unmet demand | `suggest_reminder`, `alert` |
| **Analitičar** | Trendovi, najprometniji dani, koji klijenti odlaze | `alert` → eskalira ako je ozbiljno |

### Escalation Manager

Šta Father eskalira Godfather-u:

- Feature request koji se ponavlja na 3+ bota
- Safety sumnja (isti klijent blokiran na više botova)
- Potreba za promenom template-a
- Anomalija koju ne može sam da klasifikuje
- Odluka koja utiče na više botova

Šta Father rešava sam:

- "Dodaj podsetnik klijentu X"
- "Vlasnik Y nema usluga — podseti ga"
- Info uvidi (bez akcije)
- Sve što je nivo "info" ili "warning" bez šireg uticaja

### Scheduling — event-driven + throttled

```
ai_monitor_loop():
  while True:
    owners = get_owners_with_changes()     # updated_at > last_crew_run
    clients = get_clients_with_changes()
    for owner in owners[:MAX_PER_CYCLE]:  # max 10
        insight = OwnerCrew(owner).run()
        if insight.action == "escalate":
            escalation.push(insight)
        else:
            save_insight(insight)
    await asyncio.sleep(CYCLE_INTERVAL)    # 60s
```

## 6. Godfather AI — Strateški nivo

### Strategist Crew (2 agenta)

| Agent | Zadatak |
|-------|---------|
| **Strateg** | Detaljno analizira pending predloge od Father-a. Ne kaže samo "approved" — već daje obrazloženje, alternative, rizike, očekivani efekat |
| **Safety Gate** | Proverava: da li predlog krši pravila? Da li je legalan? Da li je etičan? Da li može da se povuče ako treba? |

### Analiza + predlog rešenja — tok

```
1. Strateg prima sirove podatke + kontekst
2. Analizira: zahtevi, delatnosti, postojeća rešenja, uticaj, rizici
3. Predlaže rešenje: konkretna instrukcija + procena
4. Safety Gate proverava
5. Rezultat: strukturirana odluka u DB
```

### Orkestrator

```
1. Upisuje instrukciju u ai_decisions (status: "approved")
2. Čeka Father potvrdu (status: "executed")
3. Ako ne stigne u roku → reeskalira
```

### Scheduling

| Ciklus | Frekvencija |
|--------|-------------|
| Pending check | Svakih 60s |
| Weekly review | 1x nedeljno |
| Circuit breaker | Stalno |

## 7. Grand-Grandfather (1x nedeljno)

Jedan agent — **Čuvar ideologije**:

- Pregleda sve Godfather-ove odluke iz protekle nedelje
- Proverava da li zvuče "korporativno" ili agresivno
- Veto ako treba
- Upisuje review u `ai_decisions` sa `reviewed_by: "grand_grandfather"`

## 8. Human-in-the-Loop

| Kategorija | AI odlučuje | Potreban čovek | Ako čovek ne odgovori |
|-----------|-------------|----------------|----------------------|
| 🔵 Info uvidi | Father sam | ❌ | — |
| 🟡 Predlozi (podsetnici, onboarding) | Father sam | ❌ | — |
| 🟠 Feature request (jedan bot) | Godfather | ❌ (ali beleži) | — |
| 🔴 Template promene | Godfather predlaže | ❌ (ali vidiš u review-u) | — |
| ⛔ Blokiranje klijenata | Samo čovek | ✅ | Odbijeno automatski |
| ⛔ Promena cena | Samo čovek | ✅ | Odbijeno automatski |
| ⛔ Masovne poruke | Samo čovek | ✅ | Odbijeno automatski |
| ❓ Nejasno / visok rizik | Godfather predlaže | ✅ | Odbijeno automatski |

## 9. Circuit Breaker

```
GODFATHER AI:
  ── Rejection Rate >80%    → alarm + suspend
  ── Human Override >30%    → "prilagodi prompt"
  ── Cost Limit $X/dan      → pauza do sutra
  ── Error Rate >10%        → back-off, pa pauza
  ── Timeout >24h           → Father odlučuje sam

FATHER AI:
  ── Cost Limit $Y/dan      → pauza
  ── Error Rate >10%        → offline mod
```

## 10. Cost Tracking

Svaki LLM poziv beleži u `father.ai_cost_log`:

```json
{
  "agent_role": "Strateg",
  "model": "llama3-70b-8192",
  "input_tokens": 450,
  "output_tokens": 120,
  "cost": 0.00005,
  "duration_ms": 1200,
  "success": true
}
```

Dnevni limiti konfigurabilni. Dashboard prikazuje potrošnju.

## 11. Audit Trail

Svaka odluka ima log u `father.ai_decision_log`:

```json
{
  "event_type": "escalated",
  "previous_status": "pending",
  "new_status": "pending",
  "actor": "father",
  "notes": "3 bota traže group_booking — eskalirano Godfather-u"
}
```

## 12. Graceful Degradation

| Kvar | Father | Godfather | Child botovi |
|------|--------|-----------|-------------|
| LLM API down | AI pauziran, sistem radi | AI pauziran, pending ostaju | Rade normalno |
| Father proces down | — | Vidi da nema predloga, loguje | Rade normalno |
| Godfather proces down | Radi sam, pending čekaju | — | Rade normalno |
| Baza down | Sve pauzirano | Sve pauzirano | Ne mogu da čitaju DB |

## 13. Orphaned Decision Timeout

Ako Godfather ne odgovori na pending predlog u roku (1h):
1. Father ponovo upiše pending (nije propušteno)
2. Loguje "Godfather nije odgovorio"
3. Father sam odlučuje (uz log "odluka doneta bez Godfather-a")

## 14. API Endpointi (Godfather)

| Endpoint | Opis | Auth |
|----------|------|------|
| `GET /api/ai/pending` | Predlozi koji čekaju čoveka | API key |
| `POST /api/ai/decision/{id}/override` | Tvoj override | API key |
| `GET /api/ai/cost` | Potrošnja (dnevno/nedeljno/mesečno) | API key |
| `GET /api/ai/circuit-breaker` | Status + pragovi | API key |
| `GET /api/ai/audit?limit=50` | Kompletan audit trail | API key |
| `GET /api/ai/insights` | AI uvidi (postojeći) | API key |
| `GET /api/ai/decisions` | AI odluke (postojeći) | API key |

## 15. Dashboard AI Panel

Dodaci u postojeći Jinja2 dashboard:

- **Status kartica**: pending count, approved/rejected today, cost bar, AI status
- **Na čekanju (tvoja odluka)**: human-only kategorije sa approve/reject/detalji
- **Predlozi Godfather-a**: nedavne odluke sa override opcijom
- **Nedeljni review**: link ka Grand-Grandfather izveštaju

## 16. Ograničenja (za MVP)

- Samo Groq provider (bez OpenAI/Claude)
- Nema automatskog retraininga na osnovu `was_helpful`
- Nema Slack/Telegram notifikacija za critical uvide — samo DB + dashboard
- Svi pragovi circuit breaker-a su hardkodirani u config-u (nisu dinamički)
- Child bot `questions_loop` koristi polling (ne push)

## 17. Prioritet implementacije

1. **Osnova**: Pydantic modeli, DB modeli, config, DB helperi
2. **Father AI**: Owner Crew, Client Crew, escalation, monitor loop
3. **Godfather AI**: Strategist Crew, analyst, orchestrator, weekly loop
4. **Infrastruktura**: Circuit breaker, cost tracker, audit trail
5. **UI**: Dashboard panel, API endpointi
6. **Child**: questions_loop, bot_answer handling
7. **Grand-Grandfather**: weekly review agent
