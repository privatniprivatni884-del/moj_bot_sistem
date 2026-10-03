# Analiza: `bot_registry` schema drift i nepostojeće DB kolone

**Datum:** 2026-09-30
**Status:** DRAFT — čeka odobrenje
**Tip:** Dijagnostička analiza + predlog ispravke. **Nije dizajn novog arhitektonskog koncepta.**

---

## 0. Zašto ovaj dokument postoji

Cilj: dokumentovati **dokazni lanac** od simptoma do uzroka, takav da neko bez prisustva
ove sesije može da ponovo izvede isti zaključak.

Svaka tvrdnja u ovom dokumentu je:
- **verifikabilna** — navodi se fajl:linija ili SQL/grep komanda kojom se može proveriti,
- označena kao **UTVRĐENO** (izmereno/isključeno na licu mesta) ili **PREDPOSTAVKA** (još nije provereno).

**Dokazni redosled je bitan.** Pogrešan mehanizam uzroka vodi ka pogrešnoj ispravki.
Zato je svaka sekcija „stvarni mehanizam“ sa eksplicitnim **FALSIFIKACIJSIM testom**.

---

## 1. Simptom

Dashboard pri kreiranju bota vraća:

```
sqlalchemy.exc.ProgrammingError:
(psycopg.errors.UndefinedColumn) column bot_registry.father_id does not exist
[SQL: SELECT ... FROM bot_registry WHERE bot_registry.bot_id = $1::VARCHAR]
```

`bot_id = 8901079767` ne postoji ni u jednoj `bot_registry` tabeli.

---

## 2. Konfiguracija — šta je zapravo povezano

### 2.1 Alembic cilja živu bazu — UTVRĐENO

`alembic.ini`:
```
sqlalchemy.url = postgresql+asyncpg://bot:<lozinka>@127.0.0.1:5432/moj_bot_sistem
```

`alembic/env.py:15-17`:
```python
database_url = os.environ.get(
    "DATABASE_URL",
    config.get_main_option("sqlalchemy.url", "sqlite+aiosqlite:///test.db"),
)
```

Provereno: `DATABASE_URL` **nije** setovan u shellu → koristi se `alembic.ini`.
Lozinka iz `alembic.ini` je validna (provereno direktnim `psql` → `SELECT 1` OK).

**Značenje:** migracije bi pisale u živu bazu. Nije testna.

### 2.2 Tri izvora istine za lozinku — UTVRĐENO, dugotrajni tech debt

| Izvor | Vrednost | Status |
|---|---|---|
| `alembic.ini` | `dev_password_123` (plaintext) | ✅ radi |
| `.env` → `DB_PASSWORD` | drugačija vrednost | ⚠️ nekonzistentno |
| `config/config.toml` | **[database] sekcija ne postoji** | ⚠️ pada na default |
| `src/config.py:63` | `password: str = ""` (prazan default) | ⚠️ |

`cleanup_orphan_schemas.py` čita `src.config.load_config("config")` → zato koristi
default sa praznom lozinkom → **neće se povezati**.

> **Odluka:** Ne dira se u ovom dokumentu. Odvojena tema. Zabeleženo da ne zbuniko.

---

## 3. Stanje migracija — ISPRAVKA RANIJE NALAZA

> ⚠️ **Ispravka.** U ranijoj poruci rekao sam „`alembic_version` ne postoji —
> nijedna migracija nikad nije primenjena". **To je bilo pogrešno.**

Tražio sam tabelu **bez sheme** i dobio grešku. Ispravna provera:

```sql
SELECT * FROM father.alembic_version;
 version_num
--------------
 d2b3c4d5e6f7
```

`alembic/env.py:49` postavlja `version_table_schema=FATHER_SCHEMA` → tabela živi u `father`.

```
alembic current  →  d2b3c4d5e6f7 (head)
alembic heads    →  d2b3c4d5e6f7 (head)
```

**UTVRĐENO: baza je na `head`. Nema zaostalih migracija.**

**Posledica:** `alembic upgrade head` je **NO-OP**. Ranija tvrdnja „jedna komanda rešava
sve" bila je **pogrešna**.

---

