# Token DB-First — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PostgreSQL postaje jedini izvor istine za bot tokene i per-bot config; runtime prestaje da piše u config fajlove; kreiranje botova ide preko godfather-a (Web+REST), `create_bot.py` postaje thin client.

**Architecture:** Novi `token_resolver` (DB-first, env > DB > toml fallback uz WARNING, pa glasan error) + `db_source` (DB→Config assembly) + cache u `load_config(<bot_id>)` (infra put `"config"` NETAKNUTA — GR-4). Faze strogo: F1 (token) → F2 (poslovni config, ukidanje toml-a) → F3 (infra zapisi + uklanjanje fallbacka, gated 1 ciklus) → F4 (rescue arhive, poslednji).

**Tech Stack:** Python 3.14, SQLAlchemy 2.0 async (asyncpg), python-telegram-bot v21+, pytest (+ `tests/postgres` varijanta), PostgreSQL 16 (podman kontejner), AES-256-GCM (`src/security.py`).

**Spec:** `docs/superpowers/specs/2026-12-22-token-db-first-design.md` (STATUS: ODOBREN 22.12.2026; GR-1…GR-11 su obavezujući deo spec-a)

## Global Constraints

- **TDD po tasku**: failing test → run/fail → implement → run/pass → commit. Bez izuzetaka.
- **Baseline-first gate** (GR-5): PRE F1 snimiti baseline: `pytest -q --tb=no 2>/dev/null | tail -1 | tee /tmp/tdb-baseline.txt` (TEST_PLAN: ~600 SQLite fix-ova su poznati). Gate po fazi = **bez NOVih fix-ova** u odnosu na baseline + coverage ≥90 na izmenjenim fajlovima.
- **Postgres testovi**: `TEST_DATABASE_URL` obavezan (conftest skip-uje bez njega). Test baza: `moj_bot_sistem_test` (conftest DROP-uje — NIKAD production `moj_bot_sistem`). Jednokratno kreiranje:
  ```bash
  PGPASSWORD="$(grep '^DB_PASSWORD=' .env | cut -d= -f2-)" psql -h 127.0.0.1 -U bot -d postgres -c "CREATE DATABASE moj_bot_sistem_test;"
  export TEST_DATABASE_URL="postgresql+asyncpg://bot:<LOZINKA_IZ_ENV>@127.0.0.1:5432/moj_bot_sistem_test"
  ```
- **Sekreti** (GR-1): ni u kom testu/dokumentu/komitu pravi token; launcheri koriste `123:ABC`-tip lattice vrednosti. `.env` nikad u git (invariant).
- **SQL**: samo parametre (ne f-string za vrednosti); **eksplicitne kolone/ORM** — nikad `SELECT *` (DGR-12 schema drift).
- **GR-4**: `load_config("config")` infra putanja se NE MENJA ni u jednoj fazi.
- **GR-3**: `[father] api_url` u config.toml = statična read-only vrednost (F3 ne uvodi DB rezoluciju).
- **Veličina fajlova** ≤400 linija (max 800) — novi moduli mali, uski fokus.
- **Commit format**: `feat(scope): …` / `fix(scope): …` / `refactor(scope): …` / `chore(scope): …` / `docs(scope): …` + `(F<x.y>)` sufiks.
- **Redosled faza**: F1 → (vlasnikova verifikacija: bot zdrav) → F2 → (1 ciklus stabilnog rada, vlasnikovo vreme) → F3 → F4. F3.5 ima eksplicitan gate.
- **Bez systemd-a**: restart servisa = ručni nohup postupak (`/home/dju/backups/ROLLBACK_2026-12-21.md`, DOPUNA 2/3); skripte detektuju odsustvo systemd-a (GR-9).
- **House rules**: review pre merge-a (fazni završetak → `code-review` skill), `scripts/check_house_rules.sh quick` zelen pre commit-a (ako hook nije instaliran — pokrenuti ručno).

## Review Focus (klase ulaza/fiaski koje spec implicira, a testovi ih moraju da pokriju)

