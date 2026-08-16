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
| `src/father/selfimprove/proposals.py` | Kreiranje / pending-dedup `AiDecision` (content_gap) + cap/TTL | detect.py, AiDecision |
| `src/father/selfimprove/apply.py` | Direktan upis (INSERT only) + AiDecisionLog | child_session |
| `src/crews/godfather/analyst.py` | Proširenje analize za content_gap | postojeći run_analysis |
| `src/godfather/telegram/proposal_notify.py` | Šalje vlasniku predlog sa dugmadima | godfather bot, alerts pattern |
| `src/godfather/telegram/proposal_callbacks.py` | CallbackQuery handleri (approve/edit/reject), require_owner | notify, apply, auth.py |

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
- **Svi callback-ovi prolaze kroz `require_owner` guard** (auth.py:7) — samo vlasnik može da odobri/izmeni/odbije. Ako ne-vlasnik pokuša → odbija se bez efekta.

## 4.4 Bezbednost, konkurentnost i anti-spam (dodato)

### 4.4.1 Callback bezbednost (vlasnik-only)

`gap_approve/gap_edit/gap_reject` callback data je predvidiv (`gap_approve:123`).
Bez guard-a, bilo ko ko zna format može da odobri predlog. **Svaki callback
prolazi kroz `require_owner`** pre bilo kakve akcije (isti obrazac kao
postojeći godfather telegram handleri). Ne-vlasnik → callback se odbija tiho.

### 4.4.2 Atomic dedup (race condition)

`create_or_bump_proposal` (upit "postoji li pending" pa INSERT) nije atomičan:
dva klijenta koja istovremeno pitaju isto mogu oba videti "nema pending" i
kreirati 2 predloga. Rešenje (izbor u implementaciji, najmanje jedno):
- **Unikatni DB indeks** na `AiDecision` za `(decision_type='content_gap',
  status='pending', details->>'gap_type', details->>'name')` — INSERT pokušaj
  duplikata baca IntegrityError → hvata se i bump-a brojač; ILI
- `SELECT ... FOR UPDATE` na pending predlog pre bump-a.

Konkretna mehanika se bira u planu; zahtev je: **bez obzira na konkurentnost,
jedan pending predlog po praznini.**

### 4.4.3 Dnevni cap predloga (anti-spam safety net)

Pending dedup sprečava ponavljanje ISTE praznine, ali ne i 20 RAZLIČITIH
praznina u jednom danu. **Cap: max 5 novih predloga po botu po danu.**
Preko cap-a → predlog se ne šalje vlasniku; agregira se u dnevni sažetak
(isti mehanizam kao repeat_count, ali na nivou dana). Parametar u configu.

### 4.4.4 Stale pending predlozi (TTL)

Pending predlog koji vlasnik ne odgovori ostaje zauvek i blokira dedup za istu
prazninu. **TTL: pending predlog stariji od 7 dana → auto-expire**
(status="expired") pri sledećem `create_or_bump_proposal` pokušaju za tu
prazninu, pa se novi može kreirati. Parametar u configu.

### 4.4.5 Klijentova povratna informacija (opcija)

Kada vlasnik potvrdi, klijent koji je pitao je već dobio "ne znam" odgovor.
Opcija (na odluku vlasnika): nakon primene, father pošalje klijentu
"✅ Dodali smo odgovor na vaše pitanje: [odgovor]". **Podrazumevano:
isključeno** (da ne bude spam); parametar u configu `notify_client_on_apply`.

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
| callbacks: ne-vlasnik | require_owner odbija (bez efekta) |
| proposals: atomic dedup | 2 konkurentna → 1 pending (IntegrityError ili FOR UPDATE) |
| proposals: dnevni cap | preko 5 novih po danu → agregira se u sažetak |
| proposals: TTL expire | pending stariji od 7 dana → expired pri sledećem pokušaju |
| apply: INSERT service | novo → upisano + AiDecisionLog applied |
| apply: konflikt | već postoji → (False, "već postoji"), ništa ne menja |
| apply: svaki tip | service/location/schedule_override/kb_answer |

## 7. Rizici

| Rizik | Verovatnoća | Mitigacija |
|-------|-------------|------------|
| LLM predlog sa lošim podacima | Srednja | Vlasnikova potvrda + godfather validacija (duplikat/format) |
| Spam vlasniku | Niska | Samo unknown + pending dedup + dnevni cap + agregacija |
| Race condition na dedup | Niska | Atomic (unikatan indeks ili FOR UPDATE) |
| Pogrešan INSERT u child šemu | Niska | INSERT only, nikad UPDATE; konflikt → odbaci |
| Godfather pad | Niska | Klijent već dobio odgovor; predlog se preskoči (circuit breaker) |
| Izmenjen predlog invalidan | Niska | Laka re-validacija (format + duplikat) |
| AI troškovi (LLM detect) | Srednja | Heuristika prva (0 troška); LLM samo za nejasno; cost tracker |
| Stale pending blokira dedup | Niska | TTL auto-expire (7 dana) |

## 8. Konfiguracija (novi parametri)

| Parametar | Default | Značenje |
|-----------|---------|----------|
| `max_proposals_per_bot_day` | 5 | Dnevni cap novih predloga po botu |
| `proposal_ttl_days` | 7 | Expire pending predloga starijih od N dana |
| `notify_client_on_apply` | false | Šalje klijentu potvrdu nakon primene (opcija) |

## 9. Van opsega

- Ne menja se template (templates/*.toml) — samo direktan upis na taj bot.
- Ne dodaje se analytics-driven detekcija (mnogo pitanja o X) — samo iz
  konkretnog `unknown` pitanja.
- Ne menja se redosled handler grupa, help toggle, niti role sistem (Faze 1-2b).
