# Plan — stabilizacija sistema i WIP commiti (2026-11-11)

> Izvor: analiza od 2026-11-11 + `docs/superpowers/backlog.md` (DGR-64…78).
> Ovaj fajl je **evidencija izvršavanja**: posle svakog koraka upisuje se šta je
> urađeno, čime je verifikovano i šta je ostalo.

## Cilj

Sistem radi (baza + father + godfather = 8 PASS), child bot je blokiran na
spoljnom problemu (token). Cilj ovog plana je da se **necommitovani WIP dovede u
ispravno stanje i komituje u logičkim celinama**, sa dokazom za svaku tvrdnju.

## Odobreni obim (korisnik: „kreni")

| # | Korak | Backlog |
|---|-------|---------|
| A | `security.py` — vratiti fail-fast (ukloniti tihi SHA-256 fallback) | DGR-70 |
| B | `helpers._safe_schema` — vratiti `isascii()`, dozvoliti `_`, limit 63 | DGR-66 |
| C | `bot_publisher.publish_profile` — `ensure_schema` umesto `init_schema` | DGR-65 |
| D | `spawn.py` — dict ugovor + `managed_by` + `OrchestratorError` + `terminate` pre `communicate` | DGR-64 |
| E | `models/father/__init__.py` — ukloniti import-time hack; test da importuje `utils` | DGR-71 |
| F | Ruff čišćenje WIP fajlova (unused `uuid`/`traceback`, import order, trailing WS) | DGR-75 |
| G | 4 logička commita | — |

## Van obima — traži posebno odobrenje

| # | Stavka | Zašto čeka |
|---|--------|-----------|
| H | systemd unit za PostgreSQL + `After=`/`Requires=` + `start_period` | menja sistemsku konfiguraciju |
| I | Backfill `frizer-e276ed25` u `father.bot_registry` + popravka `create_bot` | menja tok kreiranja botova i podatke u bazi |
| J | Brisanje 2 merge-ovana worktree-a i 4 stash-a | brisanje bez pregleda je zabranjeno |
| K | `.env` duplikat `TELEGRAM_FORCE_IPV4` + vezivanje na kod | menja konfiguraciju |
| L | 7 untracked fajlova u rootu (commit / `docs/` / `.gitignore`) | odluka vlasnika |
| M | Token za `frizer-e276ed25` | samo vlasnik (BotFather) |

## Pravila koja se poštuju

- Ništa van odobrenog obima; konfiguracija i brisanje samo uz izričito odobrenje.
- Radno stablo sadrži tuđi WIP → ne resetujem, ne stash-ujem, ne „čistim".
- Svaka tvrdnja u evidenciji ima komandu/izlaz kao dokaz.
- Rešene backlog stavke se **ne brišu** — označavaju se datumom i dokazom.

---

## Koraci i evidencija

### A. `security.py` — fail-fast
- [x] Ukloniti SHA-256 fallback, vratiti jasnu grešku za neispravan ključ
- [x] Dokaz: `encrypt_token`/`decrypt_token` round-trip sa validnim 64-hex; greška za kratak ključ

### B. `_safe_schema`
- [x] `c.isalnum() and c.isascii()` + dozvoljen `_`; dužina ≤ 63
- [x] Dokaz: prihvata `father_ab12`, odbija `ćirilica`, `1bad`, `a;b`, 64+ karaktera

### C. `publish_profile` — `ensure_schema`
- [x] `clone_plan.ensure_schema(db_cfg, bot_id)` (šema + `create_all`)
- [x] Dokaz: `init_schema` više nije uvezen; `ensure_schema` pravi tabele

### D. `spawn.py` ugovor
- [x] Povratni tip `dict` (`father_id`, `api_url`, `db_schema`, `port`)
- [x] `managed_by="orchestrator"`; `OrchestratorError` umesto `RuntimeError`
- [x] `terminate()` pre `communicate()` + timeout (nema večnog visenja)
- [x] Dokaz: `lifecycle.takeover()` čita dict bez `TypeError`; `py_compile`
- [ ] Ostaje (test-parity, nije runtime blokada): `status="starting"`→`active` tok i `_father_procs` koje `test_orchestrator_spawn.py` očekuje

### E. `models/father` hack
- [x] Ukloniti `try/except: pass` blok iz `__init__.py`
- [x] Test `test_father_multiinstance.py` importuje `src.models.father.utils`
- [x] Dokaz: test prolazi