1. **DB red nedostaje + toml prazan** → očekivanje: glasan `SystemExit` sa bot_id, NE tihi start ni duboki PTB stack-trace → test u F1.2 korak 1(d).
2. **Legacy env override i dalje pobedjuje** (`BOT_TOKEN` plaintext sa `:` diskriminatorom, `BOT_TOKEN_ENCRYPTED`) → resolver se NE poziva → test u F1.2 korak 1(a) + `tests/unit/test_config.py` ostaje zelen.
3. **Zastareo šifrat u DB redu** (dešifrovan starim/izgubljenim ključem → `InvalidTag`) → očekivanje: jasan error sa uputstvom za rotaciju (GR-9), NE kriptički crypto stack-trace → test u F1.2 korak 1(e).
4. **Resolver traži PRAVU šemu** (danas `FATHER_SCHEMA="father"`, single father; GR-3 routing za budućnost) → red u drugoj šemi ne uzrokuje lažan "nema reda" crash; 0 redova → `None`, ne izuzetak → test u F1.1.
5. **Assembly ne meša redove između botova** (F2: svaki bot ima svoju child šemu) → seed dva bota, asertiraj izolaciju → test u F2.2 korak 1.

## File Structure

**Create:**
- `src/services/token_resolver.py` — F1.1: DB čitanje tokena (async fetch + sync wrapper)
- `src/config/db_source.py` — F2.2: DB→Config assembly (registry + child šema)
- `scripts/migrate_tokens_to_db.py` — F1.6: jednokratna migracija (dry-run default)
- `scripts/backfill_owner_settings.py` — F2.6: backfill Owner kolona iz starih toml-ova
- Testovi: `tests/unit/test_token_resolver.py`, `tests/postgres/test_token_resolver_postgres.py`, `tests/unit/test_child_build_app_token.py`, `tests/unit/test_update_bot_token_db.py`, `tests/postgres/test_db_source.py`, `tests/unit/test_load_config_cache.py`, `tests/unit/test_loud_bot_id.py`, `tests/unit/test_backfill_owner.py`, `tests/postgres/test_owner_settings_columns.py`

**Modify:**
- `src/bot/child/main.py` (build_app: token rezolucija) — F1.2; `_on_startup` bot_id default — F2.4
- `src/bot/child/startup.py` (`_on_startup` assembly umesto sync; `_setup_db` ALTER lista) — F2.1, F2.4
- `src/bot/child/handlers.py:146`, `src/bot/child/client_views.py:17,107`, `src/handlers/guidance_owner.py:101,154,175` — F2.4 (glasan error umesto `"config"` defaulta)
- `src/config/__init__.py` (load_config bot put: cache + fallback; F3: fallback removal) — F2.3, F3.5
- `src/models/child.py` (Owner +6 kolona) — F2.1
- `src/services/bot_publisher.py` (create_bot: `write_token=False`; F2: bez toml-a) — F1.3, F2.5
- `scripts/create_bot.py` (`create_config` paramitar; thin client; F3: mrtav kod) — F1.3, F1.5, F3.1, F3.4
- `scripts/update_bot_token.py` (DB upis + restart detekcija) — F1.4, F3.3
- `.env.example`, `docs/ops/runbook.md`, `scripts/check_house_rules.sh` — F3.2, F3.3, F3.6
- `docs/superpowers/specs/2026-12-22-token-db-first-design.md` — F3.7 (TECH-2 reflow)

---

## FAZA F1 — Token u DB

### Task 1 (F1.1): Token resolver modul

**Files:**
- Create: `src/services/token_resolver.py`
- Test: `tests/postgres/test_token_resolver_postgres.py`, `tests/unit/test_token_resolver.py`

**Interfaces:**
- Consumes: `src.models.father.BotRegistry`, `src.config.DatabaseConfig`, `load_config("config").database`, `src.database.get_engine/get_sessionmaker`
- Produces:
  - `async def fetch_token_encrypted_from_db(bot_id: str, db_cfg: DatabaseConfig) -> str | None`
  - `def resolve_token_encrypted_sync(bot_id: str) -> str | None` — self-contained `asyncio.run` (vlastiti engine, `dispose()` u `finally`), DB greška → `logger.warning` + `None` (NE raise)

