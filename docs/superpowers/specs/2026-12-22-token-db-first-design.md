# Token DB-First: tokeni u bazi + kreiranje botova preko godfather-a — Design Specification

**Status**: ODOBREN — 22.12.2026 (vlasnik); gap-review GR-1…GR-11 uključeni; sledeći korak: implementacioni plan (writing-plans)
**Created**: 2026-12-22
**Related**:
- Backlog: F6-10 (sekreti van git-a), F5-12 (godfather TG token), F5-9 (create_bot.py modovi), F6-8 (father orchestracija)
- Incident 21–22.12.2026 (revoked token + neuspela obnova iz fajla — `backups/ROLLBACK_2026-12-21.md`, DOPUNA 3)

**Odluke vlasnika (22.12.2026)**:
1. "sve što se upisuje u fajlove treba skloniti"
2. kanonska tabela = `father.bot_registry` + routing
3. fallback tačno jedan ciklus pa uklanjanje
4. kreiranje preko Web UI **i** REST (oba)
5. `create_bot.py` = tanki client
6. rescue arhivskog rada = F4, posle svih faza

**Gap-review amandmi** (detalji u sekciji ispod):
- GR-1 (#1 — owner: opcija a + invariant ".env nikad u git")
- GR-2 (#2 — owner: opcija a; chmod 700 IZVEDENO 22.12; opcija b deferred)
- GR-3 (#3 — owner: statično sada + OTVORENA OBAVEZA budućeg rješenja)
- GR-4 (#4 — owner: prihvatio (i) — opseg ograničen na `load_config(<bot_id>)`)
- GR-5 (#5 — owner: prihvatio (i) — Test impact sekcija + baseline-first gate)
- GR-6 (#6 — owner: (i) — procedura + invariant; token re-issue = user prerequisite)
- GR-7 (#7 — owner: (i) — TECH-2 backlog)
- GR-8 (#8 — owner: (i) — template sync F3 task)
- GR-9 (#9 — owner: (i) — rotacija sekcija §9 + F3 runbook)
- GR-10 (#10 — owner: (i) — F3 cleanup mrtvog koda)
- GR-11 (#11 — owner: (i) — dimenzija 9 N/A obrazloženo)

---

## 1. Intent & Why (problem)

Danas **izvor istine za bot token je fajl** `config/<bot_id>.toml` (`token_encrypted`),
a DB kopija (`<father_schema>.bot_registry`) je samo replika koju pišu kreiranje i
registracija na startu. Incident 21–22.12. je to dokazao: token je revoked, fajl nije
postojao za `frizer-e276ed25`, i oporavak je zahtevao ručnu intervenciju (arhiva,
getMe verifikacija, re-šifrovanje) — pored toga što je **validan token već bio u DB**
(upsert pri startu) i što DB token već čitaju monitor i mesečni izveštaji.

Postojeća struktura je ~80% tamo gde treba (godfather TG wizard + REST + Web UI,
orchestrator pick/spawn/takeover, `BotRegistry` model sa `token_encrypted`), ali
`create_bot` i dalje upisuje token u TOML, a start čita samo TOML — DB je replica.
Cilj: **DB postaje jedini izvor istine za tokene**, runtime prestaje da piše bilo
što u config fajlove, a kreiranje botova ide jedino preko godfather-a (Web + REST),
uz `create_bot.py` kao tanki client.

## 2. Goals / Non-Goals / Anti-Goals

### Goals
- **G1**: Jedini izvor istine za token = `<father_schema>.bot_registry` (routing:
  `bot_registry.father_id` + `godfather.father_registry.schema_name`).
- **G2**: Nula runtime zapisa u config fajlove (token, godfather token, father
  api_url/port). JEDINI fajl sa tajnama posle migracije = `.env` (root tajne).
- **G3**: Kreiranje botova isključivo preko godfather-a: Web UI **i** REST (oba kanala,
  ista guvernanost); `create_bot.py` = tanki client koji zove REST.
- **G4**: Zero-downtime migracija — postojeći bot (`frizer-e276ed25`, 27 appointmends)
  nastavlja da radi bez prekida tokom svih faza.
- **G5**: Read-fallback na toml za tačno jedan release ciklus (sa WARNING logom),
  zatim uklanjanje fallback koda.
- **G6**: Poslovni config (services/schedules/locations/owner) na startu iz DB
  (child šema) — F2.

### Non-Goals
- **NG1**: `BOT_MASTER_KEY` i DB kredencijali NE idu u DB (ciklična zavisnost:
  root-of-trust ne može biti u bazi koju šifruje) — ostaju u `.env`.
- **NG2**: `godfather.bot_registry` kao centralni registry (postoji prazan, bez ORM
  modela — mogući budući zahvat, van opsega).
- **NG3**: `templates/*.toml` ostaju fajlovi (to je kod/defaulti, read-only).
- **NG4**: TG wizard `/kreiraj_bot` se ne gasi (bonus kanal) ali nije primarni;
  primarni = Web + REST (odluka vlasnika #4).
- **NG5**: Nove alembic migracije/shema promene nisu preduslov (BotRegistry već postoji);
 opcion index na `father_id` (reverzibilan).

### Anti-Goals
- Plaintext token ikogda; token u git-u; nova kopija tokena u fajlu; `SELECT *`
  nad bot_registry (DGR-12 lekcija schema-drift-a).

## 3. Constraints

- **Root of trust**: `BOT_MASTER_KEY` (64 hex) u `.env`; `src/security.py` AES-GCM
  (house SECURITY.md: "AES256 enkripcija tokena (po plan.md)" — AES-256-GCM ispunjava).
- **Bootstrap**: child start prima samo `bot_id`; DB kredencijali iz env-a
  (`DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME`) ili `config.toml [database]`
  defaulta — token rezolucija MOŽE biti tek после DB konekcije uspostavi.
- **Javni repo**: nema secret-a u commit-ovima (SECURITY.md; `config/*.toml` je
  gitignore-ovan; `.env` gitignore-ovan).
- **House rules** (KUCNI-RED + ecc pravila, arhiva `.opencode/rules/ecc/`):
  coverage ≥ 90%, TDD ("svaka akcija ima test"), review pre merge-a, git flow
  branch→dev→main, fajl ≤ 400 linija (max 800), SQL preko parametara (ne f-string),
  bandit + secrets grep (`scripts/check_house_rules.sh`).
- **Okruženje produkcije**: bez systemd-a (ručni restart, ROLLBACK dokument);
  father :8001, godfather :8002, child :8100 health; DB = lokalni podman kontejner
  `moj_bot_sistem_postgres_1` (127.0.0.1:5432).
- **Test suite**: 600 SQLite fix-ova (TEST_PLAN.md) → novi testovi idu u
  `tests/postgres` varijantu (`TEST_DATABASE_URL`, marker `postgres`).

## 4. Mapiranje odluka na načelni dizajn (obavezna sekcija)

Načelni dizajn: `plan.md` (arhiva: pogl. 1 Arhitektura, pogl. 7 Backup+DR) i
`context.md` (arhiva: vizija, tri nivoa, template sistem, Father REGISTAR/PREUZIMANJE).

Svaka odluka mapirana na: (a) relevantni pasus načelnog dizajna, (b) postojeću
arhitekturu/uzorak u kodu, (c) obrazloženje. Odluke koje MENJAJU ranije odobreni
dizajn eksplicitno su označene **AMANDMAN** ( kućno pravilo).

### A1 — Token kanonski u `<father_schema>.bot_registry`

- **(a) Načelni dizajn**: plan.md tech linija: "Token storage: AES256 u config.toml"
  **ALI** data model Father: "BotRegistry: Registar child botova: **token**, status,
  last_report_at"; context.md: Father "REGISTAR I BACKUP (spisak svih child botova
  (token...))" + "PREUZIMANJE — preuzima njegov token"
- **(b) Postojeća arhitektura/kod**: `BotRegistry` model (`token_encrypted`);
  `/api/register` upsert (start bota); `create_bot` INSERT; čitaoci:
  `crews/father/monitor.py`, `services/monthly_report.py`, silent-check, father GET API
- **(c) Obrazloženje**: Incident 21–22.12: fajl je bio single point of failure;
  DB kopija je već postojala i već je čitaju potrošači; Manje kopija = manja
  površina napada; usklađuje implementaciju sa NAMEROM načelnog dizajna
  (BotRegistry + takeover podrazumevaju father nivo sa tokenima)
- **Status**: **AMANDMAN-1** (menja tech liniju "config.toml" → DB;
  rešava unutrašnju tenziju načelnog dizajna)

### A2 — Routing: `bot_registry.father_id` + `godfather.father_registry.schema_name`

- **(a) Načelni dizajn**: plan.md tri nivoa (Father do 20 child botova, N father-a);
  context.md Godfather "FATHER BOT ORKESTRACIJA... Preuzima Father-a ako padne
  (ima pristup njegovim tokenima)"
- **(b) Postojeća arhitektura/kod**: `pick_father`/`spawn_father` (orchestrator),
  `lifecycle.takeover` kopira `(bot_id, token_encrypted, owner, template, status)`
  između father šema (lifecycle.py:298–334), `BotRegistry.father_id` kolona
- **(c) Obrazloženje**: Više father-a je predviđeno; routing već postoji u kodu;
  nema centralne tabele
- **Status**: Nije amandman (implementira postojeću nameru)

### A3 — Fallback read iz toml-a = 1 ciklus + WARNING, pa brisanje

- **(a) Načelni dizajn**: — (novo)
- **(b) Postojeća arhitektura/kod**: `load_config` toml putanja ostaje privremeno
- **(c) Obrazloženje**: Bot ionako traži DB na startu (onboarding/registracija) →
  fallback pokriva samo ivicu "DB radi, red nedostaje"; migraciona sigurnost
- **Status**: Nije amandman (nova odluka, vlasnik potvrđeno #3)

### A4 — Kreiranje: godfather Web UI + REST (primarni); `create_bot.py` = tanki client (REST `/api/bot`)

- **(a) Načelni dizajn**: context.md: "Kreiranje bota po template-u"
  (`scripts/create_bot.sh` kao primary UX) + "Ti odobravaš, Godfather izvršava"
- **(b) Postojeća arhitektura/kod**: `godfather/routes/api_bots.py` (`POST /api/bot`,
  X-API-Key), `godfather/routes/web_ui.py` (`create_bot.html`, `create_bot_submit`),
  TG wizard; svi → `bot_publisher.create_bot` (orchestrator + DB + getMe)
- **(c) Obrazloženje**: Odluka vlasnika #4 (oba kanala); jedna guvernanost; script
  kao client zadržava CLI za headless/operativne slučajeve (inkident 21–22.12. je
  pokazao vrednost CLI puta)
- **Status**: **AMANDMAN-2** (primarni UX kreiranja: skripta → godfather)

### A5 — Godfather TG token → `.env` `GODFATHER_BOT_TOKEN`

- **(a) Načelni dizajn**: plan.md tech: "Master ključ u `BOT_MASTER_KEY` env"
  (isti pattern); backlog F5-12: "config.toml — runtime, ne kod"
- **(b) Postojeća arhitektura/kod**: `src/config/__init__.py:203`:
  `GODFATHER_BOT_TOKEN` env override **Već podržan**
- **(c) Obrazloženje**: Root secret = env; nema runtime zapisa u fajl (G2)
- **Status**: **AMANDMAN-3** (blagi: F5-12 config.toml → env)

### A6 — `.env` jedini fajl sa tajnama; DB nosi per-bot sekrete (AES-GCM)

- **(a) Načelni dizajn**: SECURITY.md: "Uvek .env ili config.toml sa AES256 enkripcijom"
- **(b) Postojeća arhitektura/kod**: `.env` gitignore-ovan; `DB_PASSWORD` env override
  (config/__init__.py:193–194)
- **(c) Obrazloženje**: Root-of-trust cikli; manje kopija; DB backup (.sql.gz) sadrži
  šifrovane tokene → backup-i su osetljivi (gitignore-ovani, rotacija 14 dana)
- **Status**: **AMANDMAN-4** (blagi: SECURITY.md "env ili config.toml" →
  "env ili DB (AES-GCM)"; follow-up: ažurirati ecc pravila u arhivi)

### A7 — `config/config.toml` = statična infra konfig, read-only; runtime pisanja se ukidaju

- **(a) Načelni dizajn**: plan.md pogl. 7: "Config fajlovi → Git (dev)"
  (Već u kontradikciji sa .gitignore `config/*.toml`)
- **(b) Postojeća arhitektura/kod**: `create_bot.py::_update_main_config_father/
  _update_main_config_godfather` pišu api_url/port u config.toml
- **(c) Obrazloženje**: G2 (nula runtime zapisa); api_url/port su izvedivi iz
  `godfather.father_registry`
- **Status**: **AMANDMAN-5**: pisanje u config.toml se ukida

### A8 — Poslovni config na startu iz child šeme (DB)

- **(a) Načelni dizajn**: context.md data model (Owner/Service/Schedule/Appointment...)
  + "Bot upravlja rasporedom"
- **(b) Postojeća arhitektura/kod**: `publish_profile` (child šema init pri kreiranju),
  `onboarding.sync_config_to_db` (toml→DB sync na startu), `DBPersistence`
- **(c) Obrazloženje**: Jedan izvor za poslovne podatke; toml se gasi (F2)
- **Status**: Nije amandman (proširuje postojeće)

### A9 — DR rotacija tokena → DB update umesto "ažuriraj config"

- **(a) Načelni dizajn**: plan.md pogl. 7: "Token procuri: 2. Novi token kod
  @BotFather 3. Ažuriran config (enkriptovan) 4. Restart"
- **(b) Postojeća arhitektura/kod**: `update_bot_token.py` (F1 prelazi na DB)
- **(c) Obrazloženje**: Konzistentno sa A1
- **Status**: **AMANDMAN-6** (blagi: DR korak "config" → "DB")

### A10 — Rescue arhivskog rada u git granu `rescue/archive-2026-12`

- **(a) Načelni dizajn**: — (21 necomitovan fajl + 6 stash + nepushovane grane)
- **(b) Postojeća arhitektura/kod**: —
- **(c) Obrazloženje**: Vlasnik 22.12: "zabeleži kao deo plana... posle svih ovih akcija"
- **Status**: Nije amandman (F4, follow-up)

### Gap-review amandmi (odobrio vlasnik, 22.12.2026)

**GR-1 (nalaz #1) — Dvoslojno pravilo za sekrete [AMANDMAN pravila F6-10]:**
- Root tajne (`BOT_MASTER_KEY`, DB kredencijali, `GODFATHER_BOT_TOKEN`) → **isključivo `.env`**.
- Per-bot tokeni → **DB** (`father.bot_registry`, AES-256-GCM preko `src/security.py`).
- Invariant: **`.env` nikad u repozitorijumu** — tehnički branjeno: `.gitignore` (l3),
  pre-commit `check_house_rules.sh` provera ".env nije u gitu" (l41-45), secret scanner (l54).
  Izuzetak: `.env.example` (šablon bez secreta).
- Uslovi za DB-sekrete: AES-GCM + master ključ van DB + backup artefakti osetljivi (GR-2).

**GR-2 (nalaz #2) — Backup artefakti su osetljivi:**
- `.config.tgz` sadrži `.env` u plaintext-u (master ključ); DR zavisi od njega (runbook:44).
- Odluka (vlasnik, opcija a): (1) `chmod 700` na `backups/` direktorijume — **IZVEDENO 22.12**
  (uključujući ARCHIVE i stari tarball); (2) pravilo: nikad u git, nikad deliti nešifrovano;
  (3) F3 task: `check_house_rules.sh` — `.tgz`/`.sql.gz` nikad track-ovani; (4) runbook napomena.
- Opcija (b) (at-rest šifrovanje age/gpg) — **deferred**, possibility za kasnije.
- Napomena: arhiva/tarball nose STARI `.env` (stari master ključ + GROQ/OPENROUTER/HERMES) —
  ista zaštita; vlasnik rotira stare API ključeve ako su još aktivni.

**GR-3 (nalaz #3) — father api_url: statično SADA, ali OBavezno rješenje KASNIJE:**
- Odluka (vlasnik): `[father] api_url` u config.toml ostaje read-only infra vrijednost
  (A7 zabranjuje samo runtime ZAPIS); F3 NE uvodi DB rezoluciju odmah.
- **OTVORENA OBAVEZA (nije opcija)**: čim postoji 2+ father (ili eksplicitna odluka),
  rezolucija MORA preći na bolju i konkretniju strukturu. Dokumentovani pravci:
  (A) skeniranje `godfather.father_registry` → `<father_schema>.bot_registry WHERE bot_id`
  → URL; ili (B) centralna mapa `godfather.bot_registry` (bot_id→father_id, bez tokena).
  Cirkularnost je riješiva: `godfather.father_registry` je globalno poznata tabela.
- Runbook (F3 task): postupak ručnog ažuriranja `[father] api_url` pri promjeni topologije.
- Okidač za amandman: drugi father u produkciji.

**GR-6 (nalaz #6) — Godfather TG token: procedura + invariant [owner: (i)]:**
- Činjenica (izmereno 22.12): token NIJE recoverable lokalno — `godfather.toml`
  artefakti (62 znaka) ne dešifruju se ni starim ni trenutnim ključem (InvalidTag);
  git istorija: 0 dodatih token vrijednosti u `config.toml`; stari `.env`: nema
  GODFATHER ključa → TG kanal mrtav od 22.8 (F6-10 polovično: config.toml pražnjen,
  `.env` nikad popunjen).
- F3 numerisana procedura: (1) vlasnik: @BotFather → /mybots → provjeri postojanje
  bota (@GRFthrBot?) → Revoke + izdaj novi token; (2) upiši `GODFATHER_BOT_TOKEN`
  u `.env` (+ `.env.example` template); (3) restart godfather (ručni postupak,
  ROLLBACK doc) + VERIFIKACIJA (log "Application started", /start odgovara,
  health :8002); (4) runbook napomena; (5) očisti mrtve 62-znak artefakte iz
  `godfather.toml`.
- Invariant: **"verify pre remove"** — nikad ukloniti fajl-vrijednost prije nego
  .env ključ postoji i verificiran.
- Prerequisite: korak (1) = vlasnikova akcija (NE blokira F1/F2).
- Vizijska napomena (vlasnik, 22.12): godfather = centralni orkestrator — prati sve
  i vodi računa o svim father-ima (plan.md pogl. 1 + F6-8); ozivljenje TG kanala
  služi toj namjeni.

**GR-7 (nalaz #7) — Čitljivost: backlog, ne reflow sada [owner: (i)]:**
- Mjerenje 22.12: 13 linija >200 karaktera (header l5–7; mapping tabela A1–A10 l84–93),
  max 896.
- Odluka: **TECH-2** backlog stavka (kućna lokacija `docs/superpowers/backlog.md`);
  reflow jedan namjerni prolaz, KAD spec bude odobren/komitan.

**GR-8 (nalaz #8) — `.env.example` sinhronizacija templatea [owner: (i)]:**
- Izmereno 22.12: template ima `DB_PASSWORD`, `BOT_MASTER_KEY`, feature flag-ove,
  `OPENROUTER_API_KEY`; NEDOSTAJU `GODFATHER_BOT_TOKEN` i `DB_HOST`. Secret-a u
  templateu nema (regex provjera 0) ✓.
- F3 task: sinhronizuj template sa ciljnim skupom root ključeva:
  `GODFATHER_BOT_TOKEN` + `DB_HOST` + komentar defaulta (DB_PORT/DB_USER/DB_NAME)
  + napomena da je `BOT_TOKEN` legacy/override mehanizam (per-bot tokeni → DB).
- Korijenski obrazac (F6-10): nedokumentovan ključ = ključ koji niko ne popuni
  (TG kanal mrtav od 22.8) — template je onboarding dokumentacija.
- DoD acceptance: `grep GODFATHER_BOT_TOKEN .env.example` zelen; bez secreta u templateu.

**GR-10 (nalaz #10) — Cleanup mrtvog koda [owner: (i)]:**
- Verifikovano: `create_father_config` piše `[bot] token_encrypted`, a `father.py`
  NEMA nijednu referencu na token (HTTP servis, bez TG identiteta);
  `create_godfather_config` piše isti token u `[bot]` i `[godfather]` — godfather
  čita samo `[godfather]` (godfather.py:45).
- F3 task: nakon deprecije modova, ukloniti obje funkcije (skripta = čisti REST
  thin client); runbook napomena: "father NEMA TG token — ne dodavati token polja";
  artefakti `godfather.toml` (62 znaka, ne-dešifrujući) → GR-6 korak 5.
- Kućna pravila: KISS/YAGNI (ecc CODING-STYLE); TECH-1 presedan za cleanup stavke.

**GR-11 (nalaz #11) — Dimenzija 9 (verzija/identitet): N/A sa obrazloženjem [owner: (i)]:**
- Dokaz (22.12): 0 pogodaka `content_hash`/`sha256`/`checksum` u `src/config/`,
  `src/security.py`, bot modelima; identitet = `bot_id` UNIQUE (bot_models.py:47).
- Zašto N/A: identitet bota = `bot_id` (ne hash sadržaja); token = sekret koji se
  rotira in-place (GR-9 postupak + `created_at/updated_at` audit trag iz
  TimestampMixin-a); poslovni config u child šemi = runtime podaci, ne artikal sa verzijom.
- Domen u kom je dimenzija 9 relevantna (golden-set versioning) ima sopstveni spec.

**GR-4 (nalaz #4) — Opseg `load_config` DB-first [odluka vlasnika: (i)]:**
- DB-first VAŽI SAMO za `load_config(<bot_id>)`; infra `load_config("config")`
  (22 call-site u `src/`) ostaje read-only fajl, nepromijenjen.
- Implementacija: nova funkcija (`load_bot_config_from_db`) ili `source=` parametar;
  infra pozivi se ne diraju.
- U opsegu su i runtime bot call-site-ovi (6): `handlers.py:146`, `client_views.py:17,107`,
  `guidance_owner.py:101,154,175` — cache strategija = odluka u planu (lokalni DB upiti
  su jeftini; alternativa: cache + invalidacija pri config-upisu).
- `"config"` fallback default u tim 6 poziva → PRETVARA U GLASAN ERROR (DGR-49 lekcija).

## 5. Approaches (razmotreno; vlasnik izabrao C)

| | A) Minimalno (samo token) | B) Pun DB-first odjednom | **C) Fazno (izabrano)** |
|---|---|---|---|
| Opseg | token u DB, toml fallback | sve odjednom | F1 token → F2 poslovni config → F3 infra+fallback removal |
| Diff/rizik | ~6–8 fajlova, nizak | velik, visok | F1 nizak; F2 srednji; F3 nizak |
| Krajeње stanje | mešovito | čisto odmah | čisto, bezbednom putanjom |

**Zašto C**: vlasnik traži krajnje stanje "sve u bazu", ali incident 21–22.12. pokazuje
da je sistem osetljiv na prekid — fazno daje tačke vraćanja i nula prekida za
postojeći bot.

## 6. Ciljana arhitektura

```
.env (MAŠINA, root tajne, jedini fajl sa tajnama):
  DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME, BOT_MASTER_KEY, GODFATHER_BOT_TOKEN

DB (single source of truth za sve per-bot):
  <father_schema>.bot_registry  ← TOKEN (AES-GCM) + owner + template + father_id  [A1/A2]
  <child_schema>.*              ← poslovni config (owners/services/schedules/locations) [A8]
  godfather.father_registry     ← routing (father_id → schema_name, port) + status
  godfather.system_reports etc. ← nepromenjeno

config/config.toml  ← STATIČNA infra konfig (read-only, ručno)  [A7]
templates/*.toml    ← kod (defaulti), read-only                 [NG3]
config/<bot_id>.toml ← UKIDA SE (F2); u F1 samo token polje postaje prazno
```

**Start child bota (cilj, F2+):**
```
python3 -m src.bot.child.main <bot_id>        (= console script `child-bot`, pyproject.toml:41)
  → env DB kredencijali → DB konekcija
  → token: <father>.bot_registry po bot_id (fallback: env BOT_TOKEN_ENCRYPTED/BOT_TOKEN,
    pa — samo u F1/F2 prozoru — toml uz WARNING) → decrypt (BOT_MASTER_KEY)
  → poslovni config: child šema (F2); do tada toml (fallback)
  → onboarding sync, register_with_father, health :81XX, polling
```

**Kreiranje (cilj, G3):**
```
Web UI (create_bot.html) ili REST (POST /api/bot, X-API-Key) ili thin client (create_bot.py)
  → bot_publisher.create_bot:
      pick_father/spawn_father → getMe validacija → INSERT <father>.bot_registry (token)
      → publish_profile (child šema) → [F2: BEZ create_config/toml] → hint za start
```

## 7. Faze (opseg, fajlovi, testovi, DoD, rollback)

### F1 — Token u DB (procena: 6–8 fajlova, 1–2 dana)
- `src/services/bot_publisher.py::create_bot` — NE upisuje token u toml (toml ostaje
  samo za poslovni config do F2; `token_encrypted` polje se ne piše ili se piše "")
- `src/bot/child/startup.py` (i/ili `src/config/__init__.py`) — rezolucija tokena:
  env override → **DB** (`father.bot_registry`, routing preko `godfather.father_registry`)
  → fallback toml (WARNING "token iz fajla — ukloniti u F3") → decrypt
- `scripts/update_bot_token.py` — piše u DB (direktno ili preko father `/api/register`);
  toml dotakne samo ako još postoji (transition)
- `scripts/create_bot.py` — child mod = tanki client (`POST /api/bot` na godfather,
  API key iz env); `--father/--godfather` modovi oznaka deprecacije (F3)
- Migracioni script (jednokratno): za svaki postojeci `<bot_id>.toml` sa tokenom —
  verifikuj DB red, pa obriši `token_encrypted` iz toml-a
- Testovi (postgres varijanta): rezolucija tokena (DB/toml/env prioritet), create_bot
  bez tokena u toml-u, update_bot_token → DB, fallback WARNING
- **DoD**: test bot kreiran preko REST → startuje BEZ tokena u toml-u; monitor i
  mesečni izveštaji rade; coverage ≥90 na izmenjenim fajlovima; review pre merge-a
- **Rollback**: `git revert` + DB nepromenjena (nove migracije nema)

### F2 — Poslovni config iz DB, ukidanje `<bot_id>.toml` (procena: 10–15 fajlova, 2–4 dana)
- `load_config`/startup: Config assembly iz child šeme (owners/services/schedules/
  locations) umesto toml-a; toml fallback uz WARNING (isto 1 ciklus)
- Opseg (GR-4): DB-first samo za `load_config(<bot_id>)`; infra `"config"` putanja
  (22 call-site) nepromijenjena; 6 runtime handlerskih poziva U opsegu; `"config"`
  fallback → glasan error
- `bot_publisher.create_bot` — prestaje da zove `create_config` (nema toml-a)
- `onboarding.sync_config_to_db` — prestaje da sync-uje iz toml-a (DB je izvor)
- Migracija: za `frizer-e276ed25` verifikuj da child šema ima sve (onboarding je već
  sync-ovao 21–22.12) → obriši toml
- Testovi: start bez toml-a; onboarding DONE; booking flow nepromenjen (regresija)
- **Rollback**: `git revert`; toml se može regenerisati iz DB (publish_profile path)

### F3 — Infra zapisi + uklanjanje fallbacka (procena: ~5 fajlova, 1 dan)
- Ukini `_update_main_config_father/_update_main_config_godfather` (api_url/port →
  DB `godfather.father_registry`; child dobija father_url iz DB pri registraciji)
- Godfather TG token → `.env` `GODFATHER_BOT_TOKEN` (override već podržan);
  ukloni `[godfather] token_encrypted` iz config.toml-a — **GR-6 procedura**
  (invariant "verify pre remove"; re-issue preko @BotFather = vlasnikova akcija)
- `create_bot.py --father/--godfather` modovi → deprecirani (usmerenje na Web UI
  `create_father.html` / REST)
- **Ukloni toml fallback iz startup-a** (A3: nakon 1 ciklusa) + obriši `token_encrypted`
  iz svih preostalih toml-ova
- Ažuriraj ecc pravila (arhiva): SECURITY.md "env ili config.toml" → "env ili DB"
- Proširi `check_house_rules.sh`: `.tgz`/`.sql.gz` nikad track-ovani (GR-2); runbook: osetljivi backup-i
- Runbook: ručno ažuriranje `[father] api_url` pri promjeni topologije (GR-3 statično rješenje)
- `.env.example` sinhronizacija (GR-8): GODFATHER_BOT_TOKEN + DB_HOST + default komentar; BOT_TOKEN legacy napomena
- `update_bot_token.py --restart`: detekcija "nema systemd-a" → ispiši ručni postupak (GR-9); runbook: token rotacija (GR-9, §9)
- Cleanup mrtvog koda (GR-10): ukloni `create_father_config`/`create_godfather_config`
  iz `create_bot.py` (skripta = čisti REST thin client); runbook: "father NEMA TG token"
- **Rollback**: `git revert`; fallback se može vratiti jednim commit-om

### F4 — Rescue arhivskog rada (follow-up, POSLE svih faza — zahtev vlasnika 22.12)
- Git grana `rescue/archive-2026-12` u kanonskom klonu: 21 necomitovan fajl +
  stash patch-evi (6) + nepushovane grane (feat/bot-registry-fix, mf-ticket-*,
  main-flow/*) iz ARCHIVE `.git` (`git format-patch`/`bundle`)
- Source: `/home/dju/ai-workspace/development/moj_bot_sistem_ARCHIVE_2026-12-21`
  + `/home/dju/backups/moj_bot_sistem_old_2026-12-21.tar.gz`
- **Rollback**: brisanje grane (nikad ne merge u main bez revizije)

### Test impact i gate-ovi (GR-5 — odobrio vlasnik, 22.12.2026)

Izmjereno stanje (tests/, samo .py): 404 fajla ukupno; 81 (~20%) dirа izmijenjene
interfejse (41 `token_encrypted`, 42 `load_config`, 0 direktan `create_config`).

Anchor testovi (imenovano):
- `tests/unit/test_config.py`: l38 `test_token_property_requires_env`, l78
  `test_uses_env_token_over_file` (F6-10 obrazac → proširiti na DB-prioritet),
  l121 `test_godfather_env_token_over_file`, l138 `test_godfather_token_from_toml_when_no_env`,
  l154 `test_godfather_token_defaults_empty`, l228 `test_godfather_api_key_from_env`
- `tests/postgres/test_create_bot_postgres.py::test_create_bot_upisuje_prave_booleane` (l26)
  — postgres varijanta create_bot testova POSTOJI → F1/F2 je proširuje
- Ostali relevantni: test_registry_client, test_crews_father_monitor,
  test_publisher_orchestration, test_father_publisher_routes, test_godfather_web_ui,
  test_godfather_telegram, test_bot_publisher, test_registry_client_url

Zahtjevi po fazi:
- Novi testovi poimenično u implementacionom planu (writing-plans); kompletni verify-ovani
  spisak pogođenih fajlova = korak plana (pokretanje suite-a, ne nagađanje)
- **Baseline-first gate**: suite baseline snimiti PRIJE F1 (TEST_PLAN: ~600 SQLite fix-ova);
  gate po fazi = "bez NOVih fix-ova u odnosu na baseline" + coverage ≥90 na izmijenjenim fajlovima
- DB-vezani testovi u `tests/postgres` varijanti (TEST_DATABASE_URL, marker `postgres`)

## 8. Migracija postojećih botova

| Bot | Token u DB | Child šema | Akcija |
|---|---|---|---|
| `frizer-e276ed25` | ✅ `father.bot_registry` (upsert na startu 22.12, validan @Moj_frizer_bot token) | ✅ (27 appointmends, onboarding sync-ovan) | F1: verifikacija + token iz toml-a; F2: toml ceso |
| per-bot `bot_registry` redovi (npr. `frizer_e276ed25.bot_registry`, nepoznat pisac) | — | — | **NE koristiti**; označiti deprekovanijem; ne brisati bez revizije |

## 9. Bezbednost

- AES-256-GCM (`src/security.py`) — isti mehanizam i isti ključ kao za fajlove; nema
  novog key management-a; rotacija master ključa = van opsega ( postojeći problem).
- Manje kopija tokena = manja površina napada; **DB dump-ovi sadrže šifrovane tokene**
  → `backups/` je gitignore-ovan, rotacija 14 dana; DR plan: dump-ovi = osetljivi
  (GR-2: `config.tgz` nosi i `.env` u plaintext-u — chmod 700 izvedeno 22.12, videti amandmane).
- TG wizard prima token u chat-u (plaintext u Telegramu) — postojeći rizik; ublažavanje:
  wizard ostaje bonus, primarni Web/REST; opcioni follow-up: poruka upozorenja u wizard-u.
- REST auth: `X-API-Key` = `BOT_MASTER_KEY` (localhost); Web UI auth mehanizam
  verifikovati u implementaciji (session/key).
- bandit + secrets grep (`scripts/check_house_rules.sh`) deo DoD svake faze.

### Token rotacija (DB doba) — GR-9 (owner: (i))
1. @BotFather: revoke starog + izdaj novi (stari = kompromitovan).
2. DB update: `update_bot_token.py <bot_id> <novi_token>` (F1: DB upis) ili godfather REST.
3. **Restart bota** — DB update NE putuje u živi bot (token živi u RAM-u): ručni
   postupak iz ROLLBACK doc (nema systemd-a); `update_bot_token.py --restart` mora
   detektovati odsustvo systemd-a i ispisati postupak (systemctl grana je ovde mrtva).
4. Verifikacija: getMe (novi token) + log "Application started" + health :81XX/:800X.
5. Detekcija: monitor/silent-check mora flag-ovati Unauthorized/crash-ovane botove
   (child error_handler → father signal) — inače se 21–22.12 scenario ponavlja.
Napomena: plan.md pogl. 7 DR već sadrži restart korak ("Token procuri") — GR-9 to
prenosi u DB eru + dodaje detekciju.

## 10. Rizici

| Rizik | Mitigacija |
|---|---|
| Bootstrap redosled (token rezolucija pre DB konekcije) | Dizajn: rezolucija TEK nakon DB; start secvence testirati |
| Father down pri startu bota | Bot ionako traži DB; fallback toml pokriva (F1/F2 prozor); dokumentovati u runbook |
| Schema drift (DGR-12 lekcija) | Bez `SELECT *`; eksplicitne kolone; index na `father_id`opcion (alembic, reverzibilan) |
| Više father-a u budućnosti | Routing već projektovan (A2); test sa 2 father-a u F2 integracionim |
| 600 SQLite test fix-ova (TEST_PLAN) | Novi testovi u `tests/postgres` (TEST_DATABASE_URL); SQLite fallback za rezoluciju testirati odvojeno |
| Prekid postojećeg bota | G4: svaka faza ima rollback; migracija tek posle verifikacije DB redova |

## 11. Otvorena pitanja

Sva ključna pitanja rešena odlukama vlasnika 22.12. (zaglavlje). Ostaje:
- Da li `config.toml [database]` defaulti ostaju ili DB config prelazi isključivo u
  `.env`? (Predlog: ostaju kao statički defaulti — manji diff; `.env` ima prednost.)
- Tačan datum "uklanjanja fallbacka" (F3): po završetku F2 + 1 nedelja stabilnog rada?
  (Predlog vlasniku.)

## 12. Definition of Done (globalno)

- Svi testovi zeleni (postgres varijanta za dotaknute putanje), coverage ≥ 90%
- bandit + check_house_rules čisti; review pre merge-a (code-review skill)
- `frizer-e276ed25` radi bez prekida tokom i posle svake faze (health :8100 ok)
- E2E: test-bot preko REST → start bez toml tokena → Web UI kreiranje → monitor/
  mesečni izveštaji → DR rotacija tokena preko DB (novi tok, plan.md pogl. 7 A9)
- Dokumentacija: ROLLBACK/runbook ažurirani; ecc pravila (arhiva) usklađena sa A6
- F4 rescue izveden i zabeležen (grana `rescue/archive-2026-12`)

## 13. ADR (sažetak)

**ADR-TDB-1**: Tokeni i per-bot config žive u PostgreSQL-u (BotRegistry + child šeme),
`.env` nosi samo root tajne (master ključ, DB kredencijali, godfather TG token),
`config.toml` je read-only infra konfig, `config/<bot_id>.toml` se ukida.
**Posledice**: jedan izvor istine; fallback 1 ciklus pa ukidanje; manje kopija secreta;
DB dump-ovi postaju osetljivi artefakti; kreiranje jedino preko godfather-a (Web+REST),
script = client. Odbacene alternative: A (minimalno, mešovito krajenje stanje),
B (big-bang, visok rizik prekida).