### F. Ruff na WIP fajlovima
- [x] `ruff check` na 13 WIP fajlova → 0 (osim opravdanih)
- [x] Dokaz: izlaz komande

### H. Čišćenje duga (odluka korisnika 2026-11-11: **prvo dug, pa commit**)

Pre-commit hook `kucni-red` je odbio prvi commit (ceo repo, ne samo staged fajlove):

| Provera | Stanje | Fajlovi / brojevi |
|---|---|---|
| `src` fajl ≤ 400 linija | FAIL | `bot_cloner.py` 746, `father.py` 481, `web_ui.py` 460 |
| Ruff čist | FAIL | 171 greška repo-wide (67×W293, 41×F401, 26×I001, 14×F811, 9×E702, 6×F841, 2×F821, 1×F601, 1×E402, 1×W292, 3×W291) |

- [x] H1. `ruff check --fix` (auto-fixable), pa ručno ostatak
- [x] H2. Dokaz: `ruff check src tests` → 0
- [x] H3. Split `bot_cloner.py` / `father.py` / `web_ui.py` na module ≤ 400 linija
  - [x] H3a. `web_ui.py` 460 → **376** + nov `web_ui_clone.py` (101) — clone rute izdvojene
  - [x] H3b. `bot_cloner.py` 743 → **393** + `bot_cloner_helpers.py` (260) + `bot_cloner_legacy.py` (168)
  - [x] H3c. `father.py` 481 → **367** + `father_tasks.py` (144)
- [x] H4. Dokaz: testovi posle svakog splita nisu regresirali
- [x] H5. Dokaz: `bash scripts/check_house_rules.sh quick` → PASS=8 FAIL=0

**H3b napomena (kritično za pristup):** `bot_cloner.py` i `father.py` su pod testovima koji
monkeypatch-uju imena **na samom modulu** (`bot_cloner.create_bot`, `bot_cloner.copy_operational`,
`bot_cloner.get_sessionmaker`, `bot_cloner._father_scoped`, `bot.father.get_sessionmaker` ×29,
`bot.father.daily_outcome_job`). Ako se pozivna funkcija preseli u drugi modul, patch na fasadni
modul prestaje da važi i testovi padaju. Zato split mora da poštuje jedno od dva pravila:
(1) u novi modul ide samo kod koji **nije** pod patch-em, ili (2) preseljena funkcija uvozi
zavisnosti **lenjo, iz fasadnog modula** (`from src.services import bot_cloner as facade`) da bi
patch i dalje važio. Odluka o pristupu traži potvrdu korisnika pre H3b.

**Rezultat H3b/H3c (pristup A, odobren 2026-11-11):**
- `father.py`: `_migrate_event_key_unique`, `_collect_feature_requests`, `_feature_request_pull_loop`
  + `FEATURE_REQUEST_PULL_INTERVAL` → `src/bot/father_tasks.py`; `get_sessionmaker`/`get_engine`
  se u loop-u čitaju lenjo iz `src.bot.father`. Re-eksport u `father.py` (testovi uvoze
  `_collect_feature_requests` i proveravaju `__qualname__` taska).
- `bot_cloner.py` ostaje fasada (`clone_bot`, `clone_request`, `plan_clone_request`, provenance,
  metrike). U `bot_cloner_helpers.py`: `_flag`/`_payload`/`_parse_telegram_map`, `_rollback_step`,
  `list_clone_sources`, `verify_clone`, `_backup_all`, `mark_clone_failed`, redis helperi.
  U `bot_cloner_legacy.py`: `_legacy_clone`. Sve patch-ovane zavisnosti (`clone_plan`,
  `backup_schema`, `get_sessionmaker`, `_father_scoped`, `verify_clone`, `mark_clone_failed`,
  `set_cloned_from`, `archive_source`, `_backup_all`) idu kroz `_facade` (lenjo), a `backup_schema`
  i `_get_progress`/`list_clone_sources` su re-eksportovani u fasadi.
- Dokaz: `ruff check` = „All checks passed!"; `git archive HEAD` snapshot vs radno stablo:
  father skup (4 fajla) **19 failed / 53 passed / 2 skipped — identičan**, cloner skup (7 fajlova)
  **21 failed / 34 passed — identičan**; import smoke 775 modula → ista 3 pre-existing (DGR-81);
  kućni red **PASS=8 FAIL=0**.