- [ ] **Step 1: Napisati failing postgres test**

`tests/postgres/test_token_resolver_postgres.py` (fixture-i: `father_session`, `bot_master_key`):
- `test_fetch_returns_ciphertext`: seed `BotRegistry(bot_id="tst-frizer", token_encrypted=encrypt_token("123:ABC"), owner_telegram_id=1, template="frizer")` → `fetch_token_encrypted_from_db("tst-frizer", db_cfg)` vraća TAJ šifrat (hex string).
- `test_fetch_unknown_bot_returns_none`: `fetch("nepostojeci")` → `None` (review focus #4: nema izuzetka).

Run: `TEST_DATABASE_URL=$TEST_DATABASE_URL pytest tests/postgres/test_token_resolver_postgres.py -v`
Expected: FAIL (modul ne postoji).

- [ ] **Step 2: Napisati failing unit test (DB down → None + WARNING)**

`tests/unit/test_token_resolver.py`: `test_resolve_sync_db_down_returns_none` — monkeypatch `fetch_token_encrypted_from_db` da baca `ConnectionError` → `resolve_token_encrypted_sync` vraća `None` i `caplog` sadrži "warning" (review focus: fallback lanac ne puca).

- [ ] **Step 3: Implementirati `src/services/token_resolver.py`**

Async fetch: `select(BotRegistry.token_encrypted).where(BotRegistry.bot_id == bot_id)` preko `get_sessionmaker(db_cfg)` — ORM, eksplicitna kolona (DGR-12). Sync wrapper: `db_cfg = load_config("config").database`; `asyncio.run(_fetch_isolated(...))` gde `_fetch_isolated` KREIRA I `dispose()`-uje vlastiti engine (DGR-48: ne deliti sessionmaker between loop-ovima); sve izuzetke → warning + None.

- [ ] **Step 4: Run oba testa → PASS**; `pytest tests/unit/test_config.py -q` → zelen (nema diranja).
- [ ] **Step 5: Commit** — `git add src/services/token_resolver.py tests/unit/test_token_resolver.py tests/postgres/test_token_resolver_postgres.py && git commit -m "feat(father): token resolver DB-first (F1.1)"`

### Task 2 (F1.2): build_app wiring — env > DB > toml(WARNING) > glasan error

**Files:**
- Modify: `src/bot/child/main.py` — `build_app`, odmah posle `cfg = _child.load_config(bot_id)` (~linija 77)
- Test: `tests/unit/test_child_build_app_token.py`

**Interfaces:**
- Consumes: `resolve_token_encrypted_sync` (F1.1)
- Produces: startup ugovor — prioritet tokena: (1) env `BOT_TOKEN`/`BOT_TOKEN_ENCRYPTED` (load_config override, dirati ne), (2) DB red, (3) toml + WARNING (F1 ciklus), (4) `SystemExit`; `InvalidTag` pri eager dešifrovanju → `SystemExit` sa uputstvom rotacije (GR-9)

- [ ] **Step 1: Failing testovi** (`monkeypatch` resolvera i env-a; `build_app` se ne startuje — testira se samo rezolucioni blok; izvući ga u helper `_resolve_startup_token(cfg, bot_id) -> None` u `main.py` da bi bio testirati bez PTB build-a):
  - (a) `test_env_token_skips_resolver`: env `BOT_TOKEN` postavljen → resolver mock NE pozvan.
  - (b) `test_db_token_used`: resolver vraća `"abcdef"` → `cfg.bot.token_encrypted == "abcdef"`.
  - (c) `test_toml_fallback_warns`: resolver `None`, cfg ima token → `caplog` WARNING sadrži "F3".
  - (d) `test_no_token_exits`: resolver `None`, cfg prazan → `SystemExit`, message sadrži bot_id (review focus #1).
  - (e) `test_invalid_tag_rotation_hint`: monkeypatch `src.security.decrypt_token` baca `InvalidTag` → `SystemExit` sa "rotacij" u poruci (review focus #3).

- [ ] **Step 2: Run → FAIL** (`pytest tests/unit/test_child_build_app_token.py -v`).
- [ ] **Step 3: Implementirati** `_resolve_startup_token` + poziv u `build_app` pre PTB build-a; eager `cfg.bot.token` touch u `try/except Exception` → `SystemExit` sa kontekstom (bot_id + GR-9 hint).
- [ ] **Step 4: Run → PASS** + `pytest tests/unit/test_config.py -q` zelen (review focus #2).
- [ ] **Step 5: Commit** — `feat(child): build_app token rezolucija env>DB>toml (F1.2)`

### Task 3 (F1.3): create_bot — token ne ide u toml

**Files:**
- Modify: `scripts/create_bot.py` — `create_config(...)` (+`write_token: bool = True`; kad `False` → `token_encrypted=""`)
- Modify: `src/services/bot_publisher.py` — poziv `create_config(...)` (~linija 150) → `write_token=False`; DB INSERT ostaje (šifrat = `encrypt_token(token)` umesto čitanja iz toml-a)
- Test: `tests/postgres/test_create_bot_postgres.py` (proširenje)

**Interfaces:**
- Consumes: `create_config(write_token=False)`
- Produces: artefakt create_bot-a = toml BEZ tokena + `father.bot_registry` red SA šifrom; potrošači (F1.2) rešavaju iz DB

- [ ] **Step 1: Failing postgres test** (fixture-i `father_session`, `tmp_path`, `bot_master_key`): `create_bot(bot_id="tst-pub", token="999:XXX", owner_id=42, template="frizer", hosting="client", db_cfg)` → success; `config/tst-pub.toml` postoji i `toml.load(...)["bot"]["token_encrypted"] == ""`; registry red se dešifruje u `"999:XXX"`; postojeći `test_create_bot_upisuje_prave_booleane` ostaje zelen.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implementirati** paramitar + publisher izmenu (INSERT dobija `encrypt_token(token)` direktno — bez toml read-back).
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(publisher): create_bot ne upisuje token u toml (F1.3)`

### Task 4 (F1.4): update_bot_token → DB

**Files:**
- Modify: `scripts/update_bot_token.py`
- Test: `tests/unit/test_update_bot_token_db.py`

**Interfaces:**
- Produces: `async def update_token_in_db(bot_id: str, new_token: str, db_cfg: DatabaseConfig) -> None` — red postoji → update `token_encrypted`; ne postoji → `ValueError("bot nije u registry-u — kreiranje je preko create_bot/godfather")`
- Consumes: `BotRegistry`, `get_sessionmaker`

- [ ] **Step 1: Failing testovi**: (a) postgres/unit: seed red → update → dešifruje se novi token; (b) nepoznati bot → `ValueError` sa hint-om; (c) `--restart` bez systemd-a (monkeypatch `subprocess.run` za `systemctl` → returncode≠0) → ispis "ručni postupak" (nohup komanda iz ROLLBACK doc), exit 0 (GR-9, delimično — F3.3 dopunjuje).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implementirati** DB putanju (toml se dodiruje SAMO ako fajl još postoji — transition, F3.5 čisti); restart detekcija.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(scripts): update_bot_token piše u DB (F1.4)`

### Task 5 (F1.5): create_bot.py = thin client (child mod)

**Files:**
- Modify: `scripts/create_bot.py` — `main()` template-mod: umesto lokalnog `create_config` → `POST {godfather}/api/bot`
- Test: `tests/unit/test_create_bot_thin_client.py`

**Interfaces:**
- Consumes: godfather URL = env `GODFATHER_API_URL` ili `load_config("config").godfather` port → default `http://127.0.0.1:8002`; auth `X-API-Key` = env `BOT_MASTER_KEY`
- Produces: CLI ugovor: `create_bot.py --template frizer --owner-id N --token T [--bot-id X]` → REST poziv; `--father/--godfather` modovi → WARNING deprecacije na stderr + i dalje rade (uklanjanje F3.4)

- [ ] **Step 1: Failing testovi** (monkeypatch aiohttp): (a) telo POST-a = `{"bot_id":…, "token":…, "owner_id":…, "template":…, "hosting":…}`; (b) 201 → ispis uspeha; (c) connection error → exit 1 + "godfather nije dostupan"; (d) `--father` → deprecation warning u stderr.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implementirati** (lokalni `create_config` put ostaje samo za father/godfather modove do F3.4).
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(scripts): create_bot thin client preko godfather REST (F1.5)`

### Task 6 (F1.6): Migracija + operativna verifikacija (frizer-e276ed25)

**Files:**
- Create: `scripts/migrate_tokens_to_db.py` (`--dry-run` default; `--apply`)
- Test: `tests/unit/test_migrate_tokens.py` (čista funkcija `plan_migration(toml_paths, db_rows) -> list[PlanItem]`)

- [ ] **Step 1: Failing unit test**: toml sa tokenom + nema DB reda → "insert"; toml + DB red postoji → "skip (DB exists)"; prazan token → "skip".
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati. Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(scripts): token migracija dry-run/apply (F1.6)`
- [ ] **Step 6 (operativa):** `python3 scripts/migrate_tokens_to_db.py --dry-run` → za `frizer-e276ed25` očekivano "skip (DB exists)" (red verificiran 21–22.12). Restart bota ručnim postupkom (ROLLBACK doc); provera: `/tmp/child-frizer.log` BEZ fallback WARNING-a, `curl :8100/health` → `db:true`. Opciono (vlasnik): E2E sa test-bot tokenom — REST kreiranje → start bez toml tokena → `/start` → brisanje. Upis u ROLLBACK dokument.

**FAZA F1 DOD:** owner verifikacija (bot zdrav 24h+ pre F2) → `code-review` skill nad granom/commit-ima F1.

---

## FAZA F2 — Poslovni config iz DB, ukidanje `<bot_id>.toml`

### Task 7 (F2.1): Owner kolone za settings

**Files:**
- Modify: `src/models/child.py` — `Owner` +6 kolona: `booking_type: str = "fixed"`, `buffer_minutes: int = 0`, `booking_horizon_days: int = 30`, `cancel_deadline_min: int = 120`, `base_currency: str = "RSD"`, `display_currency: str = "RSD"` (defaulti = BotConfig/toml vrednosti)
- Modify: `src/bot/child/startup.py` — `_setup_db` ALTER lista (+6 unosa, isti tuple pattern kao postojeći)
- Test: `tests/postgres/test_owner_settings_columns.py`

- [ ] **Step 1: Failing postgres test**: šema sa STARIM Owner oblikom → `_setup_db` dodaje kolone sa defaultima; `create_all` na svežoj šemi uključuje kolone.
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati. Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(models): Owner settings kolone (F2.1)`

### Task 8 (F2.2): DB→Config assembly

**Files:**
- Create: `src/config/db_source.py`
- Test: `tests/postgres/test_db_source.py`

**Interfaces:**
- Produces: `async def assemble_bot_config(bot_id: str, db_cfg: DatabaseConfig) -> Config | None`
- Consumes: `child_session(db_cfg, bot_id)` (child šema), `BotRegistry` iz `FATHER_SCHEMA` (token_encrypted, template, owner_telegram_id), `Owner/Service/Schedule/Location` iz child šeme; mapping: Owner.timezone/language + nove kolone → BotConfig polja; `template` iz registry-ja; `owner_id` = Owner.telegram_id

- [ ] **Step 1: Failing postgres test**: seed registry + owner + 2 servisa + 2 rasporeda + 1 lokacija → `assemble_bot_config` vraća `Config` sa tačnim poljima (token_encrypted == registry šifrat; services/schedules/locations liste; timezone/language); **review focus #5**: seed DRUGOG bot-a → asertiraj da prvi ne vidi njegove redove (izolacija šema); owner red ne postoji → `None`.
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati** (ORM select-ovi, eksplicitni; bez `SELECT *`).
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(config): DB→Config assembly (F2.2)`

### Task 9 (F2.3): load_config(bot_id) — cache + fallback

**Files:**
- Modify: `src/config/__init__.py` — bot put `load_config` + cache API
- Test: `tests/unit/test_load_config_cache.py`

**Interfaces:**
- Produces: `set_bot_config_cache(bot_id, cfg)`, `get_bot_config_cache(bot_id) -> Config | None`, `invalidate_bot_config_cache(bot_id)`, `async def refresh_bot_config_cache(bot_id, db_cfg)` (poziva `assemble_bot_config` + `set_`)
- Promena ponašanja: `load_config(<bot_id>)`: cache hit → hit (BEZ file I/O); miss → toml put + WARNING "DB cache prazan — toml fallback (F2 ciklus)"; nema toml-a → `FileNotFoundError` (postojeće ponašanje). Infra `"config"` put i env override-ovi NETAKNUTI (GR-4).

- [ ] **Step 1: Failing testovi**: (a) hit → `toml.load` NE pozvan (monkeypatch raise); (b) miss + toml → caplog WARNING; (c) miss + bez toml-a → FileNotFoundError; (d) `invalidate` → sledeći poziv miss.
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati. Step 4: Run → PASS** + `tests/unit/test_config.py` zelen.
- [ ] **Step 5: Commit** — `feat(config): bot config cache + invalidacija (F2.3)`

### Task 10 (F2.4): Startup rewiring + glasan bot_id error

**Files:**
- Modify: `src/bot/child/startup.py` — `_on_startup`: umesto `sync_config_to_db` → `refresh_bot_config_cache` (assembly puni cache; `sm` i dalje iz `_setup_db`); owner podaci iz cache-ovanog Config-a
- Modify: `src/bot/child/main.py` — `_on_startup` bot_id default `"config"` → `SystemExit`
- Modify: 6 sites — `src/bot/child/handlers.py:146`, `src/bot/child/client_views.py:17,107`, `src/handlers/guidance_owner.py:101,154,175`: `.get("_bot_id", "config")` → `.get("_bot_id")` + `RuntimeError("bot_id nije postavljen")` ako None (GR-4)
- Test: `tests/unit/test_loud_bot_id.py`

- [ ] **Step 1: Failing testovi**: (a) source-scan test: `grep` pattern `\.get\("_bot_id", "config"\)` u `src/` → 0 pojava (regresioni branik); (b) postgres: `_on_startup` puni cache (`get_bot_config_cache(bot_id)` nije None posle); (c) `sync_config_to_db` NE poziva se na startu (monkeypatch spy).
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati. Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat(child): startup DB assembly + glasan bot_id (F2.4)`

### Task 11 (F2.5): create_bot bez toml-a

**Files:**
- Modify: `src/services/bot_publisher.py` — ukloniti `create_config` poziv + toml read-back; `encrypted = encrypt_token(token)` direktno u INSERT
- Modify: `scripts/create_bot.py` — child mod je već thin client (F1.5); `create_config` ostaje samo za father/godfather modove (do F3.4)
- Test: `tests/postgres/test_create_bot_postgres.py` (proširenje)

- [ ] **Step 1: Failing postgres test**: `create_bot` → `config/<bot_id>.toml` NE postoji; registry red tačan; child šema redovi (owners/services) postoje.
- [ ] **Step 2: Run → FAIL. Step 3: Implementirati. Step 4: Run → PASS** (F1.3 test i dalje zelen — toml sad ne nastaje ni za create_bot putanju; uskladiti asercije).
- [ ] **Step 5: Commit** — `feat(publisher): create_bot bez toml-a (F2.5)`

### Task 12 (F2.6): Backfill + ukidanje frizer toml-a (operativa)

**Files:**
- Create: `scripts/backfill_owner_settings.py` (čita stare toml-ove `[bot]` settings → UPDATE Owner kolona; `--dry-run` default)
- Test: `tests/unit/test_backfill_owner.py` (plan funkcija: tmp_path toml + lažni redovi)

- [ ] **Step 1: Failing unit test → Step 2: FAIL → Step 3: implement → Step 4: PASS → Step 5: Commit** — `feat(scripts): backfill Owner settings (F2.6)`
- [ ] **Step 6 (operativa):** `backfill --apply` za `frizer-e276ed25` (vrednosti iz toml-a → Owner kolone); `psql` verifikacija; Onda `rm config/frizer-e276ed25.toml`; restart bota (ručni postupak); verifikacija: health :8100 `db:true` + `/start` (vlasnik) + regresija: `pytest tests/unit -k "booking or schedule or guidance" -q` — bez novih fix-ova u odnosu na baseline. Upis u ROLLBACK dokument.

**FAZA F2 DOD:** owner verifikacija → `code-review` skill nad F2.

---

## FAZA F3 — Infra zapisi + uklanjanje fallbacka (gate: 1 ciklus posle F2)

### Task 13 (F3.1): Ukidanje `_update_main_config_*` (GR-3)
- Modify: `scripts/create_bot.py` (ukloniti obe funkcije + pozive); Modify: `docs/ops/runbook.md` (ručni postupak ažuriranja `[father] api_url`)
- Test: unit — `hasattr(create_bot_mod, "_update_main_config_father") == False`
- Steps: test FAIL → implement → PASS → commit `refactor(scripts): bez runtime pisanja u config.toml (F3.1, GR-3)`

### Task 14 (F3.2): Godfather TG token → .env (GR-6/GR-8) + template sync
- **Prerequisite (vlasnik, GR-6 k1):** @BotFather → provjera @GRFthrBot / Revoke + izdaj novi token.
- Modify: `.env` (vlasnik upisuje `GODFATHER_BOT_TOKEN=<novi>`); `.env.example` (+`GODFATHER_BOT_TOKEN=`, +`DB_HOST=`, komentar defaulta DB_PORT/DB_USER/DB_NAME, +`BOT_TOKEN` legacy napomena); `config/godfather.toml` + `config.toml` — mrtvi 62-znak artefakti → `""` (GR-6 k5); `docs/ops/runbook.md` — GR-6 koraci 3–4 (restart + verifikacija "Application started", `/start`)
- Test: `tests/unit/test_env_example.py` — `.env.example` sadrži ključeve `GODFATHER_BOT_TOKEN`, `DB_HOST`, `DB_PASSWORD`, `BOT_MASTER_KEY` (GR-8 DoD)
- Steps: test FAIL → ažurirati template → owner koraci (upis u .env, restart godfather, verifikacija TG) → čišćenje artefakata → commit `chore(security): godfather token u .env + template sync (F3.2, GR-6/GR-8)`

### Task 15 (F3.3): Restart detekcija + runbook rotacija (GR-9)
- Modify: `scripts/update_bot_token.py` (dopuna F1.4: `systemctl --user is-system-running` check → ispis ručnog postupka, exit 0); `docs/ops/runbook.md` (sekcija "Token rotacija (DB doba)" — 5 koraka iz spec §9)
- Test: unit — simulirani systemd-outage → izlaz sadrži "ručni postupak"/nohup komandu
- Commit `fix(scripts): restart detekcija bez systemd-a (F3.3, GR-9)`

### Task 16 (F3.4): Cleanup mrtvog koda (GR-10)
- Modify: `scripts/create_bot.py` — ukloniti `create_father_config`/`create_godfather_config` + modovi → error poruka "koristite godfather Web UI / REST"; runbook napomena "father NEMA TG token"
- Test: unit — atributi ne postoje; postojeci testovi create_bot-a zeleni
- Commit `refactor(scripts): cleanup mrtvog koda (F3.4, GR-10)`

### Task 17 (F3.5): Uklanjanje fallbacka (GATE: owner potvrđuje 1 ciklus posle F2)
- Modify: `src/config/__init__.py` — bot put: toml grana ODLAZI (cache miss → `FileNotFoundError` sa porukom "DB assembly nije pokrenut"); Modify: `src/bot/child/main.py` — toml fallback WARNING grana odlaži (DB/env only); operativa: sweep `token_encrypted` polja u preostalim `config/*.toml` → `""`
- Test: `tests/unit/test_config.py` — toml-priority testovi za bot put USKLAĐENI/ugašeni (env-priority testovi OSTAJU — GR-11/infra); `tests/unit/test_child_build_app_token.py` — (c) test zamenjen asercijom "nema toml fallbacka"
- Commit `feat(config): fallback uklonjen (F3.5, A3 ciklus istekao)`

### Task 18 (F3.6): house-rules proširenje + ecc beleška (GR-2)
- Modify: `scripts/check_house_rules.sh` — provera: `git ls-files` ne sadrži `*.tgz`/`*.sql.gz` (inače FAIL)
- Test: ručna verifikacija — `bash scripts/check_house_rules.sh quick` zelen; fake-scenario u tmp git repo (optional)
- Napomena (backlog kandidat, izvan opsega): ecc pravila žive SAMO u arhivi (`.opencode/rules/ecc/`) — restaurirati u klon (KUCNI-RED faza 1) = zasebna odluka
- Commit `chore(hooks): house-rules backup artefakti (F3.6, GR-2)`

### Task 19 (F3.7): Spec reflow (TECH-2, GR-7)
- Modify: `docs/superpowers/specs/2026-12-22-token-db-first-design.md` — mapping tabela → podsekcije po odluci; header → listići; SVE linije ≤200
- Verifikacija: `grep -cE '.{201,}' <spec>` → 0; `awk` max → ≤200
- Commit `docs(specs): reflow 2026-12-22 (TECH-2)`

**FAZA F3 DOD:** owner verifikacija → `code-review` skill.

---

## FAZA F4 — Rescue arhivskog rada (POSLE SVIH FAZA — zahtev vlasnika 22.12)

### Task 20 (F4.1): `rescue/archive-2026-12` grana
- Source: `/home/dju/ai-workspace/development/moj_bot_sistem_ARCHIVE_2026-12-21` + `/home/dju/backups/moj_bot_sistem_old_2026-12-21.tar.gz`
- [ ] **Step 1:** U arhivi: `git bundle create /home/dju/backups/archive-branches.bundle --all` + `git bundle verify` → "looks good"
- [ ] **Step 2:** Ekstraktovati stash-ove: za `N in 0..5`: `git -C ARCHIVE stash show -p "stash@{$N}" > /home/dju/backups/rescue-patches/stash-$N.patch` (6 patch-eva; `git stash list` prvo — Potvrditi 6)
- [ ] **Step 3:** Necomitovane izmene: `git -C ARCHIVE diff > /home/dju/backups/rescue-patches/uncommitted.patch` + kopirati untracked (`HERMES_AUTO_FIX_GUIDE.md`, `.github/workflows/hermes-auto-fix.yml`)
- [ ] **Step 4:** U novom klonu: `git switch -c rescue/archive-2026-12`; `git am`/`git apply --check` verify patch-eva (NE merge-ovati u main!); snapshot commit: svi rescue patch-evi + bundle u `rescue/` folder grane; `git push origin rescue/archive-2026-12`
- [ ] **Step 5:** Verifikacija: `git log rescue/archive-2026-12 --oneline | head`; `git bundle verify`; ROLLBACK dokument upis (grana push-ovana, NIJE merge-ovana)
- Commit (na grani): `chore(rescue): arhivski rad 2026-12 (stash-ovi, necomitovano, bundle)`

---

## Self-review (napravljeno pri pisanju)

- **Spec coverage:** G1→F1.1–F1.4; G2→F2.5+F3.1+F3.4; G3→F1.5 (+postojeći Web/REST, verifikacija u F1.6 operativi); G4→F1.6/F2.6 operativa + rollback po tasku; G5→F3.5 gate; G6→F2.1–F2.6. GR-1→globalna ograničenja+F3.6; GR-2→F3.6; GR-3→F3.1; GR-4→F2.3/F2.4; GR-5→Global+postgres testovi svuda; GR-6→F3.2; GR-7→F3.7; GR-8→F3.2; GR-9→F1.4(c)+F3.3; GR-10→F3.4; GR-11→N/A (bez taska). F4→F4.1. Praznina: nema.
- **Tip consistency:** `resolve_token_encrypted_sync` (F1.1→F1.2), `fetch_token_encrypted_from_db` (F1.1), `assemble_bot_config` (F2.2→F2.3/F2.4), `refresh_bot_config_cache` (F2.3→F2.4), `update_token_in_db` (F1.4), `write_token` param (F1.3→F2.5), Owner kolone (F2.1→F2.2/F2.6) — konzistentni.
- **Proportion:** plan ~spec dužine; test koraci = imena + asercije, ne pun kod osim gde je suštinsko.