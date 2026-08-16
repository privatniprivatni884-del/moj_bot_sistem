# Spec dizajna: Faza 3 — Self-improving (detekcija → analiza → potvrda → primena)

> **Status:** DRAFT — na potvrdi vlasnika pre implementacije.
> **Datum:** 2026-08-16
> **Nadovezuje se na:** `docs/plans/2026-08-16-ptb-handler-shadowing.md` (Faza 3 sekcija)
> **Odluke vlasnika:** O4 rešeno — sadržaj (usluge, radno vreme, lokacije, KnowledgeBase).

---

## 1. Problem

Klijent pita nešto što bot ne zna (npr. "koliko košta bojenje?" a usluga ne
postoji). Father odgovori "ne znam", ali ništa se ne preduzima — podatak se ne
doda, i sledeći klijent opet dobije isti odgovor.

## 2. Cilj

Kompletan self-improving loop: kada klijent pita nešto što bot ne zna, a
podatak ima smisla dodati, sistem **detektuje** prazninu, **analizira** je,
**predloži vlasniku**, i po potvrdi **primeni** podatak direktno (INSERT only).
Klijent uvek dobije odgovor odmah; sve ostalo se dešava u pozadini.

## 3. Odluke (brainstorm sesija)

| # | Odluka | Zaključak |
|---|--------|-----------|
| D1 | Obim | Cela Faza 3 odjednom (detekcija + analiza + potvrda + primena) |
| D2 | Detekcija | Kombinacija: heuristika prvo, LLM za složene slučajeve |
| D3 | Kada se pokreće | Samo kad je odgovor `unknown` (NE `out_of_domain`) |
| D4 | Duplikati | Pending dedup + agregacija ("+4 klijenta pitalo isto") |
| D5 | Primena | Direktan upis + AiDecisionLog; NE menja template |
| D6 | Granice upisa | INSERT only; konflikt sa postojećim → odbaci |
| O4 | Tipovi praznina | Sadržaj: service, location, schedule_override, kb_answer |

## 4. Arhitektura

### 4.1 Tok

```
Klijent: "Koliko košta bojenje?"
  │
  ▼
child ── POST /api/fallback ──► father
  │                                │
  │ AI odgovor klijentu            ├─ answer_type == "unknown"
  │ (odmah, sa sugestijom)         ├─ detect_gap: heuristika → LLM
  │                                │  → GapProposal {gap_type, summary, suggestion, matched}
  │                                │  → create_or_bump_proposal (pending dedup)
  │                                │  → AiDecision: decision_type="content_gap",
  │                                │    status="pending", escalated_to="godfather"
  │                                ▼
  │                        godfather ANALIZA (analyst.py proširenje)
  │                                │  duplikat / format / template → "preporučeno"|"rizik"
  │                                ▼
  │                        godfather → VLASNIK (Telegram, inline dugmad)
  │                        "💡 Predlog za poboljšanje ... [analiza]"
  │                        [✅ Potvrdi] [✏️ Izmeni] [❌ Odbaci]
  │                                │ potvrdi
  │                                ▼
  │                        father apply_proposal: INSERT only + AiDecisionLog
  ▼
Klijent je već dobio odgovor; ubuduće father zna odgovor
```

### 4.2 Komponente

| Jedinica | Odgovornost | Zavisi od |
|----------|-------------|-----------|
| `src/father/selfimprove/detect.py` | Heuristika + LLM detekcija praznine | father LLM (chat_completion) |
| `src/father/selfimprove/proposals.py` | Kreiranje / pending-dedup `AiDecision` (content_gap) | detect.py, AiDecision |
| `src/father/selfimprove/apply.py` | Direktan upis (INSERT only) + AiDecisionLog | child_session |
| `src/crews/godfather/analyst.py` | Proširenje analize za content_gap | postojeći run_analysis |
| `src/godfather/telegram/proposal_notify.py` | Šalje vlasniku predlog sa dugmadima | godfather bot, alerts pattern |
| `src/godfather/telegram/proposal_callbacks.py` | CallbackQuery handleri (approve/edit/reject) | notify, apply |

### 4.3 Interfejsi

**`src/father/selfimprove/detect.py`:**

```python
@dataclass
class GapProposal:
    gap_type: str            # "service" | "location" | "schedule_override" | "kb_answer"
    summary: str             # ljudski opis
    suggestion: dict         # {name, price?, duration_minutes?, address?, day?, start?, end?, answer?}
    matched: bool

async def detect_gap(bot_id: str, text: str, business_context: str) -> GapProposal | None
```

- Heuristika (regex, na srpskom):
  - `koliko (košta|kosta) <X>` → gap_type="service", suggestion.name=<X>
  - `gde (se nalazi|se nalazite|ste)` → gap_type="location"
  - `radno vreme` → gap_type="schedule_override"
- Ako heuristika ne pokrije → LLM poziv koji vraća GapProposal ili None.
- LLM/izuzetak → loguje i vraća None (ne blokira odgovor klijentu).

**`src/father/selfimprove/proposals.py`:**

```python
async def create_or_bump_proposal(db_cfg, bot_id: str, proposal: GapProposal) -> int | None
```
- Upita `AiDecision` gde `decision_type="content_gap"`, `status="pending"`,
  `escalated_to="godfather"`, i `details.gap_type` + `details.name` jednaki.
- Ako postoji → `details.repeat_count += 1`, commit → vraća None (ne šalje ponovo).
- Ako ne postoji → kreira AiDecision → vraća id.