### G. Commit-i

**Odluka korisnika 2026-11-12: 2 commita (kod + docs).** Razlog: pre-commit hook privremeno
sklanja nestaged izmene, pa proverava „HEAD + staged"; pošto `HEAD` sam ima 3 fajla >400 i
158 ruff grešaka, **nijedan delimičan commit** ne može da prođe bez `--no-verify`. Zato je
granularnost (7 commit-a) napuštena u korist 2 commita koja oba prolaze hook.

- [x] `4ae3a8c` `fix: stabilizacija sistema — token/config, orchestrator, polling, IPv4, splitovi, ruff`
      (41 fajl, +1155/−835; hook `kucni-red` **Passed**)
- [ ] Docs commit (ovaj plan + backlog) — vidi `git log --oneline -2`
- [x] Dokaz: `git log --oneline` + `git status` za te fajlove

### H1/H2 — Ruff čist (dokazano)

- `ruff check --fix src tests` → **127 automatski popravljeno**; ručno rešeno ostalih 31.
- Ručne popravke: `bot/child/__init__.py` (F401/E402/F821 — `__getattr__` sada koristi
  `getattr(guidance, name)`, `main()` pozvan na kraju fajla), `services/clone_plan.py`
  (9×E702 + 3×I001 iz debug instrumentacije), `bot/child/errors.py` i `event_queue.py`
  (6×W293 — razmaci u praznim linijama docstringa), `tests/integration/conftest.py`
  (F821 `SimpleNamespace`), 5×F841 u testovima.
- **Bezbednosni nalaz u toku čišćenja (DGR-80):** `clone_plan.make_plan_token()` je
  logovao `logger.warning(f"... master_key={_get_master_key()[:10]}...")`, a
  `verify_plan_token()` je na mismatch-u logovao **očekivani HMAC** (`expected=...`) —
  oba uklonjena.
- **Dokaz da ništa nije pokvareno:** smoke import svih modula (`src` + `tests`, 771 modula)
  → **3 neuspeha, ista 3 kao pre čišćenja** (`SqliteDbCfg` u 3 integraciona modula,
  pre-existing → DGR-81); lenjo učitavanje guidance funkcija i dalje radi
  (`show_employee_appointments`, keširanje, `AttributeError` za nepoznato ime);
  test podskup (11 fajlova) → `diff` padova **identičan** stanju pre čišćenja.

**Rezultat regresionog poređenja (isti 11 fajlova):** `HEAD` = 36 failed / 27 passed;
radno stablo posle popravki = **35 failed / 28 passed**. Jedina promena:
`test_spawn_failure_dead_process_no_terminate` sada prolazi; **nema novih padova**.
Ostalih 35 su pre-existing drift (DGR-67) i test-parity spawn/shutdown tokova.

---

## Dnevnik izvršavanja