## 4. Stvarni mehanizam — tri uzroka, ne jedan

### Uzrok 1: Model i DB su neslagani jer migracije za te kolone NIKAD nisu napisane

```
grep father_id   alembic/versions/*.py  → 0 rezultata
grep power_config alembic/versions/*.py → 0 rezultata
```

Istovremeno u modelu:

- `src/models/father/bot_models.py` → `BotRegistry.father_id` postoji
- `src/models/father/experiment_models.py:39` → `f_experiments.power_config` postoji

| Tabela | Kolona | Model | Migracija | DB stanje |
|---|---|---|---|---|
| `father.bot_registry` | `father_id` | ✅ | ❌ nema | ❌ nedostaje (ručno dodato u sesiji) |
| `godfather.bot_registry` | `father_id` | ✅ | ❌ nema | ❌ nedostaje |
| `f_experiments` | `power_config` | ✅ | ❌ nema | ⚠️ **postoji u `father.f_experiments`**, nedostaje u drugoj šemi |

**FALSIFIKACIJA:** Ako bi kolone postojale u modelu ali nedostajale zbog zaostale
migracije, `alembic current` bi pokazao verziju **ispod** `head`. Pokazuje `head`.
→ Nema zaostalih migracija → migracije za ove kolone **nikad nisu napisane**.

**Zašto `head` ne može da ih doda:** `head` zna samo za revizije koje postoje na disku.
Ako nijedan fajl ne dodaje `father_id`, `head` ga neće dodati. Stanje na disku i DB
su **saglasni i obe strane su nepotpune**.

### Uzrok 2: `create_all` bez `tables=` filtera stvara duplikate

`src/bot/godfather.py:54-56`:
```python
await init_schema(engine, GODFATHER_SCHEMA)      # SET search_path TO godfather
await conn.run_sync(Base.metadata.create_all)    # ← BEZ tables= filtera
```

`src/database.py:86-91` — `init_schema` postavlja `search_path` na datu šemu.
Pa `create_all` bez filtera kreira **sve bezšemirne modele u `godfather` šemi**.

`BotRegistry.__table_args__ = {}` (bot_models.py:45) → bezšemirni → kreira se u svakoj šemi
u kojoj se to izvrši.

**Ovo je krizni obrazac.** Provereno:
```
grep -rn "create_all" src/ | grep -v "tables="
→ jedino src/bot/godfather.py:56
```

**FALSIFIKACIJA:** Ako bi `godfather.bot_registry` nastala na drugi način, ne bi bila
prazna pri prvom `create_all`. Prazna je → kreirana je pokretanjem `create_all`, nikad
popunjena.

**Kontrast — pravilno napisan obrazac** u `src/bot/child/startup.py:22`:
```python
child_tables = [t for t in Base.metadata.tables.values() if not t.schema]
await conn.run_sync(Base.metadata.create_all, tables=child_tables)
```
Isti efekat, sa filterom. Razlika je jedan argument.

### Uzrok 3: Zajednički `Base` metadata — otkriće koje menja sliku o leku

**UTVRĐENO:**
```
src/models/child.py:18  →  from src.models.base import Base
child.Base IS father.Base  →  True
child.Base.metadata tabela count → 88
bez-šeme tabele u child.Base → 46
```

`src/models/child.py` uvozi isti `Base` kao father (ne pravi pod-`Base`).
Zato `child.Base.metadata` **vidi `bot_registry`, `f_experiments`, `bot_deployments`** —
tablele koje po svom imenu pripadaju father domenu.

Popis od 46 bezšemirnih tabela uključuje:
`bot_registry`, `bot_deployments`, `f_experiments`, `f_ai_insights`, `f_prompt_versions`,
`monthly_reports`, `daily_reports`, `feature_requests_father`, …

To objašnjava zašto `frizer_e276ed25.bot_registry` postoji i zašto `c7d8e9f0a1b2`
mora da ima ručno sastavljenu listu izuzetaka.

---

## 5. Dokazi da je `father.bot_registry` KANONIČKI

Tri nezavisna izvora se slažu:

**(a) `scripts/cleanup_orphan_schemas.py:6-7`** (docstring):
```
sheme generisane iz bot_id-jeva u 'father.bot_registry'
(shema = bot_id.replace('-','_'))
```

**(b) `cleanup_orphan_schemas.py:60`** — upit je eksplicitno schema-qualified:
```sql
SELECT bot_id FROM father.bot_registry
```
Sa fallback-om `return None` → `RegistryUnavailableError` („ne mogu da utvrdim validne
šeme") → **skript odbija da briše umesto da pretpostavi**. Dizajn sa fail-safe-om.

**(c) `alembic/versions/b0a1c2d3e4f5_add_cross_bot_registry_columns.py:46`** —
migracija sama postavlja ciljnu šemu:
```python
reg_schema = None if is_sqlite else "father"
if not _column_exists(conn, "bot_registry", col_name, reg_schema):
```

**(d) `20260922_120000_add_si3_v2_quality_columns.py:60`** —
```python
with op.batch_alter_table("bot_registry", schema=schema) as batch_op:
```

**Zaključak:** postojeće odluke su jasne i međusobno saglasne —
`bot_registry` pripada `father` šemi. `godfather.bot_registry` i `frizer_e276ed25.bot_registry`
su **nameravano izbegnuti artefakti** (uzrok 2), ne deo dizajna.

---

## 6. Zašto opcija „B“ (schema u modelu) NE SME da se uradi

Moja ranija preporuka „opcija B je najbolja" bila je **pogrešna**, zasnovana na
nedovoljnom istraživanju.

`b0a1c2d3e4f5:35` već definiše **konvenciju**:
```python
reg_schema = None if is_sqlite else "father"
```
→ Model ostaje **bezšemirni**; šemu daje **pozivalac/migracija**.
Dodavanje `__table_args__ = {"schema": "father"}` u `bot_models.py:45`
**prekršilo bi tu konvenciju** i učinilo model neupotrebljivim u SQLite testovima
(isti model se koristi i za test.db — `b0a1c2d3e4f5` to eksplicitno obrađuje).

Dodatno, `BotEvent` (`bot_models.py:80-82`) već ima `{"schema": FATHER_SCHEMA}` —
što dokazuje da **postoje dva legitimna stila** u istom fajlu, ne jedan
nevaljan obrazac. Prebacivanje `bot_registry` u drugi stil je arhitektonska
odluka **van opsega ovog bug-a**.

> Ne pravi se izmena modela. Ne dira se `bot_models.py` sem kolone koja već postoji.

---

## 7. Predlog ispravke

Tri nezavisna, mala zahvata. Nijedan ne zahteva arhitektonsku odluku.

Model `bot_models.py:57`: `father_id: Mapped[str | None] = mapped_column(String(255), nullable=True, server_default="")`

| # | Tabela | Kolona | Tip | Prioritet |
|---|---|---|---|---|
| **Z1** | `godfather.bot_registry` | `father_id` | `VARCHAR(255) NULL DEFAULT ''` | **P0 — ovo je uzrok pada** |
| **Z2** | `frizer_e276ed25.bot_registry` | `father_id` | `VARCHAR(255) NULL DEFAULT ''` **+ `UPDATE` iz `father.bot_registry`** | **P1 — vidi A1, ne koristiti prazan default** |
| **Z3** | `f_experiments` (koja šema?) | `power_config` | JSONB nullable | **P1 — odvojena šema, live bug** |

#### Z1 mora biti Alembic revizija, ne runtime drift

UTVRĐENO — `godfather.py` **nema** drift listu:
```
grep "for table, col, coltype in" src/bot/godfather.py   → nema rezultata
src/bot/child/startup.py:26  → ima
src/bot/father.py:76         → ima
```

Zato `father.py:77` drift fix pokriva **samo** `father` šemu. `godfather` i child šeme
se ne popravljaju na startup. Jedini mehanizam koji ih dodaje je Alembic revizija.

#### Z2 redosled operacija (A1)

Z2 je **dvostepni**. Prazan default na postojećem redu briše podatak:

```
father.bot_registry           → frizer-e276ed25 | father1
frizer_e276ed25.bot_registry  → frizer-e276ed25
```

1. `ALTER TABLE ... ADD COLUMN father_id VARCHAR(255) DEFAULT ''` (prazan, privremen)
2. `UPDATE frizer_e276ed25.bot_registry SET father_id = f.father_id FROM father.bot_registry f WHERE f.bot_id = ...`
3. Proveriti: broj redova sa `father_id <> ''` mora biti **1**, ne 0

Ako je P2 odlučeno kao „duplikat treba nestati" → Z2 se **briše**, ne popravlja.

### Zašto Z1, a ne samo Z1

Dashboard pada jer `bot_publisher.py:66` upit **nije** schema-qualified, pa se
razrešava preko `search_path` ka `godfather`. Čak i ako `father.bot_registry` ima
kolonu (i ima — dodata ručno u sesiji), Dashboard put ne prolazi kroz nju.

Dakle: ručni fix iz prošle sesije rešava `father` service, ali **ne** Dashboard.
Ovo je bio uzrok moje prvobitne pogrešne procene.

### Z3 zahteva utvrđivanje šeme

`power_config` **postoji** u `father.f_experiments` (potvrđeno u današnjem backupu:
4 pojave). Greška je u **drugoj šemi** koja je koristi.
Koja šema → zahteva dodatnu proveru pre izmene.

---

## 8. Opcije trajnog rešenja (za odobrenje)

Ovo zahteva odluku vlasnika sistema. **Ne biram sam.**

**O1 — Minimalno (predloženo).** Tri `ALTER TABLE`, plus nova Alembic revizija koja
ih dokumentuje. Ostavlja `create_all` bezšemirne modele kao što jeste.
→ Popravlja simptom. Duplikati ostaju i nastaju.

**O2 — O1 + filtriranje `create_all`.** Popravka `godfather.py:56` da koristi
`tables=` filter kao `child/startup.py:22`.
→ Duplikati se **ne prave više**. Postojeći ostaju.

**O3 — O2 + cleanup.** Pokrenuti `cleanup_orphan_schemas.py --dry-run`, pa sa
`--execute` ukloniti neželjene sheme/duplikate.
→ Čisto stanje. **Traži potvrdu pre brisanja** — skript ima fail-safe, ali brisanje
je destruktivno.

### AMANDMAN — promene prethodno odobrenog dizajna

Pre poruke **AMANDMAN** za sve tri:

- **AMANDMAN 1:** `2026-08-26-pickle-to-json-migration.md` §6.1 navodi `except json.JSONDecodeError`.
  Implementacija je proširena na `(json.JSONDecodeError, UnicodeDecodeError)`.
  **Obrazloženje:** pickle sa `bfi` headerom daje `UnicodeDecodeError`, ne `JSONDecodeError`.
  `2026-09-30` sesija.

- **AMANDMAN 2 (predlog, traži odobrenje):** `bot_publisher.py` upit na `bot_registry`
  treba da bude **schema-qualified** kao `INSERT` u istom fajlu. Asimetrija je uzrok Z1.
  Mapa: `2026-08-11-godfather-bot-publish-design.md` L60/L98.

---

## 8a. AMANDMAN A1–A4 — design-gap review (2026-09-30)

Obavezan `design-gap-review` kroz 10 dimenzija. Vlasnik odobrio upis **2026-09-30**.
Dokazi iz koda navedeni uz svaki nalaz.

### A1 🔴 Z2 bi tiho obrisao podatak

- **Šta je propušteno:** Z2 je predlagao `DEFAULT ''` za `frizer_e276ed25.bot_registry`.
  Ali tabela sadrži isti bot čiji je pravi `father_id = father1`.
  ```
  father.bot_registry          → frizer-e276ed25 | father1
  frizer_e276ed25.bot_registry → frizer-e276ed25
  ```
  Kolona bi se popunila praznim stringom. **Tih gubitak podatka, bez greške.**
- **Zašto je bitno:** `DEFAULT ''` je legitimno u `father.py:77` jer je `father.bot_registry`
  bila prazna pri dodavanju. Uzor je bio pogrešno prenet na tabelu koja **ima** red.
- **Preporuka:** Z2 = dvostepni (`ADD COLUMN` → `UPDATE ... FROM father.bot_registry` →
  provera `count(father_id <> '') = 1`). Upisano u §7. Vidi §8.
- **Okidač:** amandman (primenjeno) + backlog DGR-8

### A2 🟡 `BotRegistry.father_id` se nigde ne čita

- **Šta je propušteno:** Provera čitanja —
  ```
  grep -rn "\.father_id" src/ | grep -v test
  → svi hits: FatherRegistry.father_id
  ```
  `FatherRegistry` je **druga klasa** (`src/models/godfather.py:11`, `{"schema": GODFATHER_SCHEMA}`),
  nema veze sa `BotRegistry`. Niko ne čita `BotRegistry.father_id` iz child/godfather šeme.
- **Zašto je bitno:** ako kolona postoji samo da bi `INSERT` u `bot_publisher.py` prošao,
  Z1 popisuje **mrtvu kopiju**. To jača O3 (ukloniti) u odnosu na O1 (popraviti).
  Takođe obrazac za P2: ako je čitanje uopšte neophodno, piše se spec, ne dodaje kolona.
- **Preporuka:** Ne dodavati kolonu radi kolone. Z1 ostaje nužan **samo** da ne pukne
  postojeći `INSERT`; dugoročno O3.
- **Okidač:** amandman + backlog DGR-9

### A3 🟡 Nema testa za `father_id` drift

- **Šta je propušteno:** `tests/unit/test_bot_publisher.py` i
  `tests/unit/test_father_registry_columns.py` postoje, ali nijedan ne pokriva
  `father_id` u `bot_registry`, ni Z2 `UPDATE` korak.
- **Zašto je bitno:** TDD redosled (dimenzija 6). Bez testa, regresija se ne hvata —
  a baš ovo je bio propust koji je doveo do trenutnog stanja.
- **Preporuka:** test koji (a) paljuje `bot_publisher` put protiv `godfather` sheme bez
  kolone → očekuje `UndefinedColumnError`; (b) nakon migracije → prolazi;
  (c) proverava `count(father_id <> '') = 1` u `frizer_e276ed25`.
- **Okidač:** amandman (dodato u §7 korake) + backlog DGR-10

### A4 ⚪ Dve linije preko 200 karaktera

- **Šta je propušteno:** limit za markdown je 200 karaktera (izabran merenjem po
  `design-gap-review` dimenzija 10). Mereno **po upisu A1–A4**: `max=265`,
  **3 linije** preko limita (`spec:392`, `:409`, `:410`).
- **Zašto je bitno:** čitljivost u terminalu/reviewu; poznati dugovi se ne oproštaju.
- **Preporuka:** Reflow **ne radi usput** — prelamanje je zaseban korak koji ne menja
  sadržaj odluka.
- **Okidač:** backlog DGR-11

### Prošlo bez nalaza

| Dimenzija | Provera | Rezultat |
|---|---|---|
| 1 — potrošači | 7 fajlova: `father/routes/publisher.py`, `commands/spec_data_godfather.py`, `godfather/telegram/{handlers,confirm,__init__}.py`, `godfather/routes/web_ui.py`, `services/bot_publisher.py` | ✅ navedeno |
| 2 — paralelni putevi | drift liste: `child/startup.py:26`, `father.py:76`; **`godfather.py` nema** | ✅ A1/Z1 sadrži nalaz |
| 3 — kontradikcije | `FatherRegistry` ≠ `BotRegistry` | ✅ A2 |
| 4 — DB/config | tri izvora lozinke | ✅ §2.2 |
| 5 — backlog duplikati | DGR-6 pokriva `schema=None` deklaracije; **ovo je drugo** (`DEFAULT ''` semantika) | ✅ DGR-8 je nova |
| 6 — testovi | | 🔴 A3 |
| 7 — lifecycle | nema novih hookova; `create_all` je startup | ✅ |
| 8 — runtime wiring | nema novih ulaza/middleware | ✅ |
| 9 — identitet verzije | Alembic je single-source; nema mutable artefakta iza imena verzije | ✅ |
| 10 — čitljivost | mereno | ⚪ A4 |

---

## 9. Odluke koje **ne** mogu da donesem

| # | Pitanje | Zašto je otvoreno |
|---|---|---|
| **P1** | Da li `bot_registry` uopšte treba da bude u child šemi? | `fd6bdc2` **Nije** dodao `bot_registry` u child (samo `father_id` default + INSERT). Tabela nastaje kroz `child/startup.py` zajedničkim `Base`-om (Uzrok 3). Nema odluke koja to je namerno pravi. |
| **P2** | Da li je duplikat `frizer-e276ed25` legitiman? | Isti bot (`frizer-e276ed25`) u `father` i `frizer_e276ed25`. `cleanup_orphan_schemas.py` smatra šemu legitimnom jer `bot_id` postoji u `father.bot_registry` — ali ne zna za duplikat tabele. |
| **P3** | Koja šema ima nedostajući `power_config`? | Nije utvrđeno. Backup pokazuje da `father.f_experiments` ima kolonu. |
| **P4** | O1, O2 ili O3? | Vlasnička odluka (§8). |

---

## 10. Rizici

| Rizik | Nivo | Napomena |
|---|---|---|
| Brisanje sheme sa podacima | 🔴 | Samo O3. Skript ima `--dry-run` default i fail-safe na nedostupni registry. |
| `create_all` bez filtera i dalje stvara duplikate | 🟡 | Samo O2/O3 rešavaju. |
| Ručni fix nije u Alembic-u | 🟡 | `father.bot_registry.father_id` dodat izvan revizija → nova baza bi bila bez nje. **Z1 migracija to popravlja** (čime bi postala canonical). |
| Tri izvora lozinke | 🟢 | Pravilno radi; tehnički dug. |

---

## 11. Backup — UTVRĐENO, spreman

| | |
|---|---|
| Cron | `0 0 * * *` → `scripts/backup_cron.sh` ✅ |
| Poslednji | **2026-09-30 00:00** (danas, 428 KB) |
| Log | `Backup OK` |
| Rotacija | 14 dana |
| Sadržaj | `pg_dump --clean --if-exists` + config tgz + dokumentovan restore |
| Validacija | `father_id` ×34, `power_config` ×4 → **današnji backup je svež i potpun** |

Restore: `podman exec -i moj_bot_sistem_postgres_1 psql -U bot moj_bot_sistem < backups/moj_bot_sistem_20260930_000000.sql.gz`

---

## 12. Zavisnost od stanja radnog stabla

Na grani `feat/si67-v1-4-a21`, radno stablo je **dirty**. Ne prelamati tuđe izmene:

| Fajl | Pripadnost |
|---|---|
| `src/bot/father.py` | **naša** sesija (drift fix) |
| `src/services/serialization.py` | **naša** sesija |
| `tests/unit/test_serialization.py` | **naša** sesija |
| `src/godfather/orchestrator/health.py` | **tuđa** |
| `tests/integration/test_orchestration_flow.py` | **tuđa** |
| `tests/unit/test_orchestrator_spawn.py` | **tuđa** |

Regresioni status: `7 failed, 67 passed, 28 errors` (bez izmena: `9 failed, 65 passed, 28 errors`).
Nije zeleno — **ne pripisivati Z1–Z3 kad testovi ne padnu.**

---

## 13. Reprodukcija nalaza

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem

# 1. Baza je na head  → upgrade head je no-op
.venv/bin/alembic current; .venv/bin/alembic heads

# 2. Kolone nemaju migraciju
grep -c father_id alembic/versions/*.py | grep -v ':0'   # prazno
grep -c power_config alembic/versions/*.py | grep -v ':0' # prazno

# 3. create_all bez filtera
grep -rn "create_all" src/ --include=*.py | grep -v "tables="

# 4. Zajednički Base
.venv/bin/python -c "from src.models.child import Base as CB; from src.models.father import Base as FB; print(CB is FB)"

# 5. father.bot_registry je izvor istine
grep -n "father.bot_registry" scripts/cleanup_orphan_schemas.py

# 6. Stanje tabela
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem \
  -c "\dt godfather.bot_registry" -c "\d frizer_e276ed25.bot_registry"
```