**`src/father/selfimprove/apply.py`:**

```python
async def apply_proposal(bot_id: str, decision: dict) -> tuple[bool, str]
```
- Po `decision["details"]["gap_type"]`:
  - `service` → INSERT Service (owner_id, name, duration_minutes, price) ako name ne postoji.
  - `location` → INSERT Location ako ne postoji.
  - `schedule_override` → INSERT ScheduleOverride (day) ako ne postoji.
  - `kb_answer` → INSERT KnowledgeBase (question, answer) ako ne postoji.
- Konflikt (već postoji) → vrati `(False, "već postoji")`; AI se ne menja.
- Uspelo → commit, AiDecisionLog(event="applied", actor="agent"), status="applied".
- Greška → AiDecisionLog(event="apply_failed"), status="failed".

**`src/crews/godfather/analyst.py` proširenje:**

- Za `decision_type="content_gap"`: validacija duplikata (upit u child šemu),
  formata (cena>0, duration>0, HH:MM validan), usklađenost sa template-om.
- Vraća u `enriched_analysis`: `{"verdict": "recommended"|"risk", "reasons": [...]}`.

**`src/godfather/telegram/proposal_notify.py`:**

```python
async def notify_owner_proposal(app, decision_id: int, proposal: GapProposal, verdict: str) -> None
```
- Poruka: `💡 Predlog za poboljšanje\n{n} klijenata pita: "{summary}"\nPredlog: {suggestion}\n[Analiza: verdict]\n`
- Dugmad: `[✅ Potvrdi]` → `gap_approve:{id}`, `[✏️ Izmeni]` → `gap_edit:{id}`, `[❌ Odbaci]` → `gap_reject:{id}`.
- Koristi godfather bot (`app["_telegram_bot"]`, `app["_owner_id"]`) kao alerts.py.

**`src/godfather/telegram/proposal_callbacks.py`:**

- `gap_approve:{id}` → `apply_proposal(bot_id, decision)` → poruka "✅ Usluga 'X' dodata." ili "Konflikt — već postoji."
- `gap_edit:{id}` → "Unesite izmenu (npr. ime cena trajanje):" → čeka tekst (godfather text handler) → laka validacija (format + duplikat) → prikaži novi predlog → Potvrdi/Odbaci.
- `gap_reject:{id}` → AiDecisionLog("rejected", actor="owner"), status="rejected" → "Odbijeno."

## 5. Detaljni tok potvrde

```
Godfather analiza (preporuka: "preporučeno" | "rizik")
  │
  ▼
Godfather → vlasnik:
"💡 Predlog za poboljšanje:
Nekoliko klijenata pita: 'Koliko košta bojenje?'
Predlažem da dodamo uslugu: Bojenje — 1800 RSD, 60 min
[Analiza: preporučeno — usluga ne postoji, format validan]
[✅ Potvrdi] [✏️ Izmeni] [❌ Odbaci]"

  ├─ Potvrdi → father INSERT → "✅ Usluga 'Bojenje' dodata."
  ├─ Izmeni  → "Unesite izmenu:" → vlasnik tekst → laka validacija → prikaži → Potvrdi/Odbaci
  └─ Odbaci  → AiDecisionLog "rejected" → "Odbijeno."
```

## 6. Testovi

| Test | Šta pokriva |
|------|-------------|
| detect: heuristika service | "koliko košta bojenje?" → GapProposal(service, name="bojenje") |
| detect: heuristika location | "gde se nalazite?" → GapProposal(location) |
| detect: heuristika schedule | "radno vreme?" → GapProposal(schedule_override) |
| detect: LLM fallback | nejasno pitanje → LLM pozvan; out_of_domain → None |
| detect: LLM izuzetak | greška → None (ne blokira odgovor) |
| proposals: kreiranje | novi predlog → AiDecision pending, escalated_to godfather |
| proposals: dedup | isti → repeat_count++ i None |
| analyst: duplikat | predlog postojeće usluge → verdict "risk" |
| analyst: validan format | → verdict "recommended" |
| notify: poruka sa 3 dugmeta | inline keyboard sa approve/edit/reject |
| callbacks: approve | → apply_proposal pozvan → uspelo |
| callbacks: reject | → AiDecisionLog rejected |
| apply: INSERT service | novo → upisano + AiDecisionLog applied |
| apply: konflikt | već postoji → (False, "već postoji"), ništa ne menja |
| apply: svaki tip | service/location/schedule_override/kb_answer |

## 7. Rizici

| Rizik | Verovatnoća | Mitigacija |
|-------|-------------|------------|
| LLM predlog sa lošim podacima | Srednja | Vlasnikova potvrda + godfather validacija (duplikat/format) |
| Spam vlasniku | Niska | Samo unknown + pending dedup + agregacija |
| Pogrešan INSERT u child šemu | Niska | INSERT only, nikad UPDATE; konflikt → odbaci |
| Godfather pad | Niska | Klijent već dobio odgovor; predlog se preskoči (circuit breaker) |
| Izmenjen predlog invalidan | Niska | Laka re-validacija (format + duplikat) |
| AI troškovi (LLM detect) | Srednja | Heuristika prva (0 troška); LLM samo za nejasno; cost tracker |

## 8. Van opsega

- Ne menja se template (templates/*.toml) — samo direktan upis na taj bot.
- Ne dodaje se analytics-driven detekcija (mnogo pitanja o X) — samo iz
  konkretnog `unknown` pitanja.
- Ne menja se redosled handler grupa, help toggle, niti role sistem (Faze 1-2b).
