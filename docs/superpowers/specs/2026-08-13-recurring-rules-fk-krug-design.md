# Rešavanje cikličnog FK-a između appointments i recurring_rules

**Datum:** 2026-08-13
**Status:** PREDLOŽENO

## Problem

U `src/models/child.py` postoje dva FK-a koji upućuju jedan na drugi:

- `Appointment.recurring_rule_id` → `recurring_rules.id` (child.py:206, nullable)
- `RecurringRule.appointment_id` → `appointments.id` (child.py:216, NOT NULL)

Posledice:

1. **SAWarning** pri svakom startu: *"Cannot correctly sort tables; there are unresolvable cycles between tables appointments, recurring_rules"* — SQLAlchemy ne može topološki da sortira tabele za `create_all`. U novijoj verziji SQLAlchemy ovo postaje greška.
2. **"Kokoška i jaje"** — `RecurringRule.appointment_id` je NOT NULL, pa se rule ne može kreirati bez prethodnog termina, a `appointment.recurring_rule_id` se postavlja tek posle kreiranja rule-a. Nema FK zaštite integriteta u trenutku unosa.
3. Isti ciklus bi postojao i u čistom PostgreSQL-u (nije SQLAlchemy-specifično) — problema su dizajn šeme, ne alat.

## Odluka

**Pristup 1: uklanja se `RecurringRule.appointment_id`.**

- "Root" termin serije se **izvodi** iz `Appointment.recurring_rule_id` (najstariji termin sa datim `recurring_rule_id`).
- `Appointment.recurring_rule_id` se zadržava — produkcijski kod ga koristi (`cancel.py`).
- `RecurringRule.appointment_id` se **nigde ne čita u produkciji** (potvrđeno grep-om) — mrtvo polje koje pravi ciklus.

## Istraga — utvrđeno stanje

- Kolona `recurring_rules.appointment_id` + FK `recurring_rules_appointment_id_fkey` postoji u **4 sheme**: `frizer_e276ed25`, `father`, `config`, `godfather`.
- Sve sheme imaju **0 redova** u `recurring_rules` → drop je bezbedan.
- `alembic/env.py:24` targetira **samo** `FATHER_SCHEMA = "father"`.
- `godfather.py:55` radi `Base.metadata.create_all` **bez filtera** → child tabele (appointments, recurring_rules) iscuruju u godfather i config sheme.
- Child sheme se održavaju kroz `create_all` + ručne ALTER blokove (`startup.py:24-48`).

## Dizajn

### 1. Izmena modela (`src/models/child.py`)

- Uklanja se linija 216:
  `appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), nullable=False)`
- `RecurringRule` zadržava: `frequency`, `day_of_week`, `end_date`, `is_active`, `created_at`, `updated_at`.

### 2. Zajednička idempotentna funkcija za drop kolone

Nova funkcija (u `src/database.py`) koja se koristi iz sva tri startup puta i iz alembic migracije:

```
async def drop_recurring_rule_appointment_id(conn, schema: str) -> None:
```

**Dialect-aware (kritično):** testovi rade na `sqlite://`, a SQLite ne podržava `DROP CONSTRAINT` ni `DROP COLUMN` kad FK pokazuje na tu kolonu (verifikovano). Funkcija ima granu:
- **PostgreSQL**: puna logika ispod.
- **SQLite / ostali dialecti**: `return` (no-op) — jer se na SQLite tabela kreira sveže iz modela (bez kolone), pa drop nije potreban.

PostgreSQL logika (idempotentna):
1. Proveri da li postoji FK `recurring_rules_appointment_id_fkey` u shemi (`pg_constraint`).
2. Ako postoji → `ALTER TABLE {schema}.recurring_rules DROP CONSTRAINT recurring_rules_appointment_id_fkey`.
3. Proveri da li kolona `appointment_id` postoji u `recurring_rules` (`information_schema.columns`).
4. Ako postoji → `ALTER TABLE {schema}.recurring_rules DROP COLUMN appointment_id`.
5. Ako tabela `recurring_rules` ne postoji u shemi → samo preskoči (no-op).

