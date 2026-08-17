# Alembic Clean-up: Uspostavljanje reda u šemi — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Učiniti alembic funkcionalnim na PostgreSQL bez rizika po produkcijsku bazu, i razrešiti test pollution.

**Architecture:** Alembic trenutno NE radi (alty_version ne postoji nigde; migracije kreiraju već postojeće create_all tabele → DuplicateTable; 4 šeme su haotično popunjene; pravi podaci samo u frizer_e276ed25 + father/godfather). Plan uspostavlja red: pravi backup, utvrđuje jedinu pravu šemu za svaki servis, kreira alembic_version na PRAVU lokaciju (father), stamp-uje na head, i popravlja test pollution. Nema destruktivnih operacija na podacima.

**Tech Stack:** alembic, SQLAlchemy async, PostgreSQL (podman), pytest, bash (backup)

## Global Constraints

- **BACKUP PRVI:** pre bilo kakve akcije kreira se svež `pg_dump` backup; on se NE briše dok se clean-up ne verifikuje (7 dana).
- **NEMA destruktivnih operacija na podacima:** nijedan `DROP`/`DELETE`/`TRUNCATE`; samo `CREATE`/`ALTER`/`stamp` (idempotentno). Downgrade se testira SAMO na kopiji.
- **Pravi podaci su u `frizer_e276ed25` (child), `father` (father servis), `godfather` (godfather servis), `config` (default config).** NIŠTA se ne menja u tabele sa podacima; alat radi samo na alembic_version + prazne strukture.
- Alembic se poziva SA DATABASE_URL env-om (NE iz `.env` stalno — da izbegne test pollution): `DATABASE_URL=... alembic <cmd>`.
- `.env` se NE menja za alembic (DATABASE_URL se prosleđuje inline) — da ne pokvari testove.
- Postojeći testovi moraju ostati zeleni posle clean-up-a (2202 passed / 6 skipped; test_alembic 9 mora prolaziti).
- ruff čist.
- Srpski jezik.

## Analiza rizika (kompletna — pokriva svaki scenario)

### R1 — Gubitak podataka
**Rizik:** pogrešna migracija/ALTER obriše ili ošteti redove u `frizer_e276ed25`/`father`/`godfather`.
**Mitigacija:** (a) svež backup pre svega; (b) plan NIKAD ne radi DROP/DELETE na tabelama sa podacima; (c) sve nedestruktivno (CREATE/ALTER/stamp); (d) verifikacija broja redova pre/posle za ključne tabele.

### R2 — Alembic_version na pogrešnoj lokaciji
**Rizik:** alembic_version se kreira u public/config umesto father, pa alembic i dalje ne vidi verziju.
**Mitigacija:** eksplicitno `version_table_schema="father"` u env.py `context.configure`; verifikacija kroz SQL da samo `father.alembic_version` postoji.

### R3 — Migracije kreiraju već postojeće tabele (DuplicateTable)
**Rizik:** `upgrade head` puca jer create_all već ima sve tabele.
**Mitigacija:** NE pokreće se `upgrade head` odmah. Umesto toga: (a) kreira se alembic_version na father, (b) `stamp head` (upisuje verziju bez izvršavanja migracija — ispravno jer tabele već postoje), (c) `upgrade head` se pokreće samo da POTVRDI da je na head (treba reći "No new upgrade operations" bez izvršavanja). Ako ipak pukne na neku migraciju, to je SIGNAL da ta migracija nije primenjena i zahteva ručnu proveru — NIKAD se ne forsira.

### R4 — Test pollution (DATABASE_URL u .env → 9 test fail-ova)
**Rizik:** DATABASE_URL u `.env` curi u alembic testove pa koriste PG umesto SQLite.
**Mitigacija:** DATABASE_URL se NE stavlja u `.env`; prosleđuje se inline samo za alembic komande. Testovi ostaju na SQLite (alembic.ini default). Verifikuje se da `.env` NEMA DATABASE_URL liniju.

### R5 — Haotične šeme (child tabele u 4 šeme)
**Rizik:** zabuna koja šema je prava; pogrešan `search_path`.
**Mitigacija:** Ovo STANJE SE NE MENJA u ovom planu (pre-postojeće, van opsega). Plan se fokusira SAMO na alembic_version + PROVERU da pravi podaci ostanu netaknuti u frizer_e276ed25/father/godfather. Dokumentuje se opservacija (child tabele duplirane u config/father/godfather ali prazne).

