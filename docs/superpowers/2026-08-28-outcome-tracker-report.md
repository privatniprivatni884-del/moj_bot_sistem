# SI-1: OutcomeTracker — Final Feature Report

> **Datum:** 2026-08-28
> **Branch:** `feat/si1-outcome-tracker`
> **Status:** Kompletiran; full suite 2371 passed, 12 skipped, coverage 91.42%

---

## 1. Cilj

Izmeriti da li primenjene AI predloge (usluge, lokacije, rasporedi, KB stavke)
stvarno smanjuju ponovljena pitanja klijenata. Implementiran je celovit
outcome-measurement tok: detekcija intenta → praćenje pitanja → merenje
ishoda po 1/7/30/90 dana → agregacija metrika → alati za negativne ishode →
prikupljanje feedback-a → dashboard API.

## 2. Obim — šta je urađeno (11 zadataka)

| # | Zadatak | Rezultat |
|---|---------|----------|
| 1 | Prosirenje `f_ai_decisions` outcome kolonama + `rollback_info` | Commit `142eb6d`, `010c0c3` |
| 2 | `QuestionLog` + `OutcomeMeasurement` tabela/modela | Commit `0d8bdca` |
| 3 | Detekcija intenta (`intent.py`) | Commit `6f017b0` |
| 4 | Core merenje (`outcome_tracker.py`): `measure_outcome`, `backfill`, z-test | Commit `53cf6a4` |
| 5 | Agregacija metrika (`metrics.py`) | Commit `4ef9346` |
| 6 | Alerti za negativne ishode + auto-rollback (`alerts.py`) | Commit `dea258b` |
| 7 | Prikupljanje feedback-a (`feedback.py`) | Commit `bd63d84` |
| 8 | Dashboard API rute (`routes/outcomes.py`) | Commit `8a433a9` |
| 9 | Eksporti paketa `selfimprove` | Commit `3c07e08` |
| 10 | Dnevni scheduleri job (`scheduler.py`) | Commit `b80ad50` |
| 11 | Verifikacija celokupnog test suite-a + fix migracija | Commit `b7eedbf` |

## 3. Ključne odluke i odstupanja od plana

### Task 8 — rute po konvenciji koda (odluka korisnika, "opcija 1")
Plan je predvideo zasebnu `build_outcomes_app()` + `app.merge(...)`. Kodeks
koristi deljeni `routes` RouteTableDef montiran preko `app.add_routes(routes)`
u `src/bot/father.py:313`. Korisnik je odobrio konvencijski pristup:
`@routes.get("/api/outcomes/{bot_id}")`, `@require_auth`, DB config iz
`request.app.get("db_cfg")`.

### Task 11 — migracioni konflikt (root cause + fix)
Otkriven realan plan-vs-kod integracioni defekt koji je rušio 12 testova:

- **Root cause:** Postojeća deployment migracija `c7d8e9f0a1b2`
  ("Align schemas with SQLAlchemy models") sadrži `_create_missing_tables()`
  koja auto-kreira SVE father tabele iz živog SQLAlchemy model metadata sa
  `checkfirst=True`. Pošto su `QuestionLog`/`OutcomeMeasurement` dodati u
  modele, ta stara migracija je počela da kreira `f_question_log` i
  `f_outcome_measurements` rano u lancu → eksplicitne migracije
  `e1a2b3c4d5e6`/`f2b3c4d5e6f7` su udarile "table already exists".
- **Fix (odluka korisnika, "Opcija A"):** Obje nove migracije su učinjene
  idempotentnim — `_table_exists()` guard na `create_table` +
  `CREATE/DROP INDEX ... IF EXISTS`, po obrascu `c7d8e9f0a1b2`/`a4b5c6d7e8f0`.
  Sigurno na fresh install I postojeće/live baze.
- **Verifikacija:** 12 testova prošlo; pun suite zelen.

## 4. Verifikacija

```
test_alembic.py ............. 13/13 passed
test_fresh_install + test_schema_alignment ... 4 passed, 1 skipped
FULL SUITE: 2371 passed, 12 skipped   |   Coverage: 91.42% (>= 90%)
Ruff: čist na svim novim fajlovima
Alembic: jedan head (f2b3c4d5e6f7); upgrade→head → downgrade→base roundtrip bez greške
```

## 5. Primeđbe koje se prenose dalje (carried-forward)

1. **Async DB funkcije** (`measure_outcome`, `backfill`, feedback upisi) nisu
   pokrivene konkretnim unit testovima — planom skopirano; verifikovano kroz
   ceo suite (integraciono), ali bez direktnih testova bez mreže.
2. **Scheduler** (`daily_outcome_job`) je implementiran kao async korutina,
   ali NIJE žičano u 02:00 UTC scheduler — domen plana je bio samo modul;
   integracija u postojeći scheduling ostaje za naredni korak.
3. Manje redundantne konstrukcije (npr. `assert result` vs. tačan string,
   dupli tail regex u intent-u, `_proportion_z_test`/`backfill_all`-ov
   `min_sample`) su plan-mandated i zadržane kao takve.
4. `OutcomeMeasurement.decision_id` je običan `Integer` (bez FK) — `decision_id
   or 0` sentinel u `store_feedback` je validan.
5. Production DB nije menjan; alembic default je sqlite `test.db`.

## 6. Pokretanje

```bash
# pokreni testove
.venv/bin/python -m pytest -q

# migracije na čistu bazu
.venv/bin/python -m alembic upgrade head
```