Poziva se iz:
- `src/bot/child/startup.py` (`_setup_db`, uz postojeći ALTER blok) — pokriva child sheme uključujući **config** (kad se child pokrene bez bot_id, `main.py:135` → `db_schema = "config"`)
- `src/bot/father.py` (`_init_db`) — pokriva `father`
- `src/bot/godfather.py` (`_init_db`) — pokriva `godfather`
- alembic migracija (za father shemu, radi istorijske konzistentnosti)

### 3. Alembic migracija

Nova migracija koja poziva istu drop logiku na `father` shemu, sa reversibilnim `downgrade`-om (vraća kolonu + FK). Reversibility je moguć jer je tabela prazna.

### 4. Izmene testova

- `tests/unit/test_recurring_integration.py`:
  - Uklanja se `appointment_id=apt.id` pri kreiranju `RecurringRule` (linije 47-52, 110-115).
  - Redosled kreiranja: `Appointment` → `RecurringRule` → postavljanje `apt.recurring_rule_id`.
- **Novi test**: verifikacija da `Base.metadata.sorted_tables` ne sadrži ciklus između `appointments` i `recurring_rules` (ne ispisuje SAWarning) — štiti od regresije.
- **Novi test**: `drop_recurring_rule_appointment_id`:
  - **SQLite grana** (default test env): poziv je no-op, ne baca grešku, idempotentan.
  - **PostgreSQL grana**: testira se kroz mock pg_constraint/information_schema upite (funkcija je dialect-aware pa se PG putanja ne izvršava na SQLite).
  - Idempotentnost: drugi poziv je no-op; bezbedan kad tabela/kolona/FK ne postoji.

### 5. Verifikacija

- Ceo suite: `python -m pytest -q` (pokrivenost ≥ 90%).
- `ruff check src/ tests/` čisto.
- Restart sva tri servisa + provera da SAWarning više ne iskače u logovima.
- Ručna provera shema: kolona i FK više ne postoje ni u jednoj od 4 sheme.

## Pokrivenost shema (dopunjeno)

| Shema | Mehanizam drop-a |
|-------|------------------|
| `father` | alembic migracija + `father.py` startup |
| `godfather` | `godfather.py` startup |
| `frizer_e276ed25` (child) | `startup.py` startup |
| `config` (default child, `main.py:135`) | `startup.py` startup kad se child pokrene bez bot_id |

## Fajlovi

| Fajl | Promena |
|------|---------|
| `src/models/child.py` | Ukloniti `RecurringRule.appointment_id` |
| `src/database.py` | Dodati `drop_recurring_rule_appointment_id` |
| `src/bot/child/startup.py` | Pozvati funkciju u `_setup_db` |
| `src/bot/father.py` | Pozvati funkciju u `_init_db` |
| `src/bot/godfather.py` | Pozvati funkciju u `_init_db` |
| `alembic/versions/xxx_drop_recurring_rules_appointment_id.py` | Nova migracija (father shema) |
| `tests/unit/test_recurring_integration.py` | Ukloniti `appointment_id`, prilagoditi redosled |
| `tests/unit/test_fk_cycle.py` (novi) | Test za sorted_tables + idempotentnost drop-a |

## Kućna pravila

Bez komentara, fajlovi ≤ 400 linija, coverage ≥ 90%, suite zelen, ruff čist. Promena dira pravu bazu (drop kolone) — **izvršenje migracije zahteva eksplicitnu potvrdu vlasnika** (AGENTS.md).

## Van opsega

- Latentni problem: `godfather.py` pravi child tabele bespotrebno (`Base.metadata.create_all` bez filtera) — zabeleženo, ne rešava se u ovom spec-u.
- Drugi raniji problemi (invite_code kolona, godfather telegram token) — zasebne teme.