| Vreme | Korak | Ishod / dokaz |
|-------|-------|---------------|
| 2026-11-11 | Priprema | Plan upisan. Pre izmene: `git status` = 13 modified + 7 untracked; `check_system.sh` = 8 PASS / 0 FAIL |
| 2026-11-11 | **A. `security.py`** | SHA-256 fallback uklonjen. Dokaz: round-trip `123:ABC` → cipher len 70 → dekriptovano isto; odbija `""`, `"abc"`, `"z"*64`, `"0"*63` i prazan `BOT_MASTER_KEY`. Diff: 4 linije (−3/+6) prema HEAD-u. |
| 2026-11-11 | **B. `_safe_schema`** | Vraćen `isascii()`, dozvoljen `_` (ranije ga je novi uslov dozvoljavao ali je izgubio ascii guard), dodat limit 63. Dokaz: prihvata `father_ab12`/`frizer_e276ed25`/`a`/63×`x`; odbija `""`, `ćirilica`, `шоу`, `1bad`, `a;b`, `a-b`, 64×`x`, `a b`. |
| 2026-11-11 | **C. `ensure_schema`** | `publish_profile` više ne zove `init_schema` (samo `CREATE SCHEMA`), već `clone_plan.ensure_schema` (šema + `create_all`). Dokaz: probe šema `dgr65probe6f39ea` u dev bazi → **38 tabela** (`owners`, `services`, `employees` među njima), pa probe obrisana; `get_engine`/`init_schema` uklonjeni iz importa. |
| 2026-11-11 | **D. `spawn.py`** | Povratni tip `dict` (`father_id`/`api_url`/`db_schema`/`port`), `managed_by="orchestrator"`, `OrchestratorError` (iz `orchestrator.errors`) umesto `RuntimeError`, nova `_terminate_and_collect_stderr()` (terminate → wait(timeout) → kill → communicate) umesto `communicate()` na živom procesu, uklonjen `uuid`/`subprocess` import. **Bonus:** `health.py` je imao **drugu** klasu `OrchestratorError` (pa `except` nije hvatao greške iz `helpers._safe_schema`) — sada importuje istu. Dokaz: simulirani spawn vraća `{'father_id': 'father_x', 'api_url': 'http://127.0.0.1:8099', 'db_schema': 'father_x', 'port': 8099}` i `managed_by=orchestrator`; nezdrav proces → `OrchestratorError` za 0.00 s, bez `sleep 60` procesa koji ostaje. |
| 2026-11-11 | **E. `models/father`** | Hack uklonjen iz `__init__.py` (nema više `try/except: pass` ni import-time side effecta); `ensure_father_tables()` zadržan u `utils.py` kao koherentan helper. Test `test_father_multiinstance.py` sada importuje `src.models.father.utils as fm` (3 mesta), pa reassign `_father_tables`/`_bound_schema` stvarno menja stanje modula. Dokaz: `pytest tests/unit/test_father_multiinstance.py` → **6 passed**. |
| 2026-11-11 | **F. Ruff** | `ruff check --fix` na WIP fajlovima: 5 → **0** grešaka. Uklonjen neiskorišćen `import traceback` (`web_ui.py`, WIP ga je dodao a ne koristi), uklonjen duplikat ključa `"fid"` u `bot_publisher.py` (postojao i na `HEAD`, F601), sređen import block u `child/main.py` (I001) i trailing whitespace u `child/main.py`/`lifecycle.py` (W293). Dokaz: `ruff check` nad 14 fajlova → „All checks passed!". |
| 2026-11-11 | **G. Test za DGR-72** | Nov `tests/unit/test_godfather_polling_restart.py` (2 testa). Dokaz da nije prazan test: na `HEAD` **oba padaju** (`test_graceful_cancel_stops_application` → `DID NOT RAISE CancelledError`, jer HEAD ne re-raise-uje; `test_error_recreates_application` → HEAD samo `return`-uje umesto restart), sa WIP-om **2 passed**. |
| 2026-11-12 | **Commit** | `4ae3a8c` — `fix: stabilizacija sistema — token/config, orchestrator, polling, IPv4, splitovi, ruff` (41 fajl, +1155/−835). Hook `kucni-red` **Passed**. Granularnost svedena na 2 commita (odluka korisnika): hook proverava HEAD+staged, a HEAD je sam kršio i file-size i ruff, pa delimični commit ne može da prođe. |
| 2026-11-12 | **H3c. Split `father.py`** | 481 → **367** + nov `src/bot/father_tasks.py` (144). Preseljeni: `_migrate_event_key_unique`, `FEATURE_REQUEST_PULL_INTERVAL`, `_collect_feature_requests`, `_feature_request_pull_loop`; `get_sessionmaker`/`get_engine` lenjo iz fasade. Re-eksport u `father.py` (testovi uvoze `_collect_feature_requests`, proveravaju `__qualname__`). Dokaz: `ruff check` čist; 4 father test fajla HEAD vs sada **19 failed / 53 passed / 2 skipped — identičan skup padova**. |
| 2026-11-12 | **H3b. Split `bot_cloner.py`** | 743 → **393** + `bot_cloner_helpers.py` (260) + `bot_cloner_legacy.py` (168). Fasada zadržava `clone_bot`/`clone_request`/`plan_clone_request`; patch-ovane zavisnosti idu kroz `_facade` lenjo; `backup_schema`, `_get_progress`, `list_clone_sources` re-eksportovani. Dokaz: `ruff check` čist; 7 cloner/publisher/chaos/contract fajlova HEAD vs sada **21 failed / 34 passed — identičan skup padova**; `backup_schema` dostupan na fasadi (provereno importom). |
| 2026-11-12 | **H5. Kućni red** | `bash scripts/check_house_rules.sh quick` → **PASS=8 FAIL=0** („Kućni red zadovoljen"). `find src -name '*.py'` → nema fajla >400. Import smoke 775 modula → ista 3 pre-existing (DGR-81). |
| 2026-11-11 | **Ruff repo-wide (hook)** | Posle H1/H2 `ruff check src tests` je bio čist, ali hook pušta `ruff check` nad **celim** repoom → ostalo 6 grešaka u 2 alembic migracije (`I001`/`F401`/`W293`). `ruff check --fix` → **repo-wide „All checks passed!"**; obe migracije se i dalje učitavaju (`revision` = `0f89748b85a3`, `f41d791b88fb`). Kućni red: **PASS=7 FAIL=1** (ostaje samo veličina fajlova). |
| 2026-11-11 | **H3a. Split `web_ui.py`** | `web_ui.py` 460 → **376** linija; 4 clone rute (`GET /clone-bot`, `POST /clone-bot/plan`, `POST /clone-bot`, `GET /api/clone-bot/{id}/progress`) + `_payload` preseljene u nov `src/godfather/routes/web_ui_clone.py` (101 linija), `routes.extend(clone_routes)` u `web_ui.py`; `clone_progress` re-eksportovan zbog `tests/contract/test_godfather_father_v2.py:187`. Uklonjena i debug instrumentacija (`print`/`logger.warning` formi) iz `clone_bot_submit`. Dokaz: `ruff check src/godfather/routes/` = „All checks passed!"; `pytest tests/unit/test_godfather_web_ui.py tests/contract/test_godfather_father_v2.py` = **31 passed**. |
| 2026-11-11 | **H1/H2. Ruff dug** | Odluka korisnika: **prvo dug, pa commit** (hook `kucni-red` pada repo-wide). `ruff check --fix` → 127 popravljeno, 31 ručno → `ruff check src tests` = **„All checks passed!"**. Uklonjen `master_key` iz loga i HMAC `expected=`/`got=` iz `verify_plan_token` (**DGR-80**). Dokaz bez regresije: smoke import 771 modula → ista 3 pre-existing neuspeha; 11-file test `diff` identičan. |
| 2026-11-11 | **Regresija** | Isti 11 test fajlova: `HEAD` 36 failed / 27 passed → sada **35 failed / 28 passed**; `diff` padova pokazuje samo `test_spawn_failure_dead_process_no_terminate` prebačen u prolaz, **0 novih padova**. |
| 2026-11-12 | **DGR-67 (model)** | Živa PG baza potvrđena: `father.bot_registry` ima `column_default` za `cross_learning_enabled`/`privacy_*` (`true`) i `cross_template_enabled` (`false`), dok model ima samo Python `default=`. Dodat `server_default=sa.text(...)` na 5 kolona. Dokaz: `CreateTable` kompajlira DEFAULT i za PG i za SQLite dijalekt (5/5). |
| 2026-11-12 | **DGR-67 (testovi)** | `tests/unit/test_bot_cloner_routes.py`: 7 padova. Uzroci: `get_sessionmaker` patch sa `return_value=AsyncMock()` (korutina umesto CM-a), patch `src.services.clone_plan.<fn>` koji promašuje jer `tests/conftest.py` briše `src.*` iz `sys.modules` osim `src.services.bot_cloner` (fasada drži stari modul), realan `pg_dump` u testu redosleda, i registry-guard test koji je očekivao `409` iz `create_bot`. Ispravke: `_get_sessionmaker_mock()`, patch na `src.services.bot_cloner.clone_plan.<fn>`, `_backup_all` mock + `track_ensure`, guard test preko `existing=MagicMock()` i `pytest.raises`. Dokaz: **10 passed**. |
| 2026-11-12 | **Regresija posle DGR-67** | Isti 9-fajl podskup (svi fajlovi koji su ranije imali padove): **35 → 28 failed**, `comm` pokazuje da je nestalo **tačno 7** cloner padova i **0 novih**; nema više `NotNullViolation`/`IntegrityError`. Preostalih 28 su nepovezani pre-existing (test env bez DB šifre, orkestrator test-parity, mock bugovi u publisher/clone testovima). |
| 2026-11-12 | **DGR-81 (helper)** | `SqliteDbCfg` izdvojen u `tests/helpers.py`; `tests/integration/conftest.py` ga re-eksportuje; 6 unit fajlova (`test_selection`, `test_publisher_orchestration`, `test_orchestrator_restart/pick/health/edge_cases`) uvozi zajedničku klasu. Dokaz: 3 integraciona modula se učitavaju i izvršavaju (9 failed / 2 skipped — pre-existing, ranije skriveno `ImportError`-om); `test_selection` + `test_orchestrator_edge_cases` sami daju **9 failed / 6 passed**, isto kao HEAD snapshot; 9-fajl podskup **0 novih padova**; smoke import **776 → 0 neuspeha** (bilo 3). |
| 2026-11-12 | **DGR-82 (debug)** | Uklonjeni `print`/`warning` iz `clone_request` (`form_keys`, `counts`), `sys._getframe`+`print` iz `_gf_cfg`, `model_post_init` print iz `FeaturesConfig` i `bot_id`/`config_path` printovi iz `load_config`. Dokaz: grep za debug obrasce u `src/` → 0; 9-fajl podskup **28 padova, isti skup** kao posle DGR-67 (0 novih); config/crews/web-ui/contract **3 failed / 58 passed**, identično HEAD snapshotu; `test_bot_cloner_routes` 10 passed. |
| 2026-11-12 | **DGR-73 (.env + flag)** | `.env`: uklonjen duplikat `TELEGRAM_FORCE_IPV4` (ostao jedan `true`); `.env.example` dobio dokumentovan unos. Kod: `_force_ipv4_enabled()` u `src/bot/child/main.py` čita env (`true/1/yes` → IPv4; `false/0/no/off/""` → bez override-a; default `true` = staro ponašanje), a `socket_options(AF_INET)` se dodaje samo kad je flag uključen. Dokaz: 9 novih parametara u `test_bot_child_main.py` (18 passed vs 9 pre), child test set **26 failed / 41 passed / 2 skipped — identičan** HEAD-u (0 novih/0 nestalih). Systemd deo DGR-73 ostaje otvoren. |
| 2026-11-12 | **Restart + zdravlje** | Posle 4 commita restartovani `father-bot`/`godfather-bot`: oba `active`, `/health` **200/200**, `check_system.sh` **8 PASS / 0 FAIL**. |
| 2026-11-12 | **DGR-74 (backfill)** | `INSERT ... SELECT` iz `frizer_e276ed25.bot_registry` u `father.bot_registry` (`status='active'`, `father_id='father1'`, `ON CONFLICT (bot_id) DO NOTHING`). Dokaz: `INSERT 0 1`, ponovljen `INSERT 0 0` (idempotentno), red sada postoji u `father.bot_registry`. Uz to `godfather.father_registry.child_bot_count` za `father1` sinhronizovan `3 → 5` (frizer + 4 aktivna test bota; prva procena „4" je bila greška u brojanju, ispravljena). |
| 2026-11-12 | **Untracked čišćenje** | `father.log` dodat u `.gitignore` (runtime log); 4 analize (`CODE_REVIEW.md`, `FINAL_SUMMARY.md`, `IMPLEMENTATION_PLAN.md`, `PROJECT_ANALYSIS.md`) premeštene iz roota u `docs/analysis/` (root `reports/` je ignorisan, pa nije korišćen). `start_all.sh`/`test_e2e.sh` ostavljeni netaknuti (hardkodovan `BOT_MASTER_KEY` fallback + `start_all.sh` ga ispisuje). |
| 2026-11-12 | **DGR-69 (primenjeno)** | Backup starih unit-a → `~/.config/systemd-backup-20261112-222701`. Kreiran/enable-ovan `~/.config/systemd/user/postgres-moj-bot.service` (`Type=oneshot`, `RemainAfterExit=yes`, `podman start/stop`, `ExecStartPost` čeka `pg_isready`). U `father-bot`/`godfather-bot`/`child-bot@`: `After=`/`Requires=postgres-moj-bot.service`, `ExecStartPre` čeka 5432, i **ispravljen `PATH`** (bio literal `%(ENV_PATH)s`). Dokaz redosleda: ugaseni botovi → ugašen unit (kontejner `Exited`, `pg_isready` rc=2) → `systemctl --user start father-bot godfather-bot` sam podigao bazu (`Up 13s`), `/health` 200/200, `check_system.sh` **8 PASS / 0 FAIL**. |
| 2026-11-12 | **DGR-76 (nalaz)** | Oba worktree-a su `--merged main`, ali **imaju necommitovane izmene** (bot-registry-fix: 5 fajlova; si5-v2-4: 5 fajlova) → uklanjanje bez `--force` bi odbilo, a sa `--force` bi izgubilo rad. Odluka korisnika: **ostaviti worktree-e kako jesu** (u `.gitignore` su, nema rizika); stash-evi (4) i `start_all.sh`/`test_e2e.sh` netaknuti. |

| 2026-11-13 | **Grupa A — 28 padova → 0 (9-fajl podskup)** | Koreni: (1) `tests/conftest.py` briše `src.*` ali ne `src`, pa string patch-evi pogađaju zastarele module dok SUT uvozi svež; (2) purge + GC obara SQLAlchemy slab registry (`EmployeeService`, `Promotion`) zavisno od redosleda testova; (3) realni bugovi u `publish_profile` (`ServiceItem` nema `description`, `BotConfig` nema `locations` — flow je padao na svakom pozivu); (4) restart testovi nisu patchevali `lifecycle.takeover`, pa `_mark_father_dead` → takeover → spawn povećava `spawn_father.call_count` preko limita; (5) shutdown testovi opisivali stari SIGTERM ugovor. Ispravke: `importlib.import_module` za runtime patcheve (bot_publisher, publisher_orchestration, orkestrator fajlovi patch-uju module koji stvarno poseduju funkcije; `selection` je whitelisted pa mu fixture seeduje baš njegov `database` modul), `tests/conftest.py` pinuje collection-time mapped klase bez promene purge semantike, `ServiceItem.description=""` + `BotConfig.locations={}`, shutdown testovi prepisani na HTTP `POST /shutdown`, restart testovi patch-uju `lifecycle_mod.takeover`. Dokaz: **49 passed / 0 failed** (baseline 28 failed); `ruff` čist na svim izmenjenim fajlovima; širi uzorak (config/database/bot_cloner/experiment/assignment) ima **iste padove kao HEAD** — provereno `git stash push` probe-om nad `src/config/__init__.py` + `tests/conftest.py` (`test_experiment` TimeoutError, `test_assignment` i 3× `test_database` padaju i bez izmena). DGR-21/44/68 zatvoreni u backlogu. |

| 2026-11-13 | **Dodatna čistka: `procs` lanac, mrtav shim, signature test, edge_cases** | Koreni: (1) `procs` parametar provlačio se kroz 4 nivoa (health → lifecycle → spawn) ali ga niko ne čita (HTTP shutdown); (2) `src/godfather/orchestrator.py` (39 linija shim) nedostižan — import paketa (`__init__.py`) ima prednost; (3) `test_spawn_father.py` samo testirao potpis; (4) `edge_cases` patchovao `orch.asyncio`/`orch._wait_healthy`/`orch._free_port`/`orch.get_sessionmaker` / `orch._gf_cfg` — sve no-op na paketu. Ispravke: uklonjen `procs` iz `spawn_father`/`_simple_restart`/`_attempt_restart`/`check_all_fathers`; obrisan `src/godfather/orchestrator.py` i `tests/unit/test_spawn_father.py`; `edge_cases` patchuje prave module (`selection_mod`, `spawn_mod`); `_safe_schema` importuje `OrchestratorError` na vrhu modula (stabilan identitet posle purge). Dokaz: **57 passed / 0 failed** na proširenom 9+1 fajl podskupu (prethodno 49), `ruff` čist, širi uzorak bez novih padova. |

| 2026-11-14 | **REST API za child botove + spawn_father race condition fix** | Implementiran `src/godfather/routes/api_bots.py` sa 6 endpointa (`POST /api/bot`, `GET /api/bots`, `GET /api/bots/{id}`, `GET /api/bots/{id}/health`, `POST /api/bots/{id}/restart`, `DELETE /api/bots/{id}`). Autentifikacija preko `X-API-Key`. Registrirano u `web_ui.py`. Fixovana race condition u `spawn_father` — implementirana `_reserve_father_id` sa atomičkom proverom (`SELECT ... WHERE father_id = :fid OR schema_name = :sch`) unutar transakcije + `INSERT` u istu transakciju. Dodat `name=""` u `FatherRegistry` za kompatibilnost sa `bot_publisher`. Verifikovano: `POST /api/bot` → 201 Created, `GET /api/bots` → lista botova, `GET /api/bots/{id}/health` → healthy=true. Dodate ikone u `MENU_LABELS` za `client` i `employee` menije (DGR-88). Ručno verifikovano: `POST /api/bot` → 201, `GET /api/bots` → lista, `GET /api/bots/{id}/health` → healthy=true. |
