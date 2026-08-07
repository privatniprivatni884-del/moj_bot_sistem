# Heuristički monitor loop sa rezervisanim LLM-om — Design

> Status: odobren od strane vlasnika 2026-08-07.
> Plan implementacije: `docs/superpowers/plans/2026-08-07-heuristic-monitor-loop.md`

## Problem

Trenutni `ai_monitor_loop` u `src/crews/father/monitor.py` zove LLM (`analyze_owner` /
`analyze_clients`) na svakom botu svakih 15 minuta. To troši ~600 Groq poziva dnevno i
udara dev-tier limit od 100k tokena/dan. Dodatno, LLM pozivi šalju trivijalan ulaz
(2–3 broja) i donose trivijalne odluke koje ne zahtevaju LLM. Podaci za pravu analizu
još ne postoje u potrebnoj formi, pa LLM analiza trenutno nema smisla.

## Cilj

1. Zaustaviti bacanje LLM tokena na trivijalne odluke.
2. Uvesti determinističke heuristike koje vlasniku šalju korisna upozorenja.
3. Rezervisati LLM analizu za budućnost kroz config flag — lako se uključi kad
   budu postojali pravi podaci.
4. Popraviti postojeći bug: Telegram poruke se šalju sa enkriptovanim tokenom.

## Arhitektura

### Komponente

- **`src/crews/father/rules.py` (novi)** — determinističke heurističke funkcije.
  Čiste, testabilne, bez I/O.
- **`src/crews/father/monitor.py` (izmena)** — grananje na LLM/heuristiku po config flagu.
- **`src/services/telegram_sender.py` (novi)** — slanje Telegram poruka sa decrypt-ovanim tokenom.
- **`src/crews/father/db.py` (izmena)** — novi upit `get_upcoming_appointments`, funkcija
  `save_insight_dedupe`.
- **`src/services/monthly_report.py` (bugfix)** — koristi `telegram_sender` sa decrypt-ovanim tokenom.

### Data flow

```
ai_monitor_loop (svakih 60s, max 10 botova/ciklus)
    │
    ├── FATHER_AI_ENABLED=true? ──► LLM putanja (analize)        [rezervisano]
    │        analyze_owner / analyze_clients → save_insight / EscalationManager
    │
    └── FATHER_AI_ENABLED=false (default) ──► Heuristička putanja
            rules.check_owner_rules(owner) → OwnerRuleResult[]
            rules.check_client_rules(client) → ClientRuleResult[]
            rules.check_booking_level(upcoming) → BookingRuleResult[]
            svaki rezultat:
              ├── escalate → EscalationManager.push()
              └── ostalo → save_insight_dedupe() + send_telegram()
```

### Config flag

- `FATHER_AI_ENABLED` u `.env`, default `false`.
- Kada je `false`: heuristička putanja. Kada je `true`: LLM putanja (status quo).
- Čita se kao i postojeći `FATHER_AI_MODEL` u `src/crews/father/config.py`.

## Heuristike

### A) Problematični klijenti — `check_client_rules`

Ulaz: `get_client_candidates` rezultat (`client_name`, `cancellations`, `no_shows`).

| Uslov | Akcija | Severity |
|---|---|---|
| `cancellations >= 3` | `alert_client` | `warning` |
| `no_shows >= 2` | `suggest_reminder` | `warning` |
| `cancellations >= 5` ili `no_shows >= 4` | `escalate` | `critical` |

### B) Nepotpuna podešavanja — `check_owner_rules`

Ulaz: `get_owner_data` rezultat (`business_name`, `service_count`, `employee_count`).

| Uslov | Akcija | Severity |
|---|---|---|
| `service_count == 0` | `alert` "Nemaš usluga — dodaj ih" | `warning` |
| `employee_count == 0` | `alert` "Nemaš zaposlenih" | `info` |
| `business_name` prazan | `alert` "Postavi ime biznisa" | `info` |

### C) Nizak nivo zakazivanja — `check_booking_level`

Ulaz: `get_upcoming_appointments` rezultat (`today`, `tomorrow`).

| Uslov | Akcija | Severity |
|---|---|---|
| 0 termina danas | `alert` "Danas nemaš nijedan termin" | `warning` |
| 0 termina sutra | `alert` "Sutra nemaš nijedan termin" | `info` |

### Kontrakt `insight_type`

Heuristika koristi iste vrednosti kao LLM: `alert_client`, `suggest_reminder`, `alert`,
`escalate`. Ovo osigurava da dashboard/UI (čita `f_ai_insights`) radi identično za obe
putanje.

## Podaci

### Novi upit — `get_upcoming_appointments`

U `src/crews/father/db.py`:

```python
async def get_upcoming_appointments(db_cfg, bot_id, days: int = 2) -> dict:
    # računa "danas/sutra" u vlasnikovoj timezone zoni
    # vraća { "today": int, "tomorrow": int }
    # WHERE a.status IN ('confirmed','booked') AND date(a.start_time) IN (today, tomorrow)
```

- "Danas/sutra" se računa u vlasnikovoj vremenskoj zoni (kolona `owners.timezone`),
  ne u UTC.
- Statusi termina se potvrđuju pri implementaciji (npr. `confirmed` / `booked`).

### Telegram token

Za slanje se koristi `decrypt_token()` iz `src/security` na `BotRegistry.token_encrypted`.

## Slanje poruke + dedup

### `src/services/telegram_sender.py`

- `send_telegram(decrypted_token, owner_id, text) -> bool` — preuzeto iz
  `monthly_report._send_telegram`, ali prima decrypt-ovan token.
- `monthly_report.py:110` menja `bot.token_encrypted` → `decrypt_token(bot.token_encrypted)`.

### Anti-spam (poruke)

Pre slanja provera u `f_ai_insights` — isti `insight_type` + `bot_id` poslat u zadnjih:
- 6h za `warning`
- 24h za `critical`
- 24h za `info` (booking)

Ako postoji → ne šalji poruku.

### Dedup u bazi — `save_insight_dedupe`

Ako postoji otvoren (`dismissed_at IS NULL`) insight istog `insight_type` + `bot_id`:
- osveži `updated_at`, ne dupliraj red.

## Greške i testiranje

- Slanje poruke nikad ne ruši loop (`try/except` + log); `save_insight_dedupe` se uvek
  desi čak i ako slanje padne.
- Testovi (TDD):
  - `tests/unit/test_crews_rules.py` — sve grane heuristika (uklj. timezone granice)
  - `tests/unit/test_monitor_heuristics.py` — flag `false` → rules, flag `true` → LLM;
    escalate ide kroz `EscalationManager`
  - `tests/unit/test_telegram_sender.py` — decrypt-ovan token, anti-spam, dedup
  - `tests/unit/test_monthly_report.py` — regresija za bugfix tokena

## Izvan opsega (YAGNI)

- Manuelni trigger izveštaja (komanda) — kasnije.
- Više nivoa zakazivanja (npr. "popunjenost < 50%") — nema dovoljno podataka.
- Dodatne heuristike iz `promotions` / `unmet_demands` — sledeća iteracija.
