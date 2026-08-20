# Design: F5-14 — Konsolidacija father crew tokova (uklanjanje starog `_crew_loop`)

- **Datum:** 2026-08-20
- **Status:** Odobren za implementaciju
- **Backlog stavka:** F5-14 (ClientCrew/Supervisor konsolidacija) — povezano sa B2
- **Tip:** Čišćenje mrtvog/dupliranog koda (refaktor, bez novih feature-a)

## Kontekst i problem

Father proces ima **dva paralelna pozadinska toka** koji rade isti (ili preklapajući) posao:

1. **Stari tok — `_crew_loop`** u `src/bot/father.py:169`:
   - Pokreće `OwnerCrew.run()` (zove Groq LLM) svakih `CYCLE_INTERVAL` (60s) **bez `FATHER_AI_ENABLED` kapije** — troši LLM/rate limit iako je LLM putanja "isključena".
   - Pokreće `ClientCrew(sm, bot_id)` koji **samo loguje "ready"** i ne radi ništa korisno (mrtav skeleton).
   - Koristi stare module `src/father/owner_crew.py`, `client_crew.py`, `crew_db.py`, `scope_filter.py`.

2. **Novi tok — `ai_monitor_loop`** u `src/crews/father/monitor.py:62`:
   - Kompletna zamena: `analyze_owner` / `analyze_clients` (LLM iza `FATHER_AI_ENABLED` kapije) ili heurističke `rules.check_owner_rules` / `check_client_rules` / `check_booking_level` kada je LLM isključen.
   - Ima `should_analyze` kapiju (ne analizira svaki ciklus), escalation manager, dedup, `MAX_PER_CYCLE`.
   - Već testiran (9+ testova u `tests/unit/test_crews_father_monitor.py`).

Oba toka se pokreću paralelno u `_start_background_tasks` (`src/bot/father.py:326` za stari, `:331` za novi). Stari tok je duplikat + potencijalni LLM trošak.

## Obim

### Briše se

**Moduli** (koriste se SAMO u `_crew_loop` + njihovim testovima):
- `src/father/owner_crew.py`
- `src/father/client_crew.py`
- `src/father/scope_filter.py`
- `src/father/crew_db.py`

**Testovi** (testiraju uklonjene module / `_crew_loop`):
- `tests/unit/test_owner_crew.py`
- `tests/unit/test_client_crew.py`
- `tests/unit/test_scope_filter.py`
- `tests/unit/test_crew_db.py`
- `tests/unit/test_father_crew.py` (testira `_crew_loop`, `CYCLE_INTERVAL`, `MAX_PER_CYCLE` iz father.py)

**Iz `src/bot/father.py`:**
- Importe linija 20–22 (`ClientCrew`, `get_clients_with_changes`/`get_owners_with_changes` iz `crew_db`, `OwnerCrew`)
- Konstante `CYCLE_INTERVAL` (36) i `MAX_PER_CYCLE` (37) — koristi ih samo `_crew_loop`
- Funkciju `_crew_loop` (169–206)
- Poziv `asyncio.create_task(_crew_loop(app))` u `_start_background_tasks` (326)

### Ostaje (NE briše se)

- `src/father/groq_client.py` — koristi ga `routes/fallback.py`, `selfimprove/detect.py`, `handlers/guidance.py`, `crews/godfather/config.py`, handleri i testovi.
- `src/father/selfimprove/` — koristi ga `crews/godfather/weekly_review.py`, `routes/fallback.py`, `godfather/telegram/proposal_notify.py`, `proposal_callbacks.py`.
- Svi moduli `src/crews/father/` (novi tok): `monitor.py`, `db.py`, `owner_crew.py`, `client_crew.py`, `rules.py`, `supervisor.py`, `config.py`, `escalation.py` itd.
- Testovi `tests/unit/test_crews_client.py`, `test_crews_owner.py`, `test_crews_father_monitor.py` — koriste NOVE module `src/crews/father/...`.
- `src/crews/father/db.py` već ima `get_owners_with_changes` / `get_clients_with_changes` (sa `db_cfg` parametrom) — zamena za stare iz `crew_db.py`; korišćeni samo u uklonjenom `_crew_loop`.

### Van obima

- Godfather/selfimprove tok — nepovezan, ostaje netaknut.
- Ponašanje `ai_monitor_loop` — ne menja se.

## Dizajn

Nema nove arhitekture. `ai_monitor_loop` ostaje **jedini** AI/insight pozadinski tok father-a, već testiran. Uklanjanje starog toka ne menja ponašanje pri greškama — `ai_monitor_loop` već ima `try/except` + `asyncio.CancelledError` rukovanje.

Uticaj na operacije: `_crew_loop` je trčao svakih ~60s zovući Groq bez `FATHER_AI_ENABLED` kapije — uklanjanjem se eliminiše nepotreban LLM trošak/rate limit.

## Testiranje / verifikacija

1. **Baseline:** pokrenuti celu test suite pre brisanja (~2317 passed, 7 skipped).
2. **Posle brisanja:** pokrenuti celu test suite — očekivani rezultat: tačno 5 uklonjenih test fajlova manje; sve ostalo prođe.
3. `bash -n` na izmenjenim fajlovima (provera sintakse).
4. Ruff na izmenjenim Python fajlovima.
5. House-rules quick check (treba ostati PASS).
6. `git diff` pregled — potvrditi da su uklonjeni tačno navedeni fajlovi.

## Zabeleženo u backlogu

- F5-14 označiti kao Završeno (posle uspešne verifikacije) sa commit ref.
- B2 (stari `_crew_loop` čeka odluku) — rezolucija: stari `_crew_loop` se uklanja; novo `ai_monitor_loop` je jedini tok.