### R6 — Downgrade ošteti bazu
**Rizik:** rollback kroz alembic ošteti produkk.
**Mitigacija:** Downgrade se NE izvršava na produkciji. Ako se testira, samo na kopiji baze (restore backup u zaseban DB).

### R7 — Servisi padnu posle clean-up-a
**Rizik:** ako alembic migracija promeni šemu a servis modeli očekuju drugačije.
**Mitigacija:** jer plan ne menja tabele (samo alembic_version + stamp), servisi se NE prekidaju. Verifikuje se da su servisi aktivni pre i posle.

### R8 — Backup nevalidan
**Rizik:** backup ne sadrži sve (greška pg_dump).
**Mitigacija:** verifikacija backup-a — zcat + grep očekivane tabele; veličina > 200KB.

### R9 — Alembic poziva sa lošim DATABASE_URL
**Rizik:** alembic se poveže na pogrešnu bazu.
**Mitigacija:** DATABASE_URL se gradi IZ iste config vrednosti kao aplikacija (postgresql+asyncpg://bot:PASS@127.0.0.1:5432/moj_bot_sistem); verifikacija da je `alembic current` PostgresqlImpl i da vidi pravu bazu.

---

### Task 0: Verifikacija backup-a + uslovi (pre svega)

**Files:**
- Nema izmena.

- [ ] **Step 1: Napraviti svež backup**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && source .env 2>/dev/null; bash scripts/backup.sh`
Expected: `Backup complete: ./backups/moj_bot_sistem_<TIMESTAMP>.sql.gz`

- [ ] **Step 2: Verifikovati da je backup validan i kompletan**

Run: `zcat backups/moj_bot_sistem_<najnoviji>.sql.gz | grep -cE "CREATE TABLE|CREATE INDEX"` i `ls -la backups/moj_bot_sistem_<najnoviji>.sql.gz`
Expected: broj `>` 100 i veličina `>` 200KB. ZAPAMTI IME najnovijeg backup-a — to je recovery tačka.

- [ ] **Step 3: Zabeležiti broj redova u ključnim tabelama (pre-snapshot)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && . ./.env && set +a && .venv/bin/python - <<'EOF'
import asyncio
from sqlalchemy import text
from src.config import load_config
from src.database import get_sessionmaker

async def main():
    cfg = load_config("config")
    sm = get_sessionmaker(cfg.database)
    async with sm() as s:
        # prezervacija provere podataka - frizer_e276ed25 je child schema; config.owners ima 1 red
        for sch, tbl in [("frizer_e276ed25","appointments"),("frizer_e276ed25","employees"),
                         ("config","owners"),("father","f_ai_decisions"),("godfather","system_reports")]:
            try:
                r = await s.execute(text(f"SELECT count(*) FROM {sch}.{tbl}"))
                print(f"{sch}.{tbl} rows:", r.scalar())
            except Exception as e:
                print(f"{sch}.{tbl} ERR:", type(e).__name__)

asyncio.run(main())
EOF`
Expected: ispisuje broj redova (pre-snapshot; config.owners treba imati 1). Ovi brojevi se porede posle clean-up-a (Task 6 Step 2).

---

### Task 1: Popraviti `alembic/env.py` — eksplicitna father šema za alembic_version

**Files:**
- Modify: `alembic/env.py` (`do_run_migrations` context.configure)

**Interfaces:**
- Consumes: `FATHER_SCHEMA` (već definisan)
- Produces: `context.configure(...)` sa `version_table_schema=FATHER_SCHEMA` zasebno od `connection` config-a

- [ ] **Step 1: Napisati failing test (opciono — osnovni assert)**

Alembic env je teško unit-testati; opciono dodati u test_alembic.py proveru da se `version_table_schema` koristi. Za sada se oslanja na SQL verifikaciju u Step 3.

- [ ] **Step 2: Izmeniti `alembic/env.py`**

U `do_run_migrations` (linija 45-49), dodati `version_table_schema`:

```python
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
        version_table_schema=FATHER_SCHEMA if not is_sqlite else None,
    )
```

> Ovo garantuje da alembic_version ide u `father` šemu na PG (ne public/config). Na SQLite (test) ostaje bez šeme (kao sada).

- [ ] **Step 3: Verifikovati (na PG, inline DATABASE_URL — bez .env)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && DB_PASS=$(grep "^DB_PASSWORD=" .env | cut -d= -f2-) && DATABASE_URL="postgresql+asyncpg://bot:${DB_PASS}@127.0.0.1:5432/moj_bot_sistem" .venv/bin/alembic current 2>&1 | grep -iE "Context impl|postgresql"`
Expected: `Context impl PostgresqlImpl.` (potvrda da env.py čita DATABASE_URL inline). `current` može prikazati prazno (nema alembic_version) — to je OK zasad.

- [ ] **Step 4: Lint + commit**

Run: `.venv/bin/ruff check alembic/env.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `fix: alembic version_table_schema=father na PG (ne public/config)`
Stage: `alembic/env.py`

---

### Task 2: Kreirati alembic_version na pravoj lokaciji (father) — bez izvršavanja migracija

**Files:**
- Nema izmena koda — operativni korak na bazi.

**Interfaces:**
- Consumes: `DATABASE_URL` (inline), popravljen env.py (Task 1)
- Produces: `father.alembic_version` tabela sa `version_num = 'a4b5c6d7e8f0'` (head), BEZ izvršavanja migracija.

- [ ] **Step 1: Stamp-ati bazu na head**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && DB_PASS=$(grep "^DB_PASSWORD=" .env | cut -d= -f2-) && DATABASE_URL="postgresql+asyncpg://bot:${DB_PASS}@127.0.0.1:5432/moj_bot_sistem" .venv/bin/alembic stamp head 2>&1 | grep -iE "stamp|error|revision"`
Expected: `Running stamp_revision -> a4b5c6d7e8f0` (head). NE izvršava migracije — samo upisuje verziju. Ispravno jer create_all već ima sve tabele.

- [ ] **Step 2: Verifikovati da postoji SAMO father.alembic_version (ne public/config)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && . ./.env && set +a && .venv/bin/python - <<'EOF'
import asyncio
from sqlalchemy import text
from src.config import load_config
from src.database import get_sessionmaker

async def main():
    cfg = load_config("config")
    sm = get_sessionmaker(cfg.database)
    async with sm() as s:
        r = await s.execute(text("""
            SELECT n.nspname, c.relname FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relname='alembic_version'
        """))
        locs = [(x[0], x[1]) for x in r.all()]
        print("alembic_version lokacije:", locs)
        assert locs == [("father", "alembic_version")], f"Ocekivano samo father, dobio: {locs}"

asyncio.run(main())
EOF`
Expected: `alembic_version lokacije: [('father', 'alembic_version')]`. Ako ima više lokacija → Task 2 je krivo prošao, STAJI i istraži (ne briši nijednu — samo dokumentuj).

- [ ] **Step 3: Verifikovati `alembic current` sada prikazuje head**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && DB_PASS=$(grep "^DB_PASSWORD=" .env | cut -d= -f2-) && DATABASE_URL="postgresql+asyncpg://bot:${DB_PASS}@127.0.0.1:5432/moj_bot_sistem" .venv/bin/alembic current 2>&1 | tail -2`
Expected: prikazuje `a4b5c6d7e8f0` (head).

- [ ] **Step 4: Commit (ako ima izmena; operativan stamp nije commit-ovan)**

Nema novih fajlova; stamp je DB operacija. Ako je Task 1 vec commit-ovan, nema kod izmena.

---

### Task 3: Verifikovati da `upgrade head` više ne puca (idempotentno)

**Files:**
- Nema izmena.

**Interfaces:**
- Consumes: stamp-ovana baza (Task 2)
- Produces: potvrda da je baza već na head; `upgrade head` ne izvršava ništa (bez DuplicateTable greške).

- [ ] **Step 1: Pokrenuti `upgrade head` (TREBA reći "No new upgrade operations")**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && DB_PASS=$(grep "^DB_PASSWORD=" .env | cut -d= -f2-) && DATABASE_URL="postgresql+asyncpg://bot:${DB_PASS}@127.0.0.1:5432/moj_bot_sistem" .venv/bin/alembic upgrade head 2>&1 | grep -iE "Running upgrade|ERROR|Duplicate|No new upgrade operations"`
Expected: **BILO** "No new upgrade operations needed" (ako je na head) **ILI** prazno (već na head, alembic ništa ne radi). **NIKAKO** `ERROR`/`DuplicateTable`.

- [ ] **Step 2: Ako ipak pukne na konretnu migraciju → STAJI**

Ako `upgrade head` pokuša da izvrši neku migraciju (Running upgrade -> ...) i pukne na DuplicateTable, to znači da stamp nije uredno prošao ili head nije ispravan. **NE forsiraj, NE briši ništa.** Zabeleži tačno koja migracija i koja tabela, vrati se Task 2 i proveri. Istraži pre nego što nastaviš (systematic-debugging: root cause pre fix-a).

---

### Task 4: Test pollution — osigurati da `.env` nema DATABASE_URL

**Files:**
- Modify: `.env` (lokalno, gitignored — NIJE commit-ovan)

**Interfaces:**
- Consumes: trenutni `.env`
- Produces: `.env` BEZ `DATABASE_URL` linije (da alembic testovi ne koriste PG)

- [ ] **Step 1: Proveriti da DATABASE_URL nije u `.env`**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && grep -c "^DATABASE_URL=" .env`
Expected: `0` (već sam uklonio ranije; ako je prisutan, ukloni ga).

- [ ] **Step 2: Pokrenuti test_alembic da potvrdiš da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_alembic.py -q -p no:cacheprovider --no-cov`
Expected: `9 passed` (testovi koriste SQLite iz alembic.ini, ne PG).

- [ ] **Step 3: Pokrenuti CELU unit suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: `2202 passed, 6 skipped` (00: bez DATABASE_URL u .env). Ako test_alembic padne → nisi uklonio DATABASE_URL, vrati se.

---

### Task 5: Verifikovati da su podaci netaknuti (post-snapshot) + servisi aktivni

**Files:**
- Nema izmena.

- [ ] **Step 1: Postupno porediti broj redova sa pre-snapshotom (Task 0 Step 3)**

Run: (ista komanda kao Task 0 Step 3)
Expected: isti brojevi kao pre-snapshot. Ako se razlikuju → nešto je pogođeno, STAJI i obnovi iz backup-a.

- [ ] **Step 2: Verifikovati da su svi servisi aktivni**

Run: `systemctl --user is-active father-bot godfather-bot child-bot@frizer-e276ed25`
Expected: `active`, `active`, `active` (nisu dirani; clean-up samo alembic_version).

- [ ] **Step 3: Verifikovati da gap_key i dalje postoji (iz Faze 3)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && . ./.env && set +a && .venv/bin/python -c "
import asyncio
from sqlalchemy import text
from src.config import load_config
from src.database import get_sessionmaker
async def m():
    cfg=load_config('config'); sm=get_sessionmaker(cfg.database)
    async with sm() as s:
        r=await s.execute(text(\"SELECT column_name FROM information_schema.columns WHERE table_schema='father' AND table_name='f_ai_decisions' AND column_name='gap_key'\"))
        print('gap_key:', bool(r.scalars().first()))
asyncio.run(m())"`
Expected: `gap_key: True`.

---

### Task 6: Dokumentacija + finalni commit

**Files:**
- Modify: `docs/` (alembic README ili AGENTS.md napomena)

- [ ] **Step 1: Dokumentovati kako se alembic poziva na PG (inline DATABASE_URL)**

Kreiraj/apdejtuj `alembic/README` (ako postoji) sa:
- Alembic se na PG poziva: `DATABASE_URL="postgresql+asyncpg://bot:<pass>@127.0.0.1:5432/moj_bot_sistem" alembic <cmd>`.
- DATABASE_URL se NE stavlja u `.env` (zbog test pollution).
- Baza se održava create_all pri startu + alembic stamp/version za praćenje; upgrade head služi samo za NOVE migracije (one koje menjaju postojeće tabele), ne za osnovne tabele.

- [ ] **Step 2: Finalni commit**

```bash
git status --short
git add -u
git commit -m "docs: alembic clean-up - father version_table_schema, DATABASE_URL inline, poznate sirne"
```

- [ ] **Step 3: Finalna verifikacija**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov
```
Expected: `2202 passed, 6 skipped`. Servisi aktivni. Backup zadržan.

---

## Backup / Recovery provera (za svaki slučaj)

Ako nešto pođe po zlu u bilo kom koraku:

1. **Obnovi iz backup-a** (svež, Task 0): `zcat backups/moj_bot_sistem_<najnoviji>.sql.gz | podman exec -i moj_bot_sistem_postgres_1 psql -U bot moj_bot_sistem`
2. Alembic_version tabela se može obrisati ako je na pogrešnoj lokaciji — ali SAMO uz eksplicitno znanje da su podaci u pravim šemama netaknuti. Po default-u se NE briše; dokumentuje se.

## Van opsega (za budućnost)

- Ne menja se haotična duplikacija child tabela u config/father/godfather (pravi podaci samo u frizer_e276ed25) — dokumentovano, zaseban zadatak.
- Ne radi se `downgrade` testiranje na produkciji (samo na kopiji).
- Ne uvodi se alembic za CHILD šeme (one su per-bot, create_all ih kreira) — alembic služi za father/godfather.
