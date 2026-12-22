# Backlog — moj_bot_sistem

> Sve što je ostalo da se uradi, zabeleženo 2026-07-27.
> Prioriteti i redosled se definišu po potrebi.

## Otvorene stavke (stanje 2026-08-21)

| # | Stavka | Prioritet |
|---|--------|-----------|
| F6-8 | Father Bot orkestracija (kreiranje pri limitu, takeover) | Nizak | ✅ **Završeno 2026-09-26** (commits `5a9d096`, `acfbcf6`, `0083f5d`, `7742753`, `ac06b6f`, `231e64e`, `ec875ff`, `9670adc`, `aded590`, `e1c26c2`, `ac8e72d`, `d5da826`) | pick_father, spawn_father, health loop, takeover, restart policy (max 3/10min), health loop integration, SIGTERM cleanup, edge cases |
| F6-9 | Izvoz izveštaja kao fajl (CSV/download) umesto chat poruke | Nizak | ✅ Zatvoren 2026-08-22 |
| F6-10 | Siguran mehanizam za sekrete (token) van git-a — env/systemd | Srednji | ✅ Zatvoren 2026-08-22 |
| F5-8 | Onboarding — definisati DONE kriterijum + welcome flow | Nizak | ✅ **Završeno 2026-09-25** (commits `fe74f84`, `444ea0a`, `ca34c0f`) | Owner.onboarding_complete + migracija + wizard flag + config.toml sync + welcome flow + employee/client welcome + integracioni testovi |
| F5-10 | e2e/integration testovi (nastavak) | Srednji | ✅ Zatvoren 2026-08-23 |
| F5-10a | Integration Postgres varijanta (TEST_DATABASE_URL + CREATE SCHEMA, marker `postgres`) | Nizak | ✅ Zatvoren 2026-08-24 |
| F5-12 | Godfather Telegram token (config.toml — runtime, ne kod) | Srednji | ✅ Zatvoren 2026-08-22 |
| F5-11 | Monitoring: dnevni summary izveštaj, live dashboard (opciono) | Nizak | ✅ Zatvoren 2026-08-25 |
| F5-9 | `create_bot.py` father/godfather opcija (nizak) | Nizak | ✅ Zatvoren 2026-08-26 |
| F5-13 | Test suite stability (fix failures, warnings, lint, audit script rewrite) | Nizak | ✅ Zatvoren 2026-08-27
| B2 | Odluka vlasnika o Groq tier-u/modelu — **odložena 2026-08-22** (LLM ostaje `FATHER_AI_ENABLED=false`, heuristike pokrivaju; ponovo kad bude više botova) | Odluka |
| SI-1b | **Follow-up (SI-1 latent gap, otkriven u SI-2 gap-review):** `AiDecision.executed_at` se **nikad ne postavlja** u produkciji (`_record_applied`/`update_decision_status` ga ne diraju), a SI-1 `get_decisions_ready_for_measurement` traži `executed_at IS NOT NULL` → manualne aplikacije se ne bi merile. **Fix:** postaviti `executed_at=now` u `update_decision_status` (i/ili `_record_applied`) kad se predlog primeni. SI-2 već postavlja `executed_at` na auto-aplikacijama. | Srednji | ✅ **Završeno 2026-08-29** (commit `2419bed` + `b45aca3` + `af6c58d` + `d7b12d1` + `a4a065f`) |
| TECH-1 | **fallback.py > 400 linija (pre-existing)** — `src/father/routes/fallback.py` prelazi 400 linija (~410), prekršava house-rule. Stavka dodata 2026-08-29 prilikom SI-3 merge-a (+8 linija za proactive KB hook). **Fix:** refactor/split u manje module (npr. `fallback.py` + `selfimprove_hooks.py` + `question_counter.py`). | Srednji | ✅ **Završeno 2026-09-04** (grana `feat/tech1-fallback-split`, merge `ab7a947`) — `_run_detection` izdvojen u `src/father/selfimprove/hooks.py`; `fallback.py` 407→387 linija (<400); 66 fallback/povezanih testova zeleno + ruff čist na izmenjenim source fajlovima |



| TECH-2 | **Spec `2026-12-22-token-db-first-design.md`: 13 redova >200 karaktera** (header l5–7, mapping tabela A1–A10 l84–93), max 896 — design-gap-review dimenzija 10, nalaz #7 (evidentiran 22.12). **Fix:** reflow — mapping tabela → podsekcije po odluci, header → listići; jedan namjerni prolaz. | Nizak | Otvoreno | Vlasnikova odluka 22.12: backlog za kasnije (NE reflow sada); uraditi kad spec bude odobren/komitan. Mjerenje: `grep -cE '.{201,}' <spec>` |

## Faza: Self-Improving Bot System (Sledeća velika faza)

Cilj: Bots koji **upravljaju, analiziraju i se sami unapređuju** bez ručnog intervencije.

| # | Stavka | Prioritet | Status | Napomena |
|---|--------|-----------|--------|----------|
| SI-1 | **OutcomeTracker** — merenje efekta predloga (da li dodavanje usluge smanjuje pitanja) | Visok | ✅ **Završeno 2026-08-30** | Osnova za sve ostalo; trendiranje, drill-down, cost overview, A/B kontekst, dashboard UI + CSV izvoz |
| SI-2 | **Auto-approve** za validovane low-risk predloge (service, location, kb_answer) | Visok | ✅ **Završeno 2026-08-31** (spec: `docs/superpowers/specs/2026-08-28-si2-autoapprove-design.md`, kod u `src/father/selfimprove/autoapprove.py` + `proposals.py` + `detect.py`, testovi u `tests/unit/test_autoapprove.py`) | Kriterijumi: validacija prođe + daily cap (3/dan) + audit trail |
| SI-3 | **Proactive KB Enrichment** — pretvaranje ponavljajućih pitanja u KB unose | Srednji | ✅ **Završeno 2026-08-31 (minimalni fix)** — povezan `increment_question_counter` → `enqueue_proactive_kb` u fallback + e2e test. Proširenje scope-a → SI-3-v2. |
| SI-3-v2 | **Quality gates + confidence + human review queue** — validacija LLM odgovora, confidence scoring, human review queue za low-confidence, retry/dead-letter poboljšanja | Srednji | ✅ **Završeno 2026-09-24** (commits `74144ee`, `70acc4c`, `b859ec6`, `0be5cfc`, `2c749b1`) | Quality gates (4), multi-dim confidence + kalibracija, Dashboard tab (SSE), Telegram `/kb_review`, Retry/DLQ v2 |
| SI-4 | **Cross-Bot Pattern Mining** — globalna baza znanja po industriji | Srednji | ✅ **Završeno 2026-08-30** (commits `f49a243..6a85473`) | `mine_patterns`, `detect_missing_services`, `backfill_crossbot`; spec: `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md`; v2: privacy granular controls, quality/approval workflow, weighted learning metrics, analytics dashboard, cross-template learning, ML conflict resolution |
| SI-5 | **Prompt/Workflow A/B Testing** — framework za testiranje varijanti | Nizak | ✅ **Završeno 2026-08-30** (commits `ce2d4ac..1aba6bd`) | Spec: `docs/superpowers/plans/2026-08-30-si5-abtesting.md`; v2: multi-armed bandits, power analysis, segmentation, cross-template experiments, dashboard UI |
| SI-6 | **Model Selection Optimizer** — auto-switch modela po task tipu | Nizak | ✅ **Završeno (v1) 2026-09-04** (grana `feat/si6-si7-optimizer`) | Bandit-driven reward/ordering + model registry + fallback; v2 follow-up: §8 golden-set eval |
| SI-7 | **Code/Heuristic Self-Modification** — LLM menja promptove/heuristike na osnovu outcomes | Nizak | ✅ **Završeno (v1) 2026-09-04** (grana `feat/si6-si7-optimizer`) | Change proposals + manual rollback + daily analyst cron + drift; v2 follow-up: §9 auto-rollback |

### Arhitektura faze:
1. **OutcomeTracker** (read-only analytics) → 2. **Auto-approve** (safe writes) → 3. **Proactive KB** → 4. **Cross-Bot** → 5. **A/B Test** → 6. **Model Opt** → 7. **Self-Mod**

### Kriterijumi za "Self-Improving":
- ✅ Detekcija gap-ova (već radi)
- ✅ Predlozi + primena (već radi)
- ❌ Merenje efekta (SI-1)
- ❌ Autonomija bez human approval za low-risk (SI-2)
- ✅ Proaktivno učenje (SI-3, SI-4) — **SI-4 zavrseno 2026-08-30**
- ✅ A/B test framework (SI-5) — **završeno 2026-08-30**
- ❌ Optimizacija samog koda/promptova (SI-6, SI-7)

### SI-4 v2 Follow-ups (per spec)
Svi v2 stavke su povezane sa dizajn specifikacijom: `docs/superpowers/specs/2026-08-29-si4-crossbot-patternmining-design.md`

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| SI-4-v2-1 | Privacy granular controls | Srednji | ✅ **Završeno** (commit b41b073) |
| SI-4-v2-2 | Quality/approval workflow | Srednji | ✅ **Završeno** (commit 0b02a92) |
| SI-4-v2-3 | Weighted learning metrics | Srednji | ✅ **Završeno** (commit 853d0f1) |
| SI-4-v2-4 | Analytics dashboard | Srednji | ✅ **Završeno** (commit 5dd9945) |
| SI-4-v2-5 | Cross-template learning | Nizak | ✅ **Završeno** (commit cda4d79) |
| SI-4-v2-6 | ML conflict resolution | Nizak | ✅ **Završeno** (commit 313428f) |


### SI-5 v2 Follow-ups (per spec)
Svi v2 stavke su povezane sa dizajn specifikacijom: `docs/superpowers/plans/2026-08-30-si5-abtesting.md`

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| SI-5-v2-1 | Multi-armed bandit allocation (Thompson sampling / UCB) | Srednji | ✅ **Završeno 2026-09-15** (commits `2268bae`, `40ec159`, `18a6088`) — UCB1, UCB-Tuned, Thompson Gaussian, Contextual bandit, scheduler integration |
| SI-5-v2-2 | **Statistical power analysis & sample size calculator** | Srednji | ✅ **Završeno 2026-09-14** | Sample size, power, CI, sequential inflation |
| SI-5-v2-3 | Segmentation / cohort-based experiments | Srednji | ✅ **Završeno 2026-09-04** (grana `feat/si5-v2-3-cohort`, merge commit `0b122d0`) — CohortDefinition, UserCohort, UserCohortHistory, CohortHealth, CohortAssignmentTTL, Experiment extensions, CohortRegistry, CohortCriteria, CohortAssignment, updated AssignmentEngine, CohortScheduler, per-cohort analysis/sequential/guardrails, API endpoints, integration tests |
| SI-5-v2-4 | Cross-template experiment support | Nizak | ✅ **Završeno 2026-09-06** |
| SI-5-v2-5 | Experiment dashboard UI (Grafana/Metabase) | Nizak | ✅ **Završeno 2026-09-06** |


### SI-6/SI-7 v1 Follow-ups (per spec)
Stavke vezane za dizajn specifikaciju: `docs/superpowers/specs/2026-09-03-si6-si7-model-selection-selfmod-design.md`
Okriveno prilikom Task 13 regression sweep / spec coverage check (2026-09-04). SI-6+SI-7 v1 pokriva: bandit reward/ordering/guardrail, model registry + fallback, prompt versioning, drift detekcija, metrics, change proposals + manual rollback endpoint, daily analyst cron, feature flag `OPTIMIZER_ENABLED`. Sledeće je svesno odloženo (NISAM proširivao scope u v1):

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| SI-6/7-v1-1 | **§8 Golden-set eval + LLM-as-Judge pre-deploy gate** — `evaluate_variant(variant, golden_set)` koja pokreće variantu na golden set-u, kvalitet meri LLM-as-Judge; `eval_quality < min_quality` ILI `eval_latency > max_latency` → reject pre bandit-a. | Srednji | ✅ **Završeno 2026-09-15** (`evaluate_variant`, `_judge_response`, `load_golden_set_with_fallback`, fallback chain, JSON schema validacija) |
| SI-6/7-v1-2 | **§9 Auto-rollback cron** — hourly provera `reward < baseline - 2σ` 24h → auto-pause variant + restore parent + audit/alert (trenutno samo manualni `POST /optimizer/rollback/{variant_id}`). | Srednji | ✅ **Završeno 2026-09-15** (`auto_rollback_check`, `auto_rollback` u `optimizer_ops.py`, scheduler registrovan) |
| SI-6/7-v1-3 | **§9 Rollback history endpoint** — `GET /optimizer/rollback/history` | Nizak | ✅ **Završeno 2026-09-24** (commit `d1c5c95`) | GET /optimizer/rollback/history?page&limit&experiment_id&from_date, paginovan, dual-source: manual rejections + auto_rollback ExperimentEvents |
| SI-6/7-v1-4 | **Model auto-discovery** — periodično (weekly) pull nove modele na OpenRouter u registry. | Nizak | ✅ **Dizajn gotov 2026-09-26**, amandman round 2 (design-gap review, A1–A12) — čeka plan i odobrenje (spec: `2026-09-26-si67-v1-4-model-auto-discovery-design.md`) | Weekly OpenRouter pull, price/capability filtering, manual override protection, metrics/alerts |
| SI-6/7-v1-5 | **§11 `POST /optimizer/proposals/{id}/reject` endpoint** — (pronađeno u final whole-branch review; trenutno nedostaje) | Nizak | ✅ **Završeno 2026-09-15** (commit `d1c5c95`) |
| RPT-1 | **Dnevni izveštaj — dodati posete + conversion metrike** — trenutni dnevni izveštaj (`reporter.py`) ne računa `client_visit` evente; dodati `visited_clients`, `booked_clients`, `visited_not_booked` (koristiti logiku iz `visit_metrics.py`) — vlasnik vidi koliko ljudi je došlo na bot i koliko ih je zapravo zakazalo. | Srednji | ✅ **Završeno 2026-09-24** (commits `101f148`, `f9ac3c2` etc.) | `visited_clients`, `booked_clients`, `visited_not_booked`, `conversion_rate` u dnevnom izveštaju |
| RPT-2 | **Dnevni izveštaj — filtrirati samo zakazane termine** — `generate_daily_report` trenutno broji sve termine po `created_at`Datumu; razlikovati "zakazano danas" vs "ukupno termini za danas" da bi izveštaj bio precizniji. | Srednji | ✅ **Završeno 2026-09-24** (commit `101f148`) | Tri reda: "Novih termina (kreirani danas, confirmed)", "Zakazano danas (confirmed)", "Ukupno termini za danas (svi statusi)" |
| RPT-3 | **Mesečni izveštaj — dodati conversion stopu** — `MonthlyReport` formatiranje dodati `conversion_rate = booked / visited` kao eksplicitnu metriku (podaci već postoje u `visited_not_booked` + `clients_with_bookings`). | Nizak | ✅ **Završeno 2026-09-24** (commits `f2b520f`, `a3cb3c6`, `f9ac3c2`) | `visited_clients`, `conversion_rate` u mesečnom izveštaju + migracija + model |

### Design-gap review — SI-6/7-v1-4 (2026-09-26)

Obavezan `design-gap-review` je našao 12 praznina u spec-u (5 blokirajućih, 6 važnih, 1 sitna).
Vlasnik je 2026-09-26 odobrio ispravke sve. **Razlozi, dokazi iz koda i primenjene ispravke**
su zapisane kao **AMANDMAN A1–A12** u
`docs/superpowers/specs/2026-09-26-si67-v1-4-model-auto-discovery-design.md`
(sekcija „Amendment round 2" + tabela odluka u §14).

Skraćeno: A1 rute/auth, A2 golden-set content hash, A3 normalizovana šema, A4 provider/`db_cfg`
propagacija, A5 cancelovanje scheduler taska, A6 keyless-sync 401/403, A7 razdvajanje tri
fallback lanca, A8 `provider` label na metrikama, A9 imena config ključeva, A10 process-wide
circuit breaker, A11 migracija + `create_all`, A12 `/metrics` wiring, A13–A36 (krug 3).

Stavke van opsega v1-4 (DGR-1…DGR-4, DGR-6, DGR-7), opozvana stavka (DGR-3) i evidentirani dugovi (DGR-5):

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| DGR-1 | **Father produkcija ne registruje `setup_routes()`** — `create_app()` (`src/bot/father.py:343`) registruje samo `RouteTableDef`, pa su svi `/optimizer/*` handleri (`src/father/routes/__init__.py:96-123`) i `/metrics` (`:48-51`) nedostupni u produkciji. `setup_routes()` poziva samo `tests/unit/test_observability_metrics.py:31`. | Visok | 📋 **Otvoreno** — v1-4 svoje endpointe deklariše na `RouteTableDef` sa `@require_auth` i ne zavisi od `setup_routes` |
| DGR-2 | **Scheduler taskovi se ne canceluju** — `setup_scheduler()` (`src/father/scheduler.py:127-194`) pravi taskove bez čuvanja; `_stop_background_tasks()` (`src/bot/father.py:318-326`) otkazuje samo `_bg_tasks`. | Srednji | 📋 **Otvoreno** — v1-4 popravlja samo svoj weekly task preko `_scheduler_tasks`; generalni leak je posebna stavka |
| DGR-3 | ~~Zastarel migration head u testu~~ — **OPOZVANO (A13, krug 3)** — tvrdnja je bila pogrešna: `CURRENT_HEAD="20260924_120000"` u `tests/unit/test_migration_golden_set_metadata.py:10-11` je `down_revision` revizije koja se testira (`alembic/versions/20260925_01_golden_set_metadata.py:15-16`), ne zastarela konstanta; test prolazi. | Nizak | ❌ **Nevažeće 2026-09-26** — opozvano dokazom; nije potrebna popravka |
| DGR-4 | **Golden-set sadržaj nije content-addressed** — `eval_gate.py:28,68-76` čita fajlove iz `tests/fixtures/golden_sets`, a `GoldenSetMetadata` nema hash/kolonu sa sadržajem, pa „verzionisan" golden set nije dokaziv. Zahteva amandman na odobreni v1-1 spec. | Srednji | 📋 **Otvoreno** — **ODLUKA: Opcija 2 (content-addressed fajl + manifest)**; SHA-256 fajlovi u `storage/golden_sets/` + `manifest.jsonl`; DB kolona `content_sha256` postoji (A21); v1-1 spec amandman **nije** potreban za Phase 2, ali **je** potreban za Phase 3 promociju |
| DGR-5 | **Dug dokumentacije: linije preko 200 karaktera** (limit izabran merenjem, `design-gap-review` dimenzija 10) — v1-4 spec 141 linija >200 (max 1398, ukupno 995 linija; porast od 85 zbog tabela A13–A36), observability spec 15 (max 535), v1-1 golden-set spec 2 (max 346). Kod: limit iz `pyproject.toml` (`line-length = 100`). | Nizak | 🔄 **Na obradi** — evidentirano 2026-09-26, re-mereno posle kruga 3; prelamanje je zaseban korak koji ne menja sadržaj odluka, radi se pre implementacije v1-4 |
| DGR-6 | **Dve postojeće tabele nemaju `father` schema deklaraciju** — `ModelRegistryRow.__table__.schema` i `GoldenSetMetadata.__table__.schema` su obe `None`, dok `src/bot/father.py:65-71` filtrira `t.schema == schema`; zato ih `create_all` nikad ne dodirne, a 35 tabela ima `father` vs 47 sa `None`. Iskreno rešenje menja identitet živih tabela. | Srednji | 📋 **Otvoreno** — v1-4 ne menja deklaraciju; nove kolone na tim tabelama verifikuju se kroz Alembic, ne kroz `create_all` (A14) |
| DGR-7 | **Nepotrebni `AI_*` unosi u `.env.example`** — 5 `AI_*` promenljivih koje trenutni kod ne referencira; v1-4 dodaje svojih 9 `MODEL_DISCOVERY_*`/`OPENROUTER_API_KEY` bez brisanja tuđih unosa. | Nizak | 📋 **Otvoreno** — brisanje je zasebna izmena sa sopstvenim pregledom (A26) |

### Design-gap review — `bot_registry` schema drift (2026-09-30)

`design-gap-review` kroz 10 dimenzija na spec-u
`docs/superpowers/specs/2026-09-30-bot-registry-schema-drift-analiza.md`.
Vlasnik je 2026-09-30 odobrio ispravke. Razlozi, dokazi iz koda i primenjene ispravke
zapisani su kao **AMANDMAN A1–A4** u tom spec-u (§8a).

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| DGR-8 | **`DEFAULT ''` drift guard tiho briše podatke u nepraznim tabelama** — `src/bot/father.py:77` dodaje `("bot_registry", "father_id", "VARCHAR(255) DEFAULT ''")`. Uzor je uzet iz konteksta u kom je `father.bot_registry` bila prazna, pa je legitimno. Ali `frizer_e276ed25.bot_registry` **ima** red (`frizer-e276ed25`) čiji je pravi `father_id = father1` u `father.bot_registry` — primena praznog defaulta bi ga obrisala bez greške. `src/models/father/bot_models.py:57` dopušta `NULL`. | Visok | 🔄 **Na obradi** — A1 prepisuje Z2 kao dvostepni (`ADD COLUMN` → `UPDATE ... FROM father.bot_registry` → provera `count(father_id <> '') = 1`). **Opšti obrazac** (prazan default na nepraznoj tabeli) ostaje kao regresioni rizik za svaku novu drift stavku |
| DGR-9 | **`BotRegistry.father_id` se nigde ne čita** — `grep -rn "\.father_id" src/` daje isključivo `FatherRegistry.father_id`, a to je druga klasa (`src/models/godfather.py:11`, `{"schema": GODFATHER_SCHEMA}`). Niko ne čita kolonu iz `godfather`/`frizer_e276ed25` šeme → Z1 popisuje mrtvu kopiju da ne pukne postojeći `INSERT` u `bot_publisher.py`. | Srednji | 📋 **Otvoreno** — A2 utvrdio da kolona postoji samo radi prolaska `INSERT`-a. Trajno rešenje je uklanjanje duplikata (spec O3), ne održavanje kolone. Vezano uz P2 (da li duplikat uopšte treba da postoji) |
| DGR-10 | **Nema testa za `bot_registry.father_id` drift** — `tests/unit/test_bot_publisher.py` i `tests/unit/test_father_registry_columns.py` postoje ali ne pokrivaju `father_id`. Upravo nepostojanje testa je omogućilo da se ovaj propust zakljuje. | Srednji | 📋 **Otvoreno** — A3 propisuje 3 testa: (a) publisher protiv `godfather` šeme bez kolone → očekuje `UndefinedColumnError`; (b) nakon migracije → prolazi; (c) `count(father_id <> '') = 1` u `frizer_e276ed25`. TDD redosled |
| DGR-11 | **Dug dokumentacije: linije preko 200 karaktera** (limit izabran merenjem, `design-gap-review` dimenzija 10) — novi spec `2026-09-30-bot-registry-schema-drift-analiza.md`: `max=265`, **3 linije** preko 200 (`:392`, `:409`, `:410`). | Nizak | 📋 **Otvoreno** — reflow je zaseban korak koji ne menja sadržaj odluka; radi se pre implementacije Z1–Z3 |

### Nalazi iz spec-a za kloniranje (2026-09-30)

DGR-21/22/23 dodati iz **finalnog whole-branch review-a Plan A** (`101d577..20a1ecd`,
2026-10-01): review nalaz #3 → DGR-21, #4 → DGR-22, #6 → DGR-23. Nalaz #5 (model ↔
migracija `father_id server_default` divergencija) vodi se pod **DGR-8** (A12).

| # | Stavka | Prioritet | Status | Opis |
|---|--------|-----------|--------|------|
| DGR-12 | **`SELECT *` pri kopiranju tiho kvari primarni ključ** — `frizer_e276ed25.appointments` i sveže kreirana šema imaju istih 20 kolona u **različitom redosledu**: poz. 12 `notes`→`location`, poz. 18 `location`→`recurring_rule_id`, poz. 20 `payment_status`→**`id`**. `INSERT..SELECT *` ne bi prijavio grešku — upisao bi `payment_status` u PK svih 27 termina. | **Kritičan** | ✅ **Rešeno u spec-u** — A6 propisuje eksplicitnu listu kolona; test u §8.1 hvata `payment_status→id`. Napomena: `config` šema ovde služi samo kao **referenca redosleda**, ne kao meta kloniranja |
| DGR-13 | **Nema paritetnog gate-a između struktura** — `frizer_e276ed25.owners` ima `is_worker`+`onboarding_complete`, `config.owners` ih nema. Drift postoji i smer se menja po tablici. `INSERT..SELECT *` bi pao na broju kolona ili tiho izgubio vrednosti. | Visok | ✅ **Rešeno u spec-u** — A7: obavezan gate u koraku 6, blokira sa razlogom, nikad ne preskače tiho |
| DGR-14 | **Nove rute bi bile mrtav kod** — `godfather.py:197` `app.add_routes(routes)` ← `routes/__init__.py:11-15` je eksplicitna konatenacija 7 modula. Modul sa rutama bez import-a u listu = ništa. | Visok | ✅ **Rešeno u spec-u** — A8: §3.2 navodi tačan lanac registracije; test hvata `401` (montirano) vs `404` (nije montirano) |
| DGR-15 | **`status='archived'` već postoji za drugi entitet** — `ml_conflict_resolver.py:190` koristi ga za `ConflictModelRegistry`, ne `BotRegistry`. `bot_models.py:51` je `String(20)` bez `CHECK`. | Srednji | ✅ **Odlučeno (vlasnik)** — `is_active=false` + `status='archived'`; deljenje vrednosti svesno prihvaćeno, dokumentovano u §7.4. `is_active` je mašinski izvor istine |
| DGR-16 | **Nema provenance traga kloniranja** — posle više kloniranja nema odgovora „koji bot je klon čega". | Srednji | ✅ **Odlučeno (vlasnik)** — A9: nova kolona `bot_registry.cloned_from`, nullable, u istoj Alembic reviziji kao I3 |
| DGR-17 | **I1 će verovatno slomiti postojeće testove** — `test_bot_publisher.py` patch-uje `get_sessionmaker` (103, 122, 140, 167) i `child_session` (193-230). Ako patchuje pogrešno mesto, test **prolazi iz pogrešnog razloga** i ne pokriva I1. | Visok | 📋 **Otvoreno** — §8.3 lista pogođenih testova; TDD redosled u §8.4 traži baseline pre I1 fiksa |
| DGR-18 | **Nedostaju edge-case testovi za klon** — izvor sa 0 redova; `new_bot_id` šema već postoji (delimičan klon); duplikat u `id_map`; nepostojeći template; cilj sa dodatnom kolonom; prekid kopiranja. | Srednji | 📋 **Otvoreno** — §8.2 propisuje 6 slučajeva (F9-1…F9-6) pre implementacije |
| DGR-19 | **Preširoke tabele u spec-u za kloniranje** — `2026-09-30-bot-clone-design.md`: **15 linija** preko 200 znakova, `max=489` na `:46`. Sve 15 su **markdown tabele**, ne tekst: `:33-35` (uskladjenje), `:41-50` (A1–A10, najšire), `:56` (kućna pravila), `:422` (F8 regresija). | Nizak | 📋 **Otvoreno** — **reflow ovde nije moguć**: u GFM tabeli ćelija se ne prelama na novi red, umetanje `\n` razbija tabelu. Potrebno **restrukturiranje**, ne prelamanje. Vidi donji plan. Ne dira sadržaj odluka — samo format |
| DGR-20 | **`alembic check` trajno pada (pre-existing drift)** — na head-u `d2b3c4d5e6f7`, pre bilo kakve naše izmene, `alembic check` vraća **FAILED** i prijavljuje veliki broj pending operacija (`add_table` za `f_*` tabele koje **postoje** u `father` šemi — npr. 44 tabele u bazi). Uzrok: metadata modela vs. reflektovana baza pod `search_path`/`version_table_schema=father` (`alembic/env.py`). | Srednji | 📋 **Otvoreno** — van opsega I3. Otkriveno pre-flight-om Task 3; Plan A je zato zamenio `alembic check` gejt sa `alembic heads` (AMANDMAN A13). Posledica: autogenerate/`check` nije pouzdan dok se ne usaglasi mapiranje šema. Vezano uz generalni schema-drift problem |
| DGR-21 | **`spawn_father(db_cfg)` — pogrešan poziv, 503 grana mrtva** — `src/services/bot_publisher.py:80` zove `spawn_father(db_cfg)`, a potpis je `spawn_father(db_cfg, father_id, schema_name, port=None)` (`src/godfather/orchestrator/spawn.py:37`) → `TypeError`, koji `except OrchestratorError` (:81) **ne hvata** → 500 umesto 503. Pre-existing na `101d577`. Test iz Task 1 (`test_bot_publisher.py`) certifikuje 503 granu **mockom**, pa propust ostaje skriven. | Srednji | ✅ **Rešeno 2026-11-13** — `bot_publisher.py:106` zove `spawn_father(db_cfg, None, None, None)` i hvata `(OrchestratorError, TypeError)`; `spawn.py` na toj putanji podiže samo `OrchestratorError` (kad father ne postane zdrav), pa dodatni `except RuntimeError` nije potreban. 503 grana verifikovana testom `test_returns_503_when_spawn_father_fails` — mock sada podiže runtime `OrchestratorError`, isti objekat koji SUT hvata. |
| DGR-22 | **Asimetrija čitanja/pisanja šeme (`father` vs `father_schema`)** — `create_bot` čita `BotRegistry` kroz `_father_scoped` → `FATHER_SCHEMA` (`bot_publisher.py:68-70`), a piše raw `INSERT INTO "{father_schema}".bot_registry` gde `father_schema` dolazi iz `pick_father` (`:90`, `:102`, `selection.py:32` `row.schema_name or FATHER_SCHEMA`). Ako neki father red ima `schema_name != "father"`, čitanje i pisanje ciljaju **različite** šeme → latentno. | Srednji | 📋 **Otvoreno** — nalaz finalnog review-a; danas su svi redovi u `father`, pa se ne manifestuje. Rešenje: jedinstven izvor istine za šemu `bot_registry` (schema-qualified `BotRegistry`, vidi DGR-9) |
| DGR-23 | **`classify_orphans` fail-open na nedostajući `row_counts`** — `row_counts.get(schema, 0)` (`scripts/cleanup_orphan_schemas.py:91`) tretira odsutnu šemu kao **0 redova** → „removable". Danas nedostupno jer `main` gradi `row_counts` za sve sirote šeme (`:177`), ali Plan B HTTP petlja može proslediti delimičnu mapu → tiho brisanje neprazne šeme. | Srednji | 📋 **Otvoreno** — nalaz finalnog review-a; review #6. Ublažiti: fail-closed (nedostajući ključ → refuse) pre nego što Plan B počne da poziva |
| DGR-24 | **Plan A nije integrisan — zavisi od `feat/si67-v1-4-a21`** — `feat/bot-registry-fix` (`2b65282`) je bazirana na SI67 v1-4 (`101d577`), koji **nije** u `main` (`653c028`/`58f7fd2`). `main..HEAD` = 30 commit-ova (17 Plan A + 13 SI67 v1-4). Plan A zavisi od SI67 baze: `father_id` postoji na `101d577`, ne na `main`. | Visok | ✅ **Rešeno 2026-11-11** — `feat/si67-v1-4-a21` **i** `feat/bot-registry-fix` su sada pretci `main` (`git merge-base --is-ancestor` oba prolaze; `main..feat/bot-registry-fix` = 0); Plan B merge `bec9f3d` je u `main`. Odluka A17 je time ispunjena (prvo SI67, pa Plan A) |

**DGR-25/26/27 dodati iz `design-gap-review` revizije spec-a `2026-09-30-bot-clone-design.md` (2026-10-01, nalazi N1–N7).** Nalazi N1/N3/N4 rešeni su amandmanima A18/A20 u tom spec-u; N2/N5/N6 evidentirani ovde:

| ID | Nalaz | Nivo | Status |
|---|---|---|---|
| DGR-25 | **`_upsert_services` ne ažurira postojeće usluge** — `src/services/bot_publisher.py:136-152` postojeće delatnosti **ne ažurira**, samo dodaje nove po `Service.name`. Klon zato **ne preuzima promene trajanja/cene** koje je operater menjao na izvoru. Nađeno u toku design-gap-review; nije deo A2/A19 jer je izmena kanonskih podataka, šire od opsega klona. | Srednji | 📋 **Otvoreno** — Plan B **mora prijaviti** ovo u `clone_result` (ne tiho), a sama izmena je zasebna odluka vlasnika |
| DGR-26 | **`status='archived'` je informativno, ne mehanizam** — svih 26 mesta koja čituje `BotRegistry` filtrira `status == "active"` ili `is_active` (`src/father/routes/bots.py:119,154,164,225`, `src/bot/father.py:150-151`, `src/crews/father/db.py:334`). Nijedno ne razlikuje `archived` od bilo čega. Arhiviranje radi **isključivo preko `is_active=false`**; da neko promeni `status` u `'active'` dok `is_active` ostane `false`, bot je i dalje isključen. Potvrđuje A10, ali precizira: `status` **ne menja ponašanje**. | Nizak | 📋 **Otvoreno (dokumentovano)** — §7.4 spec-a sada eksplicitno kaže ovo; Plan B test dokazuje isključenje preko `is_active`, ne preko `status` |
| DGR-27 | **Spec `2026-09-30-bot-clone-design.md` ima 24 linije preko 200 karaktera** (max 1107 na A18/A19 redovima; pre revizije bilo 19, max 928). Limit za markdown je 200 — izabran merenjem, **izuzetak postojećih specova nije dozvola**. | Nizak | 📋 **Otvoreno** — reflow je zasebna odluka vlasnika; **ne reflow-uje se usput** dok pišu. Vidi i DGR-19 (restrukturiranje §2.2), koji pokriva isti prostor |
| DGR-28 | **`_upsert_employee` po imenu tiho spaja dva zaposlena sa istim imenom** — `src/services/bot_publisher.py:159` `select` po `(owner_id, name)` vraća `scalar_one_or_none`; drugi upsert sa istim imenom ne dodaje red. Za `id_map` (A20) to znači **gubitak preslikavanja pre nego što kopiranje počne**. Plan B mora prijaviti duplikat imena kao grešku pri `source=`, ne ga tiho spojiti. | Visok | 📋 **Otvoreno — Plan B zadatak** (A20, test „duplikat imena → greška"); izmena `_upsert_employee` van opsega |
| DGR-29 | **Spec je netačno tvrdio da `id_map` postoji** — §4.2 je pisao `publish_profile(source=stari, id_map)` kao da je `id_map` ulaz; zapravo `publish_profile` (`bot_publisher.py:178-212`) ne prima i ne vraća mapping, a `_upsert_services` vraća samo `int`. Spec je **izmišljao** koncept. | Visok | ✅ **Rešeno** — A20 u spec-u: `id_map` je NOVI izlaz, tri helpera menjaju potpis da vrate ORM objekte |

**DGR-30..34 dodati iz samoreview-a drafta plana `2026-10-01-bot-clone-plan-b.md` (2026-10-01, sve provereno u kodu).** Nalazi N1–N5 rešeni su amandmanima A21–A25 u spec-u; N6–N8 ostaju otvoreni:

| ID | Nalaz | Nivo | Status |
|---|---|---|---|
| DGR-30 | **`recurring_rules` nema nijedan FK** (`child.py:215-221`: samo `frequency`/`day_of_week`/`end_date`/`is_active`), a kopira se u operativni set. Koristi se na **jednom** mestu van modela (`handlers/cancel.py:326-340`), isključivo preko `Appointment.recurring_rule_id`; niko ga ne čita po vlasniku. Red bez `owner_id` nije nepripisiv (jedan owner po šemi, `bot_publisher.py:220`), ali je **modelska nekonzistentnost** prema `schedules`/`schedule_overrides` (`child.py:131,141`) koji `owner_id` imaju. Migracija bi tražila backfill preko svih živih šema uz FK iz `appointments`, a `database.py:95-125` pokazuje da ta tabela već ima neurednu DDL istoriju. | Nizak | ✅ **Odloženo po odluci vlasnika 2026-10-01** — A21: verbatim kopiranje + `id_map` po izvornom `id`-u; `owner_id` ide u zasebnu stavku: „`recurring_rules`: dodati `owner_id` radi konzistentnosti sa `schedules`/`schedule_overrides` + Alembic revizija sa backfill-om" |
| DGR-31 | **`appointments.recurring_rule_id` je pravi FK** (`child.py:208`) a draft plana ga nije mapirao — radio je samo slučajno jer se `recurring_rules` ID-evi kopiraju 1:1. Nedokumentovana invarijanta koja se tiho lomi pri ponovljenom klonu ili nedovoljno praznom cilju. | Visok | ✅ **Rešeno** — A21: `recurring_rule_id` u `FK_REWRITE["appointments"]`, `recurring_rules` kao 4. ključ `id_map`-a |
| DGR-32 | **`client_telegram_id` nije FK** (`child.py:196,228`) — ne postoji tabela `clients`, pa nema ciljnog entiteta za preslikavanje. Null-ovanje bi uništilo `client_history` (postaje nedostižan za prepoznavanje vraćajućih klijenata). | Srednji | ✅ **Rešeno** — A22: nasleđivanje, eksplicitno dokumentovano u §5.1 da ne čita kao zaborav |
| DGR-33 | **Draft plana je pravio `require_auth` rute i JS `fetch` koji šalje samo cookies → trajan 401.** Nula pojava `X-API-Key` u `templates/`; web UI ide isključivo kroz `require_web_session` (`auth.py:72-77`) po obrascu `POST /create-bot` / `POST /publish-profile` (`web_ui.py:326-329`). | Visok | ✅ **Rešeno** — A23: forma → session rute, `require_auth` rute zadržane za CLI; obe grupe zovu iste servisne funkcije |
| DGR-34 | **G1 („bez plana nema execute-a") nije serverski enforceable** — draft je imao samo frontend obavezu; `curl` sa ključem bi je zaobišao. Uveden potpisani token bez novog state-a. | Visok | ✅ **Rešeno** — A24: `plan_token` (HMAC nad izvorom/ciljem/brojevima, prozor 15 min); bez njega 409 |
| DGR-35 | **`backup_schema` prima IME ŠEME, ne `bot_id`** — `backup_schema(db, schema: str, label="")` (`backup.py:58`). Draft bi prosledio `bot_id` → `pg_dump --schema=frizer-e276ed25` za nepostojeću šemu (`check=True` → `CalledProcessError`). Uz to je **sinhroni** `pg_dump` subprocess (`backup.py:64-76`) i blokira event loop ako se pozove direktno. | Srednji | ✅ **Rešeno** — spec §4.2b: `_schema_name(bot_id)` (`backup.py:31`) + `asyncio.to_thread` |
| DGR-36 | **Parcijalan klon ostavlja nedovršen bot bez traga** — spec je tvrdio da „nema delimičnog stanja", ali `create_bot` + `ensure_schema` + backup nisu u transakciji sa gate+copy. | Srednji | ✅ **Rešeno** — A25: gate+copy u jednoj transakciji (nema delimičnih redova); `status='clone_failed'` (`bot_models.py:51`, `String(20)`) čini stanje vidljivim i ponovljivim; **bez auto-purge** jer bi `DROP SCHEMA` unutar feature-a zaobišao odluku vlasnika da `cleanup_orphan_schemas.py --execute` ostaje ručna akcija |
| DGR-37 | **`init_schema` NE kreira tabele** — `init_schema(engine, schema)` (`database.py:86-92`) radi samo `CREATE SCHEMA IF NOT EXISTS` + `SET search_path`. Potvrđuje da A18 mora eksplicitno dodati `Base.metadata.create_all`, i da tvrdnja draft plana o tome nije bila dokazana. | Nizak | ✅ **Potvrđen nalaz** — A18 ostaje, spec §4.2 korak 4; dodatni test „`ensure_schema` na nepostojeću šemu → tabela postoji" |
| DGR-38 | **Draft plan tvrdi da je „clone_plan bez `text()` SQL", a sama implementacija koristi `text()`** u `plan_clone`, `copy_operational` i `_reset_sequence`. Interni protivrečnost u planu. | Nizak | ✅ **Rešeno** — plan prepisan: `text()` se koristi namerno (dinamička imena šema/tabela se ne mogu vezati), tvrdnja uklonjena |
| DGR-39 | **A23 je dodelio web rutama prefiks `/godfather/` koji u kodu ne postoji** — `web_ui.py:311-330` registruje sve web rute na korenu (`/create-bot`, `/publish-profile`, `/profile`), `/api/*` su u `father/routes/bots.py`. Uvođenje `/godfather/*` tražilo bi novi router mount i razdvojilo formu od ostalih Godfather ekrana. | Srednji | ✅ **Rešeno — potvrđeno vlasniku 2026-10-01** — A23a: rute `/clone-bot` + `/clone-bot/plan`, po istoj konvenciji kao `/create-bot` + `/publish-profile`. Prefiks `/godfather/` odbačen: ne postoji nigde kao mount, tražio bi novi router i razdvojio formu od ostalih Godfather ekrana. A23 se time ne menja (auth modeli ostaju) |
| DGR-40 | **`BotRegistry` nema kolonu `last_error`** (`bot_models.py:43-53`: `status`, `last_report_at`, `last_event_at`). A25 zahteva da neuspeh klona bude vidljiv, ali uzrok se može zabeležiti samo u logu i HTTP odgovoru — trajan uzrok u registru zahteva novu kolonu + Alembic migraciju. | Nizak | ✅ **Rešeno — potvrđeno vlasniku 2026-10-01** — Plan B **ne** dodaje kolonu (van opsega, nema Alembic revizije). Neuspeh se prijavljuje kroz `status='clone_failed'` + `logger.warning/exception` + `error` u HTTP odgovoru. Ako operater ikada traži trajan uzrok → nova kolona + migracija, kao zasebna stavka |

**DGR-41/42 dodati iz `design-gap-review` nalaza F1, F4, F5, F6 nad Plan B (2026-10-01, posle vlasnikovih odluka).**

| ID | Nalaz | Nivo | Status |
|---|---|---|---|
| DGR-41 | **Baza nema DB unique ograde koje app logika pretpostavlja** — `Service` nema `UniqueConstraint(owner_id, name)` (`src/models/child.py:82-92`), `EmployeeService` nema `UniqueConstraint(employee_id, service_id)` (`:180-188`), a `appointments.cancellation_code` i `employees.invite_code` jesu `unique` (`child.py:203,157`). `_upsert_services`/`_upsert_employee` se ponašaju kao da ograničenja postoji. | Srednji | 🟢 **Rešeno u Plan B (A27)** — duplikat imena u izvoru → **409** pre pisanja; ne-prazan operativni cilj → **409** (nema `ON CONFLICT`). **Sam nedostatak DB ograde ostaje**: izvan klona, izmenama van forme i dalje mogući duplikati — zasebna migracija, van opsega klona |
| DGR-42 | **`id_map` se gradio `zip`-om dva nezavisna upita bez `ORDER BY`** — redosledi nisu izjednačeni, pa je svaki FK prepisivao **tuđi** ciljni ID. Broj redova je bio ispravan i mapa neprazna, pa su guard i test broja redova prolazili — sa pogrešnim podacima (tihi korupcioni propust, nalaz `design-gap-review` F1). | 🔴 Visok | ✅ **Rešeno u Plan B (A26)** — `_pair_by_name` spaja po imenu, uz `source_id` uz svaki entitet; guard proverava **svaki** entitet plana pre prvog `INSERT`-a i vraća 409 sa imenom i `source_id`-om. Regresioni test: cilj već sadrži `"AAA"`, pa je redosled pomeren — stari `zip` bi dao pomerenu mapu |

**DGR-43 do DGR-46 otkriveni pri prvom stvarnom pokretanju na WSL2/Postgres (2026-10-03). Ovo je PRVI put da je `create_bot` stvarno izvršen nad Postgresom — svi nalazi su bili nevidljivi dok je jedini testni backend bio SQLite.**

| ID | Nalaz | Nivo | Status |
|---|---|---|---|
| DGR-43 | **`create_bot` nikad nije radio na Postgresu — boolean kolone su slate kao cijeli brojevi.** `bot_publisher.py:132` je u `VALUES` klauzuli hardkodirao `'active', 1, 1, 1, 1, 1, 0` za `is_active`, `cross_learning_enabled`, `privacy_kb_propagation`, `privacy_schedule_mining`, `privacy_missing_service`, `cross_template_enabled`. Model ih deklariše kao `Mapped[bool]` (`bot_models.py:55-64`). SQLite prihvata integer za boolean; Postgres odbija (`DatatypeMismatchError`) — pa je `create_bot` padao sa 500 prije nego što ikad upiše red. Testovi su prolazili jer je jedini testni backend SQLite. | 🔴 Visok | ✅ **Rješeno (2026-10-03, vlasnik odobrio)** — parametri umjesto literala (`:a, :cl, :pk, :ps, :pm, :ct`), vezani na Python `bool`. Iste vrednosti koje model deklariše, radi i na Postgresu i na SQLite-u. `ruff` čist. **Nedostatak**: nijedan test ne pokriva `create_bot` nad Postgresom — vidi DGR-46 |
| DGR-44 | **`spawn_father` se zove sa pogrešnim brojem argumenata.** `spawn.py:37` traži `(db_cfg, father_id, schema_name, port=None)`, a `bot_publisher.py:106` zove `spawn_father(db_cfg)`. `except OrchestratorError` to **ne** pokriva → `TypeError` izlazi iz `create_bot`. Putanja „nema aktivnog fathera" je dakle neupotrebljiva na oba mesta (`bot_publisher.py:106`, `orchestrator/lifecycle.py:71,130`). Maskirano testovima koji mock-uju `spawn_father`. | 🔴 Visok | ✅ **Rešeno (u HEAD-u, verifikovano 2026-11-13)** — `bot_publisher.py:106` zove `spawn_father(db_cfg, None, None, None)`; `spawn.py` generiše `father_id`/`schema_name`/`port` kada su `None`, prosleđuje `--father-id/--port/--schema`, `cwd` i `PYTHONPATH`; vraća dict `{"father_id","api_url","db_schema","port"}` koji `lifecycle.takeover()` čita ispravno. `await proc.communicate()` pre `terminate()` zamenjen je sa `_terminate_and_collect_stderr` (terminate pa čitanje). Dokaz: 9-fajl podskup 49/49, bez novih padova. |
| DGR-45 | **`father_registry` se nikad ne popunjava pri pokretanju fathera** — `src/bot/father.py` ne upisuje sam sebe; `father_registry` pise samo godfather (`services_reports.py`). Rezultat: red ostaje `status='stopped', is_active=false, schema_name=NULL, port=NULL` iako father proces radi, pa ga `pick_father()` ne vidi (`selection.py:23-28` filtrira `is_active IS TRUE AND status IN ('active','starting')`). Ćeli život jedne instalacije zavisi od manualnog `UPDATE`-a. | 🟠 Srednji | ✅ **Rešeno 2026-11-11** — `src/bot/father.py:113` zove `_register_father_self()` pri startu (upis/update `father_registry` sa `schema_name`, `port`, `is_active=true`, `status='active'`), a `:413` `_deregister_father_self()` na shutdown. Verifikovano u živoj bazi: `godfather.father_registry` ima `father1 / father / 8001`. Napomena: posle gašenja red je legitimno `stopped` |
| DGR-46 | **Nema testova koji izvršavaju `create_bot` nad stvarnim Postgresom.** Jedini backend u testovima je SQLite, koji je u ključnim tacakama blag: prihvata `integer` za `boolean`, ne poznaje `DOUBLE PRECISION` strogost, nema `information_schema` razlike. Zato je DGR-43 prosao zeleno. | 🔴 Visok | 🟡 **Djelimično (2026-10-03)** — `tests/postgres/test_create_bot_postgres.py` pokriva `create_bot` na pravom Postgresu; provjereno da PADA na DGR-43 (`DataError: invalid input for query argument $5: 1 (a boolean is required)`) i prolazi sa fixom. **Djelimično** jer je to jedna od vise `text()` bind putanja; ostale nisu pokrivene |
| DGR-50 | **`tests/integration/` tiho degradira na SQLite — obecana Postgres infrastruktura ne postoji.** `tests/integration/conftest.py:183` ima session-scoped `autouse` fixture `_integration_mock_get_sessionmaker` koja globalno patchuje `get_sessionmaker` da vrati SQLite sessionmaker. Svaki test u `tests/integration/` zato dobija SQLite bez obzira na `TEST_DATABASE_URL` — prvi pokusaj testa u tom direktorijumu pao je sa `no such table: father.bot_registry` na `aiosqlite`, ne na asyncpg. Uz to, `pyproject.toml:67` deklarise marker `postgres` sa `TEST_DATABASE_URL`, ali **nijedan test ga ne koristi** i **fixture za njega nikad nije napisan**. Infrastruktura koja je proglašena postojećom, a ne postoji. | 🔴 Visok | ✅ **Rešeno** — Uklonjen SQLite autouse fixture iz `tests/integration/conftest.py`. Dodat `tests/integration/conftest.py` sa PostgreSQL-only fixture. `tests/postgres/conftest.py` ima `pg_url` fixture (drop/recreate test DB). |

| DGR-47 | **`start_owner_wizard` puca na callback putanji — onboarding dugme ne radi nikad.** `handlers.py:88-95` (`on_start_wizard_click`) je callback handler i poziva `start_owner_wizard(update, context)`, a `guidance_owner.py:26,34` koristi `update.message.reply_text(...)`. Za callback query je `update.message is None` → `AttributeError`. Isti `start_owner_wizard` se poziva i iz `on_start` (`handlers.py:85`, poruka) gdje je `update.message` ispravan — pa je funkcija dijeljena između dvije vrste update-a, a pretpostavlja samo jednu. **Putanja kroz koju novi bot prolazi prvi klik vlasnika nikad nije radila.** | 🔴 Visok | ✅ **Rješeno (2026-10-03, vlasnik odobrio)** — `update.effective_message` (radi i za poruku i za callback query) + `logger.warning` guard za `None`. `ruff` čist. Postojeći testovi `test_guidance_owner.py`, `test_onboarding.py`, `integration/test_onboarding_flow.py` nisu pokrivali callback putanju |
| DGR-48 | **Redosled: shema se kreira poslije nego što je potrebna.** `build_app()` (`main.py:71-82`) gradi `Application` sa `.persistence(DBPersistence(...))`; PTB osvježava persistence **prije** `post_init`, a `_setup_db` → `init_schema` (`startup.py:21`) se izvršava tek u `post_init` (`main.py:78`). Prvi `CREATE TABLE persistence_entry` zato pakuje u nepostojeću shemu → `InvalidSchemaNameError: no schema has been selected to create in`, bot pada na `failed to start` prije nego `post_init` uopšte počne. **Svaki novi bot prvi put pada.** | 🔴 Visok | ✅ **Rešeno (2026-10-03, commit c3c250d)** — `init_schema` pozvan u `build_app()` **prije** `.persistence()` u `src/bot/child/main.py`. Commit c3c250d. |
| DGR-49 | **Dokumentovana komanda za pokretanje bota ne postoji.** Runbook i istraživanje navode `python -m src.bot.child <bot_id>`, ali `src/bot/child/` nema `__main__.py` → `No module named src.bot.child.__main__`. Ispravno je `python -m src.bot.child.main <bot_id>`; `pyproject.toml:41` definiše `child-bot` console script. Takođe: **`src/bot/child/main.py:150` je default `bot_id="config"`** — poziv bez argumnenta tiho pokreće `config/config.toml` (prazan token) umjesto da prijavi grešku. | 🟠 Srednji | ✅ **Rešeno 2026-11-11** — `docs/ops/runbook.md:76,81` i `scripts/systemd/child-bot@.service:10` koriste `-m src.bot.child.main`; commit `80ac845` popravio i `docs/analiza-komunikacije.md`. `src/bot/child/main.py:224-229` sada baca `SystemExit("Usage: ...")` kad `bot_id` nije prosleđen (nema tihog `config` defaulta) |


| DGR-51 | **`create_all` za cijelu `father` šemu je slomljen — father ne može podići svežu bazu.** `Base.metadata.create_all(tables=father_tables)` pada na `f_cohort_assignment_ttl` jer taj model ima FK na `f_experiments`, a `f_experiments` nije u `father` šemi (`UndefinedTableError: relation "f_experiments" does not exist`). Na postojećoj produkciji se greška ne vidi jer `checkfirst=True` preskoči postojeće tabele — father radi samo zato što je produkcija migrirana Alembicom. **Putanja `src/bot/father.py:71` ne može izvesti novi father deployment na praznoj bazi.** | 🔴 Visok | ✅ **Rešeno** — FK `f_cohort_assignment_ttl.experiment_id` sada pokazuje na `father.f_experiments.id`; `f_experiments` ima `schema=FATHER_SCHEMA`. Commit 212b94c. — potrebno (a) potvrditi namjeru: je li `f_experiments` namjerna cros-shema referenca, pogrešno deklarisan schema, ili nedostaje model; (b) `father.py` treba da koristi Alembic head umesto `create_all`; (c) `tests/postgres/conftest.py` zato pravi samo tražene tabele (`pg_tables`), ne cijelu šemu |
| DGR-52 | **`finally` blok u fixture-u maskira originalnu grešku.** Prva verzija `tests/postgres/conftest.py` je imala `TRUNCATE` u `finally`; kad bi `create_all` pao, TRUNCATE bi pao na nepostojećim tabelama i **zamijenio** originalni `UndefinedTableError` sa `no such table`, pa se uzrok gubitka. Fixture sada čisti tabele po imenu (`DELETE` po tablici koja je stvarno kreirana), u zasebnom `try/finally` samo za `dispose()`. | 🟠 Srednji | ✅ Rješeno (2026-10-03) — cleanup više ne može preuzeti gresku setup-a |

### `design-gap-review` 2026-10-03 — spec 2026-09-30-bot-clone-design vs WIP kod

| # | Nalaz | Lokacija | Ozbiljnost | Stanje |
|---|---|---|---|---|
| DGR-53 | **`plan_clone()` ne prima 3 parametra koje pozivači prosleđuju** → `TypeError` pri prvom pozivu, uhvaćen kao `500` umesto `409`; pada 4 od 6 testova u `test_bot_cloner_routes.py`. Spec §4.1 plan nosi `template` i `owner`, pa je **pozivač u pravu, potpis nije** | `clone_plan.py:214-220` vs pozivi `bot_cloner.py:91-98` i `:198-206` | 🔴 | ✅ **Rešeno 2026-11-11** — `clone_plan.py:236-244` prima `owner_id`, `template`, `hosting`, `include_profile`, `include_operational`; poziv `bot_cloner.py:113-122` prosleđuje sve. Testovi `tests/unit/test_clone_plan.py` pokrivaju potpis |
| DGR-54 | **`mark_clone_failed()` tretira `DatabaseConfig` kao async context manager** — `async with _father_scoped(db_cfg) as session`; `_father_scoped` vraća `DatabaseConfig`. Pada na svakom neuspehu klona, tačno u trenutku kad treba upisati `clone_failed`. `get_sessionmaker` je već uvezen u isti fajl; ispravan obrazac je `bot_publisher.py:94` | `bot_cloner.py:322` | 🔴 | ✅ **Rešeno 2026-11-11** — `bot_cloner.py:666-681`: `sm = get_sessionmaker(_father_scoped(db_cfg))` → `async with sm() as session` (isti obrazac kao `bot_publisher.py`), pa neuspeh klona sada stvarno upisuje `status='clone_failed'` |
| DGR-55 | **`bot_clone.html` ne postoji** — `web_ui.py:352` renderuje formu koja nema template; `GET /clone-bot` pada. Spec §7.1 ga traži kao novi fajl | `src/godfather/templates/bot_clone.html` | 🔴 | ✅ **Rešeno 2026-11-11** — `src/godfather/templates/bot_clone.html` postoji (commit `9c1f743`, „DGR-55 bot_clone.html + DGR-56 telegram_map") |
| DGR-56 | **A5 `telegram_map` je 3× `# TODO`** i prosleđuje se kao `None`. Amandman A5 „preslikavanje Telegram ID-ja po entitetu" nije implementiran; plan zato nema `owner.telegram_id` / `employees[].telegram_id` iz forme | `bot_cloner.py:90, 115, 224` | 🔴 | ✅ **Rešeno 2026-11-11** — `_parse_telegram_map()` (`bot_cloner.py:79-98`) parsira `telegram_map[owners][id]` / `[employees][id]` i prosleđuje se kroz `plan_clone_request` → `plan_clone` (commit `9c1f743`) |
| DGR-57 | **`verify_clone` ne postoji ni u jednom fajlu (0 pojava)** — spec §4.2 ga navodi kao korak 9 „uvek"; §3 arhitektura ga prikazuje u lancu. Dimenzija 8: tvrđenje bez implementacije | `bot_cloner.py`, `clone_bot.py`, `web_ui.py` | 🟡 | ✅ Implementiran — verify_clone u bot_cloner.py (poziv posle copy_operational). Pri neuspehu: 409 + mark_clone_failed, NE arhivira izvornik |
| DGR-58 | **`dry_run` postoji kao parametar (`bot_cloner.py:152`) ali nije u odgovoru** — `KeyError: 'dry_run'`. Nedovršeno: ili nedostaje u odgovoru, ili je test pisan za odluku koju spec ne sadrži | `bot_cloner.py:152` | 🟡 | ✅ Uklonjen — mrtav parametar + test (B) |
| DGR-59 | **Patch cilj sa slash-ovima umesto tačaka** — `patch("src/services/bot_cloner.ensure_schema")` → `ValueError: invalid format`. Test pada zbog tipografije, ne zato što je logika pogrešna: **lažan signal** | `tests/unit/test_bot_cloner_routes.py:308` | 🟡 | ✅ **Rešeno 2026-11-11** — nema više nijednog `patch("src/services/...")` cilja; test fajl je prepravljen (352 linije) |
| DGR-60 | **`web_ui.py` prelazi limit od 400 linija** — spec §2.3 je predviđao `~365`. Re-mereno 2026-11-11: **461 linija** (ranije 436) — necommitovani WIP dodao još ~8 linija (`create_bot_submit`) | `src/godfather/routes/web_ui.py` | ⚪ | ✅ **Rešeno 2026-11-12** — `web_ui.py` **376** linija; clone rute izdvojene u `web_ui_clone.py` (101). Dokaz: `pytest tests/unit/test_godfather_web_ui.py tests/contract/test_godfather_father_v2.py` = 31 passed; kućni red PASS=8/0 (commit `4ae3a8c`) |
| DGR-61 | **`test_bot_cloner_routes.py` 540 linija + 3 duplikata test metoda** — `test_missing_bot_is_not_success`, `test_sets_cloned_from`, `test_sets_is_active_false_and_archived`; 17 deklarisanih, 14 stvarnih | `tests/unit/test_bot_cloner_routes.py` | ⚪ | ✅ **Rešeno 2026-11-11** — fajl je **352 linije**, **10** `def test_` metoda, bez duplikata (provereno `grep -c` i imena); ostaje samo problem mock-ova opisan niže |
| DGR-62 | **Spec čitljivost** — max linija 1607 karaktera, 41 linija preko 200 (limit za markdown je 200) | `docs/superpowers/specs/2026-09-30-bot-clone-design.md` | ⚪ | ⏳ Otvoreno (evidentira se, ne reflow-uje usput) |
| DGR-63 | **`web_ui.py:430` self-import** — `from src.godfather.routes.web_ui import ...` unutar istog modula. Funkcionalno radi (imena već postoje), ali besmisleno i krhko pri refaktoru | `src/godfather/routes/web_ui.py:430` | ⚪ | ✅ **Rešeno 2026-11-11** — `grep` ne nalazi nijedan self-import u `web_ui.py` |

### Re-verifikacija i novi nalazi — 2026-11-11

Zastarele stavke su proveravane u kodu (`grep`/`git show`/živa baza), ne po pamćenju.
Rešeno i označeno gore: **DGR-24, 45, 49, 53, 54, 55, 56, 59, 61, 63**.
Ostaju otvoreni: DGR-1, 2, 4, 5, 6, 7, 9–11, 17–20, 22, 23, 25, 26, 27, 28, 46, 60, 62, 64–76, 78.
Rešeno u radnom stablu, čeka commit: **DGR-77**; blokirano spolja: **DGR-78** (token).
Rešeno i označeno 2026-11-13 (grupa A): **DGR-21, DGR-44, DGR-68** (DGR-68 pokriven DGR-82).
Rešeno i označeno 2026-11-13 (dodatna čistka): **DGR-83, DGR-84, DGR-85, DGR-86**.

Novi nalazi (evidentirano, ništa nije menjano osim dokumentacije):

| ID | Nalaz | Nivo | Status |
|---|---|---|---|
| DGR-64 | **`spawn_father` vraća tuple, a `takeover()` čita dict** — `spawn.py:38,107` vraća `(api_url, port)`; `orchestrator/lifecycle.py:278-280` radi `spawned["father_id"]`, `spawned["api_url"]`, `spawned["db_schema"]` → `TypeError` čim takeover mora da podigne novog fathera. Bug je u `main`-u (pre-existing), ne u WIP-u. **Ispravan smer je jasan — `spawn.py` je regresirao, ne `takeover()`:** commitovani `tests/unit/test_orchestrator_spawn.py:57` traži `got["api_url"]`, `got["db_schema"]`, red u registry sa `status="starting"` i `managed_by="orchestrator"`, i `OrchestratorError` (ne `RuntimeError`) pri neuspehu. Trenutni kod vraća tuple, upisuje `status="active"` bez `managed_by` (default `static`), baca `RuntimeError` i **ignoriše `procs`** (`app["_father_procs"]` se nikad ne puni → `stop_managed_fathers` nema šta da gasi). Zato 3 testa u tom fajlu padaju | 🔴 Visok | 🔄 **Delimično rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — `spawn_father` sada vraća dict (`father_id`/`api_url`/`db_schema`/`port`) pa `takeover()` više ne puca na `TypeError`; dodat `managed_by="orchestrator"`; `RuntimeError` → `OrchestratorError` (iz `orchestrator.errors`); uklonjena i **dupla definicija** `OrchestratorError` u `health.py` (drugi `except` nije hvatao greške iz `helpers._safe_schema`); `terminate()` pre `communicate()` uz timeout. **Ostaje:** `status="starting"`→`active` tok i `_father_procs` koje test očekuje — test-parity, nije runtime blokada |
| DGR-79 | **`health._ping()` je u `main`-u uvek vraćao `False`** — `async with aiohttp.ClientSession() as http_session:` pa `async with session.get(...)` → `NameError: name 'session' is not defined`, koji `except Exception: return False` guta. Posledica: health loop nikad ne vidi nijednog fathera zdravim, pa je svaki ciklus mogao da pokrene restart/takeover. Popravljeno u WIP-u (`http_session.get`) | 🔴 Visok | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — WIP linija zadržana; dokaz: `_ping` se izvršava bez `NameError` |
| DGR-80 | **Curenje master ključa i HMAC-a u log** — `src/services/clone_plan.py` (instrumentacija u `main`-u): `make_plan_token()` je logovao `logger.warning(f"... master_key={_get_master_key()[:10]}...")`, a `verify_plan_token()` je na mismatch-u logovao **očekivani HMAC digest** (`logger.warning(f"expected={expected}, got={digest}")`) — ko pročita log dobija HMAC za proizvoljno telo, što olakšava krivotvorenje plan-tokena. Uz to je funkcija imala 9 semicolon-izraza i lokalne `import logging` (E702/I001) | 🔴 Visok | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — debug linije obrisane; na mismatch se loguje samo `source`/`target` bez digest-a; `logger` je sada na nivou modula |
| DGR-81 | **3 integraciona test modula se ne mogu ni učitati** — `tests/integration/test_orchestration_flow.py`, `test_publisher_e2e.py`, `test_report_chain.py` rade `from tests.integration.conftest import SqliteDbCfg`, ali `conftest.py` tu klasu **ne definiše** (definisana je u `tests/unit/test_selection.py:14`, `test_publisher_orchestration.py:21`, `test_orchestrator_restart.py:17`, `test_orchestrator_pick.py:18`). Rezultat: `ImportError` pri kolekciji (pre-existing, potvrđeno smoke importom 771 modula pre i posle ruff čistke). Popravka traži odluku gde `SqliteDbCfg` treba da živi (zajednički `tests/conftest.py` ili `tests/helpers.py`) | 🟠 Srednji | ✅ **Rešeno 2026-11-12** — `SqliteDbCfg` preseljen u nov `tests/helpers.py`; `tests/integration/conftest.py` ga re-eksportuje (stari importi rade), a 6 unit fajlova sa duplikatom sada uvozi zajedničku klasu (−54 linije duplikata). Dokaz: sva 3 integraciona modula se učitavaju (`importlib` OK), `pytest` ih kolektuje i izvršava (9 failed / 2 skipped — **pre-existing** problemi samih testova, ranije nevidljivi zbog `ImportError`), smoke import **776 modula → 0 neuspeha** (bilo 3), a 9-fajl unit podskup zadržava **istih 28 padova** (0 novih). |

| DGR-82 | **Debug instrumentacija ostala u `src/`** — `src/services/bot_cloner.py:128` (`print(... form_keys=...)`, `logger.warning(f"clone_request ENTRY: form_keys=...")`, `logger.warning(f"clone_request counts parsed: ...")`), `src/godfather/orchestrator/helpers.py:36-38` (`sys._getframe`, `print` faze migracije), `src/config/__init__.py:114,166,171` (`print` `phase2_migration`, `bot_id`, `config_path`). Sve je već u `HEAD` (pre-existing), ne u ovom WIP-u. Rizik: šum u produkcijskom logu + `form_keys`/`config_path` odlaze u log; nije bezbednosni incident (nema tokena), ali je dug | 🟢 Nizak | ✅ **Rešeno 2026-11-12** — uklonjeni `print`/`logger.warning` iz `clone_request`, `sys._getframe`+`print` iz `_gf_cfg`, `model_post_init` print iz `FeaturesConfig` i oba `load_config` printa; `grep "DEBUG \|_getframe\|form_keys\|counts parsed" src/` → **0 pogodaka**. Dokaz bez regresije: 9-fajl podskup **28 padova, identičan skup** (0 novih), config/crews/web-ui/contract fajlovi **3 failed / 58 passed** — isto kao HEAD snapshot. |

| DGR-65 | **WIP `publish_profile` kreira samo šemu, ne tabele** — `bot_publisher.py` (necommitovano) zove `init_schema(engine, schema)` (`database.py:93-99`, samo `CREATE SCHEMA`), pa `child_session` prebaci `search_path` na praznu šemu i prvi `INSERT` u `owners` padne (`UndefinedTable`). Ispravan obrazac je `clone_plan.ensure_schema()` (`clone_plan.py:26-35`, `init_schema` + `create_all`) | 🔴 Visok | ✅ **Rešeno 2026-11-12 (commit `4ae3a8c`)** — `publish_profile` zove `clone_plan.ensure_schema`; probe: 38 tabela u šemi |
| DGR-66 | **WIP `_safe_schema` izgubio `isascii()` guard** — `orchestrator/helpers.py` (necommitovano) menja `c.isalnum() and c.isascii()` u `c.isalnum() or c == "_"`, pa propušta ne-ASCII alfanumerike u ime šeme; nema ni ograničenja na 63 bajta (PostgreSQL identifikator). Underscore treba dodati **bez** gubljenja `isascii()` | 🟠 Srednji | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — `helpers._safe_schema` sada traži ASCII, dozvoljava `_`, odbija početnu cifru i ime duže od 63 bajta. Dokaz: prihvata `father_ab12`/`frizer_e276ed25`, odbija `ćirilica`, `шоу`, `1bad`, `a;b`, `a-b`, 64×`x` |
| DGR-67 | **Unit testovi padaju na HEAD-u, ne zbog WIP-a** — uporedni run istih 11 fajlova: **36 failed / 27 passed** i na HEAD-u i u radnom stablu. Uzroci: (a) model je dobio `NOT NULL` kolone bez server defaulta (`bot_registry.cross_learning_enabled` i dr.), a testovi ubacuju sirovim SQL-om bez tih kolona → `sqlite3.IntegrityError`; (b) `test_bot_cloner_routes.py:284,309` patch-uje `get_sessionmaker` sa `return_value=AsyncMock()` → `'coroutine' object does not support the asynchronous context manager protocol` (mock bug, ne produkcijski). **Provereno u živoj bazi 2026-11-11:** Postgres kolone **imaju** `column_default` (`cross_learning_enabled`→`true`, `cross_template_enabled`→`false`, `privacy_*`→`true`), dakle **model je taj koji je nepotpun** — nema `server_default`, samo Python `default=` (ne ide u DDL). Ispravka je po jedan `server_default` na 5 kolona (usklađuje `create_all` sa stvarnom šemom), ne prepisivanje testova | 🟠 Srednji | ✅ **Rešeno 2026-11-12 (radno stablo)** — dodat `server_default` na 5 `BotRegistry` kolona (`cross_learning_enabled`/`privacy_kb_propagation`/`privacy_schedule_mining`/`privacy_missing_service`→`true`, `cross_template_enabled`→`false`), pokriveno i za PG i za SQLite DDL. U istom prolazu popravljeni mock bugovi u `tests/unit/test_bot_cloner_routes.py` (7 testova: `_get_sessionmaker_mock`, patch na `bot_cloner.clone_plan.<fn>` umesto sveže uvezanog modula, `_backup_all` mock umesto realnog `pg_dump`, registry guard test). Dokaz: 9-fajl podskup **35 → 28 padova**, samo 7 cloner padova nestalo, **nema novih**; nula `NotNullViolation`/`IntegrityError` u ostatku. Preostalih 28 su nepovezani pre-existing problemi (prazna DB šifra u test env-u, orkestrator test-parity, mock bugovi u publisher/clone testovima) |

| DGR-68 | **Debug `print` u produkcijskom kodu + duplikat ključa** — `bot_cloner.py:126-131` je commitovan `print(..., file=sys.stderr)` („DEBUG clone_request ENTRY") i `logger.warning` istog sadržaja; `bot_publisher.py:140,147` ima dvaput literalni ključ `"fid"` (F601) | 🟢 Nizak | ✅ **Rešeno 2026-11-13 — superseded by DGR-82** — F601 duplikat ključa uklonjen (commit `4ae3a8c`), a svi DEBUG `print`/`logger.warning` iz `bot_cloner`/`helpers`/`config` uklonjeni u DGR-82; `grep "DEBUG \|_getframe\|form_keys\|counts parsed" src/` → 0 pogodaka. |
| DGR-83 | **Mrtav `procs` lanac kroz orkestrator** — `procs: dict | None` provlačio se kroz 4 nivoa (`health.check_all_fathers` → `_attempt_restart` → `_simple_restart` → `spawn_father`) ali ga niko ne čita: shutdown radi HTTP `POST /shutdown`, a pozivaoci (`check_all_fathers` bez argumenata, `bot_publisher.py:106` sa `None, None, None`) ne prosleđuju `procs`. Parametar je samo bio teret i povremen uzrok DGR-44 (pogrešan broj argumenata → `TypeError`). | 🟢 Nizak | ✅ **Rešeno 2026-11-13** — uklonjen `procs` iz `spawn_father`, `_simple_restart`, `_attempt_restart`, `check_all_fathers`; `spawn.py:149-150` (`procs[father_id] = proc`) obrisan; `lifecycle.py` pozivi sa 3 arg. umesto 4. Dokaz: 9+1 fajl podskup **57 passed / 0 failed** (ranije 49), `ruff` čist, integracioni testovi (koji su mock-ovali sa `procs=None`) popravljeni na novi potpis. |
| DGR-84 | **Nedostižan `src/godfather/orchestrator.py` (shim)** — fajl od 39 linija re-eksportovao `pick_father`/`spawn_father`/... za "backward compatibility", ali `importlib.import_module("src.godfather.orchestrator")` vraća **paket** (`orchestrator/__init__.py`) jer Python daje prednost paketu nad modulom. Nijedan `import` ne može da dohvati shim. Ostao je kao noise. | 🟢 Nizak | ✅ **Rešeno 2026-11-13** — `git rm src/godfather/orchestrator.py`; `__init__.py` je jedini re-export, uklonjen i `asyncio` iz `__all__` (re-export stdlib modula bez veze). |
| DGR-85 | **`tests/unit/test_spawn_father.py` — test potpisa, ne ponašanja** — 2 testa (`params == [...]`, `procs.default is None`) validiraju samo `inspect.signature`. Ako se potpis promeni (kao u DGR-83), test mora da ide; ne daje pouzdanost. | 🟢 Nizak | ✅ **Rešeno 2026-11-13** — `git rm tests/unit/test_spawn_father.py`; integracioni testovi `test_orchestration_flow.py` popravljeni na novi potpis (`failing_spawn(db_cfg, father_id=None, schema_name=None, port=None)`). |
| DGR-86 | **`test_orchestrator_edge_cases.py` patchovao paket, ne prave module** — `monkeypatch.setattr(orch, "_wait_healthy" ...)`, `orch._free_port`, `orch.get_sessionmaker`, `orch._gf_cfg`, `orch.asyncio` — sve no-op na re-export paketu. Pravi moduli (`spawn_mod`, `selection_mod`) nisu patcheovani → testovi nisu verifikovali ponašanje, već su going through right code path by accident. | 🟠 Srednji | ✅ **Rešeno 2026-11-13** — uvozi `selection_mod`, `spawn_mod`; patchuje `_gf_cfg` na `selection_mod`, `_wait_healthy`/`get_sessionmaker` na `spawn_mod`, `_free_port` na `selection_mod`; dodan `asyncio` import za direktni patch `asyncio.create_subprocess_exec`; `_safe_schema` importuje `OrchestratorError` na vrhu modula (stabilan identitet posle purge). Dokaz: 3 padajuća testa sada **prolaze**, 9+1 fajl podskup **57 passed / 0 failed**. |
| DGR-69 | **Baza nije pod systemd-om, a botovi jesu** — `postgres` je podman container sa `restart: always`, ali ga posle restarta WSL-a niko ne podiže; `godfather-bot`/`father-bot`/`child-bot@` su `enabled` i kreću prvi → `asyncpg` `TimeoutError` i `StartLimitBurst=3` ih ostavi u `failed`. Danas se to i dogodilo (16:49). Rešenje: systemd unit za bazu (ili `podman generate systemd`) + `After=`/`Requires=` na botovima, ili `ExecStartPre` koji čeka 5432 | 🟠 Srednji | ✅ **Rešeno 2026-11-12 (primenjeno)** — kreiran i **enable-ovan** `~/.config/systemd/user/postgres-moj-bot.service` (`Type=oneshot`, `RemainAfterExit=yes`, `ExecStart=/usr/bin/podman start moj_bot_sistem_postgres_1`, `ExecStartPost` čeka `pg_isready` do 60 s, `ExecStop=podman stop -t 30`, `After=network-online.target podman.socket`, `WantedBy=default.target`). U `father-bot`/`godfather-bot`/`child-bot@` dodato `After=… postgres-moj-bot.service` + `Requires=postgres-moj-bot.service` + `ExecStartPre` koji čeka 5432. Dokaz (testiran redosled): botovi i unit ugašeni → kontejner `Exited`, `pg_isready` rc=2 → `systemctl --user start father-bot godfather-bot` sam podigao bazu (`Up 13 seconds`), oba bota `active`, `/health` 200/200, `check_system.sh` **8 PASS / 0 FAIL**. Backup starih unit-a: `~/.config/systemd-backup-20261112-222701`. Napomena: `restart: always` na kontejneru je zadržan (nije se sukobljavao — `podman stop` označi kontejner kao zaustavljen); `podman-restart.service` ostaje `disabled`. |
| DGR-70 | **WIP `security.py` tiho izvodi ključ iz bilo kog stringa** — `_get_master_key()` (necommitovano) umesto `RuntimeError` sada radi `SHA-256(raw)` za sve što nije 64-hex. `.env` već ima validan 64-hex ključ, pa je promena nepotrebna; pogrešno podešen ključ više ne pada odmah, nego se tokeni „uspešno" enkriptuju drugim ključem i decrypt puca kasnije. Preporuka: vratiti fail-fast; ako treba passphrase, uvesti eksplicitan `BOT_MASTER_KEY_PASSPHRASE` + dokumentovan KDF | 🟠 Srednji | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — SHA-256 fallback uklonjen; `_get_master_key()` sada traži tačno 64 hex znaka i inače baca `RuntimeError` sa uputstvom za generisanje. Dokaz: round-trip `encrypt_token`/`decrypt_token` prolazi, `"abc"`/`"z"*64`/`"0"*63`/prazan env odbijeni |
| DGR-71 | **`models/father/__init__.py` import-time hack** — necommitovani blok `try: from src.models.father import utils; utils.ensure_father_tables(); _father_tables = ...; except Exception: pass` postoji samo da `tests/unit/test_father_multiinstance.py` vidi `fm._father_tables`/`fm._bound_schema`. Radi se na importu, guta sve greške i kopira privatne module atribute (reassign u testu ne menja `utils` global). Ispravno: test da importuje `src.models.father.utils` (koji već ima `rebind_father_schema`, `FATHER_SCHEMA`, `_father_tables`) | 🟠 Srednji | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — blok uklonjen iz `__init__.py`; test importuje `src.models.father.utils as fm` na 3 mesta; `ensure_father_tables()` zadržan u `utils.py`. Dokaz: 6 passed |
| DGR-72 | **WIP Godfather Telegram auto-restart bez testa** — `src/bot/godfather.py` (necommitovano) uvodi `run_polling()` petlju sa rekreiranjem `TGApplication` na grešku. Nema nijednog testa; rizici: dupli `start_polling` ako stara instanca nije ugašena, gubitak `bot_data` (rekreirana aplikacija dobija samo `db_cfg`/`owner_id`), i `CancelledError` putanja koja nije pokrivena. Treba test sa mock aplikacijom pre commita | 🟠 Srednji | ✅ **Rešeno 2026-11-11 (radno stablo, commit `4ae3a8c`)** — napisan `tests/unit/test_godfather_polling_restart.py` (2 testa: graceful cancel + restart posle `initialize()` greške). Testovi **padaju na `HEAD`** (HEAD ne propagira `CancelledError` i ne restartuje), a prolaze sa WIP-om → nije prazan test. Napomena: `bot_data` se pri recreaciji i dalje popunjava samo sa `db_cfg`/`owner_id` — ako neki handler čuva stanje u `bot_data`, ono se gubi; to je svesno prihvaćeno za sada |
| DGR-73 | **Instalirani systemd unit-i se razlikuju od repo verzije; `TELEGRAM_FORCE_IPV4` je mrtav** — `~/.config/systemd/user/*.service` imaju literal `%(ENV_PATH)s` u `PATH` (systemd ga ne resolvuje; radi samo jer je venv prvi), `father-bot` koristi `-c "from src.bot.father import main; main()"` umesto `-m`, a repo `scripts/systemd/*.service` cilja `/opt/moj_bot_sistem` i `User=bot`. Uz to `.env` ima **duplikat** `TELEGRAM_FORCE_IPV4`, a `grep` po `src/` pokazuje da **nijedan kod ne čita tu promenljivu** — WIP IPv4 transport je hardkodovan, ne kontrolisan env-om | 🟢 Nizak | 🟡 **Delimično rešeno 2026-11-12** — `.env` duplikat uklonjen (ostao jedan `true`), `.env.example` dokumentuje flag, a `src/bot/child/main.py` ga sada čita kroz `_force_ipv4_enabled()` (`true/1/yes` → IPv4, `false/0/no/off/""` → bez `local_address` i bez `AF_INET` socket option-a; default `true` = isto ponašanje kao pre). Dokaz: 9 parametara testa u `test_bot_child_main.py`, `ruff` čist, child test set **26 failed / 41 passed / 2 skipped — identičan** HEAD snapshotu (6 padova u `test_bot_child_main.py` je pre-existing). **Dopuna 2026-11-12 (DGR-69):** instalirani unit-i sada imaju ispravan `PATH` (uklonjen literal `%(ENV_PATH)s`) i `After=`/`Requires=` na `postgres-moj-bot.service`. **Ostaje (svesno):** `scripts/systemd/*.service` u repou su za drugi (system-scope `/opt`, `User=bot`) deployment i namerno se ne poklapaju sa user-level instalacijom — ostaju kao primer, ne kao izvor istine |

| DGR-74 | **Child bot nije u `father.bot_registry`** — `frizer_e276ed25.bot_registry` ima red (`frizer-e276ed25`, `active`), ali `father.bot_registry` nema nijedan stvarni bot (samo `test-*`). Father zato ne nadzire child kroz registry (`health.py`, `/api/bots`), a `create_bot` bi isti `bot_id` video kao slobodan. Legacy drift iz vremena pre `father.bot_registry`; treba migracija/backfill reda sa `father_id='father1'` | 🟠 Srednji | ✅ **Rešeno 2026-11-12 (backfill u živoj bazi)** — `INSERT ... SELECT` iz `frizer_e276ed25.bot_registry` u `father.bot_registry` (`status='active'`, `father_id='father1'`, `ON CONFLICT (bot_id) DO NOTHING`), bez ručnog prepisivanja tokena. Dokaz: `INSERT 0 1` prvi put, `INSERT 0 0` drugi put (idempotentno), `father.bot_registry` sada ima `frizer-e276ed25` sa `father_id=father1`. Uz to je `godfather.father_registry.child_bot_count` za `father1` sinhronizovan sa `3` na `5` (= `count(*)` gde je `status='active' AND is_active`; frizer + 4 test bota — test botovi ga i dalje naduvavaju, ali sada odražava stvarno stanje) |
| DGR-75 | **Ruff dug u repozitorijumu** — `ruff check src tests` = **171 grešaka** (67×W293, 41×F401, 26×I001, 14×F811, 9×E702, 6×F841, 2×F821). WIP fajlovi doprinose 8 (unused `uuid`/`traceback`, import order, trailing whitespace). `F821` u `bot_publisher.py:106` na HEAD-u je pravi bug (vidi DGR-44). Ne treba čistiti sve odjednom; cilj: WIP fajlovi 0, pa postepeno po modulu | 🟢 Nizak | ✅ **Rešeno 2026-11-11 (radno stablo, odluka korisnika „prvo dug, pa commit")** — `ruff check --fix` popravio 127, ručno 31 (E702/I001/F401/F821/W293/F841) → **`ruff check src tests` = „All checks passed!"**; uklonjen i F601 duplikat `"fid"`. Dokaz bez regresije: smoke import 771 modula (ista 3 pre-existing neuspeha, DGR-81) i identičan `diff` padova na 11-file test podskupu. Dopuna: hook pušta `ruff check` nad celim repoom, pa je naknadno `--fix`-ovano i 6 grešaka u 2 alembic migracije → **`ruff check` (repo-wide) = „All checks passed!"**, migracije se učitavaju (`revision` nepromenjen) |
| DGR-76 | **Čišćenje grana/worktree-a/stash-eva** — `.worktrees/bot-registry-fix` i `.worktrees/si5-v2-4-cross-template` su **već merge-ovani** u `main` (mogu se ukloniti), a postoje 4 stash-a (`stash@{0}` WIP na `feat/phase2-father-robustness`, `{1}` pre-merge, `{2}` PTB handler shadowing, `{3}` appointment import) — sadržaj **nije pregledan** i ne briše se bez pregleda | 🟢 Nizak | ⏳ **Ostavljeno netaknuto 2026-11-13** — preporuka: NE briši worktree foldere niti drop stash-eve bez `git stash pop` + pregled. Uncommitted izmene u worktree-ima (5+5 fajlova) i stash sadržaj (phase2 robustnost, handler shadowing fix, appointment import) verovatno imaju vrednost koju main nema. Ako se ikad radi: (1) `git stash push` u svakom worktree, (2) `git worktree remove`, (3) `git stash pop` po jedan u main-u + commit/odluka. |
| DGR-77 | **`BotConfig.token` vraća ciphertext — svaki child bot kreiran kroz `create_bot` ne može da se pokrene** — `src/config/__init__.py:87-95` ima placeholder: `# For now, return the encrypted token (placeholder)` → `return self.token_encrypted`. `create_config` (`scripts/create_bot.py`) upisuje `token_encrypted = encrypt_token(token)` (AES-GCM hex), pa `build_app()` prosleđuje **ciphertext** Telegramu → `telegram.error.InvalidToken`. Potvrđeno 2026-11-11 na `frizer-e276ed25`: token len 148, hex, bez `:`; `decrypt` se nigde ne poziva. Popravka: `decrypt_token(self.token_encrypted)` + legacy fallback ako vrednost već sadrži `:` (plaintext token). Uzrok je i što je ranije radio samo bot sa plaintext tokenom u configu | 🔴 Visok | ✅ **Rešeno 2026-11-11 (commit `4ae3a8c`)** — `BotConfig.token` sada vraća `decrypt_token()` za hex, a plaintext token sa `:` propušta kao legacy; verifikovano: `frizer-e276ed25` dekriptuje u token len 46 sa `:`. Time je DGR-77 zatvoren, ali se otkrio **DGR-78** |
| DGR-78 | **Token child bota `frizer-e276ed25` je odbijen od Telegrama (`InvalidToken: Unauthorized`)** — posle ispravnog dekriptovanja Telegram vraća `Unauthorized` za `8855637769:<redacted>` (token je u međuvremenu **revokovan/obrisan** kod BotFather-a, ili pripada obrisanom botu). Posledica: `child-bot@frizer-e276ed25.service` pada posle ~7 s, 3 pokušaja → `failed`. **Ne može se rešiti u kodu** — potreban novi token od korisnika (BotFather → `/mybots` → API Token → Revoke) i ponovni `create_config`/upis `token_encrypted`. | 🔴 Visok | ✅ **Rešeno 2026-11-13** — dobijen novi token (`8901079767:<redacted>`) od BotFather-a, upisan kroz `scripts/update_bot_token.py` sa `--restart`. Dodatno otklonjen **asyncio event loop conflict** u `src/bot/child/main.py` (uklonjen `asyncio.run(init_schema)` iz `build_app()` — schema se radi u `_on_startup`). Child bot **active (running)**, svi taskovi pokrenuti (health server 8100, reminders, no-show, daily report, questions, event flush). |
| DGR-87 | **Ikone u menijima: ⚙️ Podešavanja → ⚙️ Sistemsko → 💳 Online plaćanje i ⚙️ Podešavanja u Sistemskom** — `online_placanje` i `setup` (mapira se na `podesavanje`) command-i nisu imali mape u `_LABEL_KEY_BY_COMMAND_ID` i `BUTTON_LABELS`. | 🟢 Nizak | ✅ **Rešeno 2026-11-13** — dodati `online_placanje` i `podesavanje` u `_LABEL_KEY_BY_COMMAND_ID` i `BUTTON_LABELS`. Testiranje u runtime-u je odloženo. |
| DGR-88 | **Ikone u menijima za Klijent i Zaposleni** — ReplyKeyboardMarkup za `client` i `employee` role (MENU_LAYOUT) ne koristi MENU_LABELS sa ikonama. Treba dodati ikone u `MENU_LABELS` za sve akcije u `client` i `employee` layout-u (klijenti, moji_klijenti, oznaci_dolazak, klijent_pretraga, neostvareni_zahtevi, my_schedule, my_appts, my_services, my_profile, book, cancel_apt). | 🟢 Nizak | ✅ **Rešeno 2026-11-14** — dodate ikone u `MENU_LABELS` za sve akcije u `client` i `employee` layout-u. |
| DGR-89 | **REST API za upravljanje child botovima** — nedostajao REST endpoint za kreiranje, listanje, health check, restart i deaktivaciju child botova. Postojala samo web forma `/create-bot`. | 🔴 Visok | ✅ **Rešeno 2026-11-14** — implementiran `src/godfather/routes/api_bots.py` sa endpointima: `POST /api/bot`, `GET /api/bots`, `GET /api/bots/{bot_id}`, `GET /api/bots/{bot_id}/health`, `POST /api/bots/{bot_id}/restart`, `DELETE /api/bots/{bot_id}`. Autentifikacija preko `X-API-Key` header. Registrirano u `web_ui.py`. Verifikovano: `POST /api/bot` → 201 Created, `GET /api/bots` → lista botova, `GET /api/bots/{id}/health` → healthy=true. |
| DGR-90 | **spawn_father: race condition pri generisanju father_id** — `spawn_father` generisao slučajne ID-eve bez provere u bazi, što je dovodilo do `UniqueViolationError` pri istovremenim pozivima. | 🔴 Visok | ✅ **Rešeno 2026-11-14** — implementirana `_reserve_father_id` sa atomičkom proverom (`SELECT ... WHERE father_id = :fid OR schema_name = :sch`) unutar transakcije + `INSERT` u istu transakciu. Dodat `name=""` u `FatherRegistry` za taskove iz `bot_publisher`. Verifikovano: `POST /api/bot` → 201 Created bez greške. |

**Šta je verifikovano kao ISPRAVNO** (nije nalaz): `clone_bot` registrovan u `father/routes/__init__.py:10`; rute montirane na obe aplikacije (`father.py:360`, `godfather.py:197`); A24 HMAC (`make_plan_token`/`verify_plan_token`); A26 `_pair_by_name` (`bot_publisher.py:28`); A20 `id_map` izlaz (`bot_publisher.py:255`); 6× 409 guardova; `plan_clone_request -> tuple[dict, int]`; svi moduli se učitavaju bez greške.

**Ispravka ranijeg popisa blokera:** `plan_clone_request` tuple, nedostajući 409 guardovi, A24/A26/A20 — bili su prijavljeni kao blokeri, a **međuvremenu su popravljeni**. DGR-54 (A25 `clone_failed`) je definisan, ali je put do njega slomljen.

## DGR-50 riješeno (2026-10-03) — `tests/postgres/` fixture

Napravljen `tests/postgres/conftest.py` sa izolovanom test bazom:
- `pg_url` (session): odbija produkcijski URL, drop+recreate test bazu jednom po sesiji
- `pg_tables` (function): koje tabele test treba (podrazumijevano `bot_registry`)
- `father_schema`: gradi tražene tabele iz **pravih modela**, `DELETE` cleanup, `dispose` u `finally`
- `bot_master_key`: privremeni validan 64-hex ključ

Provjereno u sva tri režima: produkcijski URL → **odbijeno**, bez URL → **skip**, test baza → **prolazi**; i potvrđeno da i dalje pada na DGR-43. Napomena: `create_all` pokriva tabele, ne kolone — zato se baza rekreira iznova umesto ALTER-a (inače bi obrisana kolona tiho ostala obrisana).
## Zabilježeno 2026-10-03 — konfiguracija i okruženje (trenutno stanje)

**Odluke vlasnika:**
- `bot_id = frizer-novi`, `template = frizer`, `owner_id = 5718409587`, `hosting = client`
- `hosting` je čist metapodatak — kod svuda koristi default `"client"` i nigdje ga ne validira

**Promene u okruženju (nisu u git repozitorijumu):**
- `BOT_MASTER_KEY` regenerisan na 64 hex znaka; stari ključ (32 znaka) nikad nije radio (`security.py:11-13` traži 32 bajta)
- `.env` backup: `/tmp/opencode/env.backup`; `.env` je u `.gitignore` i **ne sme** u commit
- `godfather.father_registry`: `father1` postavljen na `active/true/father/8001` (DGR-45)
- `moj_bot_sistem_postgres_1` (podman) bio `Exited`; podignut sa `podman start`

**Zašto stari bot `frizer-e276ed25` više ne radi:** `BOT_MASTER_KEY` nije sačuvan nigdje, pa se njegov `token_encrypted` (`7eb17c3db0…`) više ne može dekriptovati. Svi botovi kreirani starim ključem trajno su neupotrebljivi — pri prelasku na novi ključ obavezno kreirati novi bot, ne samo mijenjati `.env`.

**Pouka (DGR-43/46):** testovi na SQLite-u nisu dovoljni za ovaj projekat — tipovi i integritet sheme se moraju provjeriti na Postgresu prije smatra bilo šta „provereno".

---

**DGR-19 plan restrukturiranja (kad se izvrši):**

| Linije | Tabela | Akcija | Cilj |
|---|---|---|---|
| `:41-50` | §2.2 Amandmani (A1–A10) | Razlomiti na **podsekcije po kategoriji**: 2.2.1 ispravka usklađivanja (I1–I3), 2.2.2 amandmani (A1–A10). Svaki amandman kao kratak blok: **odluka** / **pasus nadređenog spec-a** / **dokaz** / **obrazloženje** | A6–A10 imaju dokaz u ćeliji od 460+ znakova; prosečni red je nečitljiv u diff-u |
| `:33-35` | §2.1 Usklađenje (I1–I3) | Isto — 3 stavke, svaka kao blok sa **„Zašto nije amandman"** podnaslovom | 462–474 znaka po redu |
| `:56` | §2.3 Kućna pravila | Razdvojiti na dve kolone bez treće: pravilo → primena. Premestiti brojčke detalje (`bot_publisher.py` 235→270) u napomenu ispod | Jedan red nosi 4 fajla + 4 broja |
| `:422` | §8.3 Regresija (F8) | Razdvojiti „šta patch-uje" i „rizik" u zasebne blokove po test fajlu | 233 znaka; tekst je ključan za TDD |

**Kriterijum završetka:** `awk '{ if (length($0)>m) m=length($0) } END { print m }'` daje ≤200
i `grep -cE '.{201,}'` daje 0.

**Ne raditi usput** sa implementacijom I1–I3 ili klona — formatiranje je zaseban korak,
da diff amandmana ostane čitljiv za pregled.

### Dodatni izveštaji (opcioni, uključuju se po potrebi)

| # | Stavka | Prioritet | Status | Opis |
|---|--------|-----------|--------|------|
| RPT-4 | **Service-level analitika** | Srednji | ✅ **Završeno 2026-09-15** (commits `1a94b5a`) | Najtraženiji servisi, prihod po servisu, broj termina po tipu usluge. Komanda: `/izvestaj_usluge [dana]` |
| RPT-5 | **Peak hours / day-of-week** | Srednji | ✅ **Završeno 2026-09-15** (commits `1a94b5a`) | Kad su najčešći termini (po satu i danu u nedelji). Pomoć za planiranje rasporeda. Komanda: `/izvestaj_raspored [dana]` |
| RPT-6 | **Employee performance** | Srednji | ✅ **Završeno 2026-09-15** (commits `1a94b5a`) | Broj termina po zaposlenom, no-show stopa, prihod po zaposlenom. Komanda: `/izvestaj_zaposleni [dana]` |
| RPT-7 | **Client retention trend** | Nizak | 📋 Planirano | Novi vs povratni klijenti kroz vreme, da li se baza širi. Komanda: `/izvestaj_retencija [dana]` |
| RPT-8 | **Conversion funnel** | Srednji | 📋 Planirano | Dolazak → zakazivanje → dolazak na termin → plaćanje. Komanda: `/izvestaj_funnel [dana]` |
| RPT-9 | **Poređenje (trend)** | Nizak | 📋 Planirano | Week-over-week / month-over-month — da li je bolje ili lošije nego pre. Komanda: `/izvestaj_trend [tip]` |


Ostale stavke ispod su **Završeno** (istorija; čuvane radi referenci i commit refs).

---

## Klijenti — ID nije vidljiv kroz meni (UX rupa) — 2026-08-17

**Checklista:** `[x] Klijenti — ID vidljiv kroz meni`
**Zabeleženo:** 2026-08-17
**Prioritet:** PRVI (vlasnik tražio da se reši odmah)
**Status:** Završeno (grane `feat/klijenti-id-meni` merge `d13b1dc`; disambiguation + wizard 2026-08-18, `03af45c`).

**Opis:** Vlasnik kroz meni ne može da sazna Telegram ID klijenta:
- `cmd_my_clients` (`/moji_klijenti`, `src/handlers/client_commands.py:85`) prikazuje samo
  `• Ime — N poseta (cena)` — **bez ID-a**.
- Jedini način da se ID vidi je `cmd_client_search` (`/klijent_pretraga`) koji ispisuje
  `• Ime (@<telegram_id>)` — ali sa `@` prefiksom ispred broja (zbunjujuće).
- `cmd_client` (`/klijent`) u help-u kaže "Uzima: <ime ili id>" ali **prima samo
  numerički telegram ID** (`int(args[0])`, `client_commands.py:42`) — ime vraća
  "ID mora biti broj." Help je netačan.
- `/blokiraj` takođe traži `telegram_id`, a korisnik nema odakle da ga vidi.

**Potebran fix (obim):**
- [x] `/moji_klijenti` prikazati i Telegram ID (kao što pretraga već radi)
- [x] `/klijent` podrška za ime (bez argumenata → interaktivno) ili uskladiti help
- [x] Testovi za novo stanje; ruff čist; ceo suite zelen

---

## Meniji — nelogičnosti u navigaciji i labelima (UX) — 2026-08-17

**Checklista:** `[x] Meniji — nelogičnosti u navigaciji i labelima (UX)`
**Zabeleženo:** 2026-08-17
**Prioritet:** NAKON merge-a (čeka merge grane `klijenti-id-meni`)
**Status:** Auditored 2026-08-17; svi fixevi (1-6) implementirani u grani `feat/vlasnicki-meniji-ux`.

**Opis:** Pregledom svih menija (vlasnik, zaposleni, klijent, `/pomoc`, submenu-ovi)
nađeno 6 nelogičnosti. Redosled = ozbiljnost (1-3 zbunjuju korisnika, 4-6 manje).

**1. Vlasnik — dugme "📅 Predstojeći termini" otvara klijentske komande, ne termine**
- `_termini_keyboard()` (owner_menus.py:32) — dugme "📅 Predstojeći termini" šalje
  `sub:termini` → `handle_owner_submenu_callback` → `_owner_command_keyboard("termini")`,
  a `_OWNER_CATEGORIES["termini"] = ["klijenti"]` (owner_menus.py:13) → otvara listu
  **klijentskih komandi** (Moji klijenti, Klijent, pretraga, označi dolazak, neostvareni
  zahtevi), ne predstojeće termine.
- Pravi predstojeći termini se vide samo kroz "🗓 Kalendar termina" (`calv_appt:open`)
  ili `/pomoc → Termini` (`_owner_appointments_text`).

**2. Vlasnik — "◀️ Nazad" iz Usluge/Izveštaji vodi na Podešavanja, ne na glavni meni**
- `_owner_command_keyboard("usluge")` ima dugme `sub:back:usluge`; handler (handlers.py:228-231):
  ako origin **nije "termini"** → `_owner_podesavanja_keyboard()` (⚙️ Podešavanja).
  Jedino iz "termini" ide korektno nazad; iz "usluge"/"izvestaji" vodi na pogrešno mesto.

**3. Zaposleni — `/pomoc → "📅 Moji termini"` koristi klijentski (cancel) tok**
- guidance.py:266-269 — employee action "appointments" poziva `show_my_appointments`
  (cancel.py:139) koji filtrira `Appointment.client_telegram_id == user.id`. To je tok za
  KLIJENTA; zaposleni u glavnom meniju "📅 Moji termini" (`show_employee_appointments`) vidi
  termine dodeljene njemu. Kroz /pomoc vidi klijentsku (najverovatnije praznu) listu.

**4. Mrtav kod / mrtvi mapinzi**
- `show_owner_services_menu`, `show_owner_settings`, `show_owner_reports`
  (owner_views.py) — u `src/` ih niko ne zove (samo import u handlers.py:18-19 + re-export
  u `src/bot/child/__init__.py`); koriste ih samo testovi (test_menu.py:416-457).
- `_OWNER_CATEGORIES["blokade"] = ["blacklist"]` (owner_menus.py:19) — nema dugmeta koje
  vodi na sekciju "blokade"; blacklist je dostižan kroz "sistemsko".

**5. Duplirani izvori labela (rizik drifta)**
- MENU_LABELS (spec_data.py) i BUTTON_LABELS (ui_labels.py) oba definišu overlapping
  ključeve ("services"/"usluge", "my_appts"/"my_appointments", "book", "cancel"...)
  sa različitim tekstovima istih pojmova (npr. "📋 Usluge" vs "🛠 Usluge").

**6. Klijent /pomoc tekst ne odgovara stvarnoj navigaciji**
- guidance.py:278-281 — `help:client:book` kaže "Pošaljite /start da započnete
  zakazivanje."; `help:client:cancel` kaže "Pošaljite /otkazi". Ali `/otkazi` je **hidden**
  komanda (samo u toku wizard-a), a realno se zakazuje/otkazuje preko menija.

**Potebran fix (obim, za posle merge-a):**
- [x] 1: dugme "Predstojeći termini" povezati sa stvarnim prikazom termina (ili preimenovati
      u nešto što odgovara klijentskim komandama)
- [x] 2: "Nazad" iz svake sekcije voditi na stvarno roditeljsko mesto (glavni meni / termini)
- [x] 3: employee /pomoc "Moji termini" → `show_employee_appointments`
- [x] 4: ukloniti mrtvi kod i `blokade` kategoriju
- [x] 5: uskladiti/objediniti labele (jedan izvor istine)
- [x] 6: uskladiti help tekst sa stvarnom navigacijom
- [x] Testovi za novo stanje; ruff čist; ceo suite zelen

---

## Faza 5 — Preostale stavke

### 1. Online plaćanje — placeholder
**Checklista:** `[x] Online plaćanje — placeholder`
**Opis:** Placeholder/mock za online plaćanje. Klijent vidi opciju "Plati online" pri zakazivanju, ali dobija poruku da funkcionalnost dolazi uskoro.

### 2. Admin panel / Godfather dashboard (spojeno)
**Checklista:** `[ ] Admin panel (ti vidiš sve botove i analitiku)`
**Opis:** Pregled svih botova u sistemu sa analitikom. Ovo se preklapa sa Godfather engine dashboard-om — predlog je da se odmah implementira kao deo Godfather-a, a ne kao zaseban F5 feature.
**Status:** Deo Godfather engine-a — vidi stavku 4 ispod (dashboard + web UI rade).

---

## Faza 6 — Godfather Bot

### 3. Father → Godfather data forward
**Checklista:** `[x] Father → Godfather data forward`
**Opis:** Father Bot šalje aggregated system reports i feature request-e ka Godfather-u (API-first, DB-fallback). HTTP klijent, forwarder logika, background task (3600s), ručni trigger endpointi.
**Implementirano 2026-07-27:**
- `src/services/godfather_client.py` — HTTP klijent sa 3s timeout-om
- `src/services/godfather_forwarder.py` — agregacija, API + DB fallback
- `src/father/routes/forwarder.py` — ručni trigger (auth-om zaštićen)
- `src/bot/father.py` — background task `_godfather_forward_loop`
- `src/database.py` — `get_godfather_sessionmaker()`
- Testovi: 3 (database), 4 (client), 7 (forwarder), 2 (routes) = 16 novih

**Godfather API verifikacija** (2026-07-27):
- ✅ `POST /api/system-report` i `POST /api/feature-request` postoje i rade
- ✅ Data format se poklapa sa onim što forwarder šalje
- ✅ Dashboard (`GET /api/dashboard`), cross-analytics (`GET /api/cross-analytics`), i summary (`GET /api/system-reports/summary`) čitaju iz `SystemReport` i `FeatureRequestLog` tabela
- 🐛 **Bug fix:** `receive_system_report` je pozivao `scalar_one_or_none()` pa `scalar_one()` na istom `Result` objektu (SQLAlchemy ga troši posle prvog poziva). Fix: čuvamo rezultat iz `scalar_one_or_none()` i koristimo ga direktno.
- 47 godfather testova prolazi
- Zatvoren krug: Father forwarder → Godfather API → DB → Dashboard/Analytics

### 4. Godfather engine — dashboard
**Checklista:** `[x] Godfather engine (globalni dashboard)` — ~85% urađeno (verifikovano 2026-08-18).
**Već postoji (prošireno od prvobitnog 45%):**
- `src/godfather/auth.py` — HMAC auth (login + session)
- `src/godfather/services.py` — template listing, system report handling, `propagate_template`
- `src/godfather/routes/bots.py` — list fathers, details, takeover, system-report endpoints
- `src/godfather/routes/auth.py` — dashboard, cross-analytics (`/api/cross-analytics`), system-report-summary
- `src/godfather/routes/settings.py` — feature-request, template, feature-management
- `src/godfather/routes/health.py` + `src/godfather/routes/ai.py`
- `src/godfather/routes/web_ui.py` + `src/godfather/templates/` — **web UI radi**: login, dashboard, fathers, father_detail, templates, features, create_bot, publish_profile, profile_view
- `src/godfather/telegram/` — **Godfather Telegram bot radi**: komande kreiranje bota, publikovanje profila, pregled, toggle_father, propagate; proposal callbacks (approve/edit/reject), feature alerts (`notify_feature_request`)
- `src/services/bot_publisher.py` — `create_bot`, `generate_bot_id`, `publish_profile`, `get_profile`
- `src/godfather/services.py` — `propagate_template`
**Nedostaje (procena ~15%):**
- Pregled child botova kroz Father-e (detalji na father_detail postoje, produbiti)
- Agregacija analitike sa svih Father-a u jedan globalni pogled (?)
- Testovi za web UI flow (pokriveni delom kroz unit, nema UI testa)

### 5. Template management — master template-ovi i propagacija
**Checklista:** `[x] Template management — master template-ovi i propagacija` (~60%)
**Opis:** Godfather čuva master template-e po delatnostima (frizer.toml, zubar.toml...), ažurira ih i propagira izmene na sve Father-e → Child botove.
**Status (verifikovano 2026-08-18):**
- `src/godfather/services.py` — `list_templates`, `load_template`, `propagate_template` (rade)
- web UI: stranica `templates.html` + POST propagacija
- **Fali:** automatska propagacija na sve Father-e (trenutno ručno kroz web UI/comandu), master template repo po delatnostima nije struktuiran u config-u.

### 6. Feature propagation — Godfather → Father → Child
**Checklista:** `[x] Feature propagation — Godfather → Father → Child` (~60%)
**Opis:** Godfather prima FeatureRequest-e agregirane od Father-a, predlaže tebi da dodaš feature, i ako odobriš — propagira kroz hijerarhiju.
**Status (verifikovano 2026-08-18):**
- Father → Godfather FeatureRequest API + DB fallback radi (data forward, stavka 3).
- Godfather Telegram: `notify_feature_request` šalje predlog vlasniku; proposal callbacks (approve/edit/reject) u `src/godfather/telegram/proposal_callbacks.py`.
- Godfather AI (analyst) detektuje content gap (`src/godfather/routes/ai.py` + `src/godfather/analyst`).
- **Fali:** kraj propagacije odobrenog feature-a na Father → Child (trenutno samo predlog + odluka vlasnika).

### 7. Cross-Father analitika i predlozi
**Checklista:** `[x] Cross-Father analitika i predlozi`
**Opis:** "60% child botova u kategoriji 'frizer' ima zahtev za masažom", "Isti klijent blokiran na 2 child bota", template optimizacija.
**Status: [x] Završeno V1 (2026-08-21, grana `feat/f6-7-cross-father-analytics`).** `template` kolona u `feature_request_logs` + Alembic migracija `d8e9f0a1b2c3` sa backfill iz `child_bot_id` prefiksa; receive ruta i forwarder prenose template; SQL agregacija po (template, request_type) sa heuristikom ≥50% (`get_cross_category_analytics`); sekcija "Po kategorijama" sa predlozima na `/features` stranici; refaktor: feature-request funkcije izdvojene u `src/godfather/feature_requests.py` (house-rule ≤400 linija).
- **Ograničenje V1:** denominator = botovi koji su ikad tražili nešto (godfather nema evidenciju svih botova po template-u); tačni denominatori (SystemReport v2) — vidi stavku ispod.
- **Za budućnost:** tačni denominatori po kategoriji, "isti klijent blokiran na N botova" analiza.

### 8. Father Bot orkestracija
**Checklista:** `[x] Father Bot orkestracija (kreiranje, takeover)`
**Opis:** Godfather kreira novog Father-a kad jedan dostigne limit, prati stanje, preuzima ako padne.
**Status: ✅ Završeno 2026-08-25** (commits `5a9d096`, `acfbcf6`, `0083f5d`, `7742753`):
- `pick_father` — izbor fathera pod limitom
- `create_father_config` / `create_godfather_config` u `create_bot.py`
- Health loop, takeover flow i žica u godfather app
- Integration test: limit prelaz na drugog fathera + takeover e2e

### 9. Izvoz izveštaja kao fajl
**Zabeleženo:** 2026-08-22 (predlog vlasnika tokom testiranja godfather Telegram bota)
**Opis:** `/reports` trenutno ispisuje do 100 izveštaja u chat poruci — kod većeg broja redova poruka se deli na više delova (chunking 3900 znakova, commit `fd01954`). Za pregled velikih količina podataka bolje je preuzeti fajl nego listati u četu.
**Predlog rešenja:**
- Opcioni format argument: `/reports <dana> csv` → bot šalje CSV fajl preko Telegram `send_document`
- Zadržati tekstualni pregled za male opsege (npr. do ~20 redova), iznad toga automatski nuditi fajl
- Opciono kasnije: PDF ili link ka `/reports` web UI stranici sa download endpointom
**Status:** Zatvoreno (2026-08-22, grana `feat/f6-9-reports-csv` — `reports_csv.py` modul,
`/reports [dana] [csv]`, auto-dugme "📄 Preuzmi CSV" iznad 20 redova, callback `rep_csv:<dana>`;
spec `2026-08-22-f6-9-reports-csv-export-design.md`).

### 10. Siguran mehanizam za sekrete van git-a
**Zabeleženo:** 2026-08-22 (vlasnikova odluka nakon pitanja o živom Telegram tokenu u `config/config.toml`)
**Opis:** `[godfather].token_encrypted` u `config/config.toml` (git-praćeni fajl) nosi živi token @GRFthrBot u čistom tekstu. Kućni-red hook skenira samo `src/*.py`, pa ga ništa ne štiti od slučajnog commita. Fajl je trenutno namerno nekomitovan.
**Činjenice:**
- Brisanje fajla u novom commitu NE briše sekret iz istorije; pravo brisanje traži prepisivanje istorije (`git filter-repo`/BFG) + force-push + rotaciju tokena
- `load_config()` već ima env override obrazac: `BOT_TOKEN_ENCRYPTED` za `[bot]` sekciju (`src/config.py`); za `[godfather]` ga nema
**Predlog rešenja (F6-10):**
- Dodati `GODFATHER_BOT_TOKEN` / `GODFATHER_OWNER_ID` env fallback u `load_config` po postojećem obrascu
- Živi token u `.env` (git-ignorisano, hook već čuva) ili systemd `Environment=` drop-in
- `config.toml` sa praznim poljem komitovati; dokumentovati setup
- Rotacija tokena kroz @BotFather kad mehanizam bude na mestu (stari token je bio izložen samo lokalno)
**Status:** Zatvoreno (2026-08-22, grana `feat/f6-10-token-env` — `GODFATHER_BOT_TOKEN` env fallback u `load_config`, živi token u `.env`, `config.toml` čist i komitovan; spec `2026-08-22-f6-10-secrets-env-design.md`).

---

## Infrastruktura i kvalitet

### 8. Onboarding — definisati i dovršiti
**Checklista:** `[ ] Onboarding proces` — samo plan/spec, bez implementacije
**Problem:** Obeležen kao ✅ ali sa "delimično" - samo plan i spec postoje.
**Šta fali (samo plan/spec):**
- [ ] Definisan DONE kriterijum
- [ ] Integracija sa create_bot.sh
- [ ] Welcome flow za novog vlasnika
- [ ] Vodič kroz prve korake (dodaj uslugu, raspored, testiraj booking)
**Status:** 📋 Planirano (plan: `2026-08-24-f5-8-onboarding.md`, spec: `2026-07-22-onboarding-flow-design.md`; nema implementacije)

### 9. Deployment skripte za Father i Godfather
**Checklista:** `[x] create_bot.py father/godfather opcija` | `[ ] systemd unit-i u repo` | `[ ] deploy.sh integracija`
**Opis:** Skripte za deployment Father/Godfather botova.
**Status (verifikovano 2026-08-18/25):**
- ✅ `create_bot.py` father/godfather opcija (commit `7742753` — `create_father_config`/`create_godfather_config`)
- ✅ Child: `scripts/deploy.sh <bot-id>` + systemd `child-bot@` template + `create_bot.sh`/`create_bot.py`
- ✅ Father/Godfather: `deploy.sh` podržava sva tri nivoa — `b38ec7b`
- ✅ `setup-system.sh` instalira unit-e + nginx TLS + monitor timer — `3e56317`; runbook — `525e2eb`
- ❌ **repo systemd unit-i** (`scripts/systemd/father-bot.service`, `godfather-bot.service`) — nisu u repo (samo u `~/.config/systemd/user/`)
- **Preostalo:** Dodati systemd unit fajlove u `scripts/systemd/` (nizak prioritet)

### 10. e2e i integration testovi
**Checklista:** `[x] e2e/integration testovi (osnovni)` | `[ ] nastavak (booking flow, child→father→godfather, meni tokovi)`
**Opis:** `tests/e2e/` i `tests/integration/` — ranije prazni (samo `__init__.py`).
**Status (verifikovano 2026-08-18):** više nisu prazni:
- ✅ `tests/e2e/test_frizer_smoke.py` — smoke tok (health, start, usluge, booking, export, zaposleni, import...), auto-skip ako nedostaje DB
- ✅ `tests/integration/test_publisher_e2e.py` — publiciranje profila (bot_publisher), SQLite in-memory
- ✅ `tests/integration/test_frizer_smoke.py` — child → father → godfather komunikacija (commit `6807114`)
- ✅ `tests/e2e/` fixture infra sa shared SQLite sa ATTACH schema (commit `53ffb5a`)
- ❌ **Potrebno (nastavak):**
  - Integration za kompletan booking flow (child → db → .ics → Telegram)
  - e2e za kompletne meni tokove sa pravim Telegram mokom
- Izvršavanje: `pytest tests/e2e/ tests/integration/` → prošlo

### 11. Monitoring
**Opis:** Plan.md poglavlje 8 definiše monitoring (systemd, health check, log rotation), ali nije eksplicitna stavka ni u jednoj fazi.
**Status (verifikovano 2026-08-18/20, Faza E3):**
- ✅ systemd unit-i za sva 3 nivoa rade (vidi P1-2).
- ✅ Health check endpointi postoje: `src/father/routes/health.py`, `src/godfather/routes/health.py` (`28763fc`).
- ✅ `scripts/check_system.sh` — ručna provera (gate), dual-scope user/system (`d146a50`).
- ✅ Alerting: `monitor_alerts.py` sa dedup + Telegram obaveštavanjem (`9105b1b`), systemd timer svakih 5 min (`7304438`), setup `enable --now` (`00ac9bf`).
- ✅ Log rotacija: logovi idu na stderr kroz systemd journal (automatska rotacija); dokumentovano u runbook (`525e2eb`).
- ✅ **Live status dashboard** — SSE endpoint `/dashboard/stream` (commit `d1e5cf5`, plan `ea41af1`)
- ❌ **Dnevni health check izveštaj** (email/poruka sa agregacijom) — nema; timer pokreće alerts samo pri DOWN, nema dnevni summary.
- **Potrebno:**
  - Dnevni summary izveštaj (opciono; nizak prioritet)

### 12. Godfather Telegram bot — token konfiguracija
**Opis:** Godfather Telegram bot (vlasničke komande /dashboard, /fathers, /features, /toggle_father, /propagiraj) postoji (`src/godfather/telegram/`), ali se ne pokreće dok je `[godfather].token_encrypted` prazan u `config/config.toml`. Web API na 8002 radi; Telegram polling ne startuje.
**Status (2026-08-22): ZATVORENO.** Token unešen i migriran u `.env` (`GODFATHER_BOT_TOKEN` env
fallback, F6-10 mehanizam — spec `2026-08-22-f6-10-secrets-env-design.md`). Servis aktivan,
`Application started`, meni komandi registrovan (`getMyCommands` potvrđen). Vlasnik testirao
komande (/father, /reports, /toggle_father, /create_bot, /publish_profile) uz 3 popravke:
`child_bot_count→total_bots`, chunking dugih poruka, formatter fallback za "Nepoznat" template.

### 13. Kalendar u /radni_dan, /neradni_period i /raspored_override
**Zabeleženo:** 2026-08-05
**Opis:** Uključiti postojeći kalendar picker (`src/handlers/calendar.py`, `start_calendar`) u sledeće komande u `src/handlers/schedule_override.py`, da se datum bira klikom umesto ručnog unosa:
- **`/radni_dan`** — kad se pozove bez argumenata, otvoriti kalendar za izbor datuma; zatim upit za vreme (od/do) (danas: traži `<datum> <od> <do>`, greška ako nema argumenata)
- **`/neradni_period`** — kad se pozove bez argumenata, otvoriti kalendar u `mode="range"` (dva izbora: od/do) (danas: traži `<od> <do>`, greška ako nema argumenata)
- **`/raspored_override`** — kad se pozove bez argumenata, otvoriti kalendar za izbor datuma (danas: samo lista izuzetaka)
- Napomena: `/neradni_dan` već ima kalendar (primer za slediti) — `context.user_data["calendar_action"]` + `_handle_calendar_pick`
**Status:** [x] Završeno (komit `0defeca`, 2026-08-05) — kalendar u sve tri komande + `/lista_usluga`
**Potrebno:** ~~(završeno)~~

### 14. Konsolidacija obrade klijent poruka: ClientCrew / fallback / Supervisor
**Zabeleženo:** 2026-08-05
**Problem:** Dve stvari dupliraju (i jedna je mrtva) ideju "prikupljanje poruka + čuvanje pitanja/zahteva + LLM odgovor":
- **`src/father/client_crew.py`** — `ClientCrew.analyze_and_save()` se **nikad ne poziva**; u `_crew_loop` (`src/bot/father.py:192-196`) se samo instancira i loguje "ready" → mrtav/skeleton kod.
- **`src/father/routes/fallback.py`** (`POST /api/fallback`) — stvarno obrađuje klijent poruke: business kontekst, KB lookup, LLM odgovor, `_log_question`, `_save_to_knowledge_base`, `_log_cost`. To je pravi tok.
- **`src/father/supervisor_crew.py`** — dnevna analiza (24h) generiše preporuke LLM-om ali sa **generičkim promptom** koji ne čita nijednu poruku/pitanje/odluku iz baze → kontura.
**Status (verifikovano 2026-08-18):**
- `src/crews/father/monitor.py` sada koristi `analyze_clients` iz `src/crews/father/client_crew.py` (novi modul, LLM preko `father_get_llm`) — novi tok delimično zamenjuje stari.
- Stari `ClientCrew` skeleton (`src/father/client_crew.py`) i `_crew_loop` u `src/bot/father.py` i dalje postoje (instanciraju se, loguju "ready", ne rade analizu).
**Potrebno odlučiti/urađeno:**
- [ ] Obrisati stari mrtvi `ClientCrew` skeleton i `_crew_loop` (ili ih povezati sa monitor/fallback tokom)
- [ ] Dati `SupervisorCrew._generate_recommendations` stvarni kontekst (učitati pitanja, odluke, feature request-e iz baze pre LLM poziva)
- [ ] Razmotriti da li `ClientCrew` treba LLM uopšte — "prikupljanje i čuvanje poruka" ne zahteva LLM; LLM služi za razumevanje/odgovaranje
- [ ] Testovi za novo stanje
- **Status: Završeno (2026-08-20).** Commit: `61eeef2..6e56b58`. Stari `_crew_loop` uklonjen iz
  father background taskova; stari moduli (owner_crew, client_crew, scope_filter, crew_db) i
  5 test fajlova obrisani; regresioni test sprečava povratak. Design:
  `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.

### 15. Pre-commit hook blokira commit kad `ruff` nije na PATH
**Zabeleženo:** 2026-08-18
**Problem:** `.pre-commit-config.yaml` → `scripts/check_house_rules.sh` koristi
`command -v ruff` (check_house_rules.sh:79); ako `ruff` nije globalno na PATH, hook
„kucni-red" pada sa `FAIL Ruff čist (ruff nije instaliran)` i blokira merge. Ruff je
instaliran jedino u `.venv/bin/ruff`.
**Status: [x] Završeno.** `check_house_rules.sh` traži ruff redom: `RUFF_BIN` (env) →
PATH → `.venv/bin/ruff` → `python -m ruff` — `.venv` fallback već postoji (linije 80-91).
Verifikovano 2026-08-20: `git commit` prolazi bez ručnog PATH setup-a.

---

## Faza D — Hibridna komunikacija (nastavak)

### 7. Client metrics u mesečni izveštaj
**Opis:** Integrisati per-bot metriku iz `GET /api/client-metrics` (`clients_with_bookings`, `clients_with_cancellations`, `cancellation_rate`) u `MonthlyReport`/_format_report — vlasnik dobija i broj klijenata sa zakazanim i otkazanim uslugama u Telegram izveštaju.
**Status:** [x] Završeno (2026-08-18, Plan B + Plan C): MonthlyReport kolone (questions, clients_with_bookings/cancellations, cancellation_rate, visited_not_booked) + agregacija u mesečni izveštaj + mesečni presek poruka uz izveštaj.

### 8. Dnevni pregled pitanja (deo spec-a Faza D §9.4)
**Opis:** Dnevni pregled eskaliranih pitanja klijenata (`client_question`/`question_answered` event-i iz Faze C) agregiran po botu, u uniformnom parsabilnom formatu kao `/api/client-metrics`.
**Status:** [x] Završeno (2026-08-18, Faza D Plan C): dnevni pregled pitanja uz dnevni izveštaj + mesečni presek poruka uz mesečni izveštaj. Quiet hours provera — kapija nije dodata na pregled (izveštaj već u 22h); eskalacije i dalje kapijane u questions_loop.

### 9. Client_visit metrika (spec Faza D §9.4)
**Opis:** `client_visit` metrika iz spec-a — broj poseta klijenata po botu, agregacija + izveštaj.
**Status:** [x] Završeno (2026-08-18, Plan A + Plan C): child `client_visit` event pri /start (dedup po danu) + father agregacija `visited_not_booked` + `GET /api/visit-metrics` + metrika u mesečnom izveštaju.


---

---

## [2026-11-17] Code Quality Improvements — Next Iteration Priority

**Izvor:** `reports/2026-11-17-code-quality-analysis.md` + `reports/2026-11-17-code-quality-comparison.md`  
**Status:** 📋 Planirano  
**Prioritet:** **Visok** (sledeća iteracija)  
**Cilj:** Eliminisati tehnički dugov identifikovan u baseline analizi

### Baseline Metrike (Referentne Vrednosti)

| Metrika | Trenutna Vrednost | Cilj (Next Iteration) | Delta |
|---------|-------------------|----------------------|-------|
| Cyclomatic Complexity (avg) | 4.08 (A) | ≤ 4.0 (A) | Maintain |
| Max Cyclomatic Complexity | 35 (E) | ≤ 20 (C) | -15 |
| Maintainability Index | All A | All A | Maintain |
| Dead Code (Vulture) | 16 issues | 0 issues | -16 |
| Pylint Score | 9.35/10 | ≥ 9.5/10 | +0.15 |
| Ciklični Uvozi (R0401) | 70 | 0 | -70 |
| Duplicate Code (R0801) | 207 | < 50 | -157 |
| Import Outside Toplevel (C0415) | 452 | < 100 | -352 |
| Protected Access (W0212) | 80 | < 20 | -60 |

---

### P1 - Critical: Ciklični Uvozi (70 occurrences)

**Najkritičniji Klasteri:**

| Klaster | Moduli | Akcija |
|---------|--------|--------|
| **src.bot.child** | `src.bot.child`, `src.bot.child.main`, `src.bot.child.handlers`, `src.bot.child.startup`, `src.bot.child.utils`, `src.commands.*`, `src.handlers.*` | Uvesti `src.commands.types` / `src.shared` za zajedničke tipove; eliminisati `import src.commands.languages` iz `src.handlers` |
| **src.handlers** | `calendar` ↔ `schedule_override`, `booking` core/utils, `edit` select/submit/change, `bulk_import` core/export/log | Zajednički modul `scheduling_types` za kalendar; flatten booking core/utils; DI za edit |
| **src.godfather.orchestrator** | `orchestrator` ↔ `lifecycle`, `health` → `lifecycle` | Prepraviti zavisnosti (DI ili event bus) |
| **src.father.routes** | `routes` → `fallback`, `outcomes`, `publisher`, `kb_review`, `events` | Centralizovati route registraciju; ukloniti cross-imports |

**Definicija Završenosti (DoD):**
- [ ] `pylint src/ --enable=R0401 --disable=all` vraća 0 grešaka
- [ ] Nema `import src.commands.languages` u `src.handlers.*`
- [ ] `src.handlers.calendar` i `schedule_override` ne uvoze jedan drugog
- [ ] CI gate: `pylint --fail-under=9.0 --enable=R0401`

---

### P2 - High: Duplicate Code (207 occurrences)

| Lokacija | Pattern | Rešenje |
|----------|---------|---------|
| `src.commands.child_specs_*.py` (6 fajlova) | Slične validacije, CRUD operacije | Baza klasa `BaseChildSpec` + helper funkcije u `src.commands.spec_base` |
| `src.handlers.*` | Boilerplate za async session management | Decorator `@with_session` ili context manager |
| `src.crews.father.*` | Slični LLM prompt pattern-i | Template metoda u `BaseCrew` |

**DoD:**
- [ ] `pylint src/ --enable=R0801 --disable=all` vraća < 50 grešaka
- [ ] `child_specs_*.py` refaktorisani na bazi klase

---

### P3 - Medium: Refactor Top 5 Kompleksnih Funkcija

| Funkcija | Fajl | CC | Plan |
|----------|------|----|------|
| `interpret_experiment_result` | `power_agent_interpret.py:16` | 35 (E) | Extract helper funkcije za svaki step evaluacije |
| `apply_proposal` | `selfimprove/apply.py:63` | 27 (D) | Split na `validate_proposal`, `execute_changes`, `verify_result` |
| `ai_monitor_loop` | `crews/father/monitor.py:62` | 26 (D) | Extract `analyze_owner`, `analyze_clients`, `generate_recommendations` |
| `compute_daily_analytics` | `selfimprove/crossbot_analytics.py:24` | 21 (D) | Decompose na agregacije po metrici |
| `build_context_vector` | `selfimprove/bandit_allocator.py:247` | 18 (C) | Extract feature engineering helpers |

**DoD za svaku:**
- [ ] CC ≤ 10 (B ocena)
- [ ] Prolaze svi postojeći testovi
- [ ] Dodati docstring + type hints

---

### P4 - Medium: Dead Code & Import Issues

| Issue | Count | Akcija |
|-------|-------|--------|
| Dead Code (Vulture) | 16 | Ukloniti unused varijable/importove (prefix `_` za exception handler varijable) |
| Import Outside Toplevel (C0415) | 452 | Premestiti lazy imports na toplevel gde je moguće; ostaviti samo za circular dependency breaking |
| Protected Access (W0212) | 80 | Javne metode/properties umesto `_private` pristupa; `@property` gde je potrebno |

**DoD:**
- [ ] `vulture src/ --min-confidence 80` → 0
- [ ] `pylint --enable=C0415,W0212` → < 100 ukupno

---

### CI/CD Quality Gates (Nova)

Dodati u `scripts/ci.sh` i GitHub Actions:

```bash
# Cyclomatic complexity gate (fail if > C)
radon cc src/ --min C --total-average

# Maintainability gate (fail if < B)
radon mi src/ --min B

# Dead code check
vulture src/ --min-confidence 80

# Pylint quality gate (fail if < 9.0)
pylint src/ --fail-under=9.0

# Security scan
bandit -r src/ -ll

# Duplication check
pylint src/ --enable=R0801 --disable=all
```

---

### Napomene
- Ova sekcija se zasniva na: `reports/2026-11-17-code-quality-analysis.md` (puna analiza)
- Komparativni baseline: `reports/2026-11-17-code-quality-comparison.md`
- Test analiza: `reports/2026-11-17-test-analysis-cross-template.md`

---


## Produkcijska spremnost — analiza i priprema za dizajn (2026-08-06)

> Zabeleženo nakon provere stvarnog stanja sistema (ne nagađanja). Sve stavke ispod su
> verifikovane u kodu/okruženju. Za svaku: **zadatak je da se dizajnira i reši pre
> širenja na više botova.** Trenutni status: sistem radi za jedan pilot bot.

### Trenutno stanje (potvrđeno)
- **Radi uživo na ovoj mašini:** father (port 8001), godfather (port 8002), jedan child bot
  (`frizer-e276ed25`) — svi pod systemd user servisima (aktivan+enabled). DB: PostgreSQL 16 u
  kontejneru, `restart: always`, nightly backup (rotacija 14), restore skripta.
- **Testovi:** 2263 zelenih (2026-08-18), coverage ≥90% (per-module gledano), ruff čist,
  house-rules PASS=7, health-score gate, pre-commit. Load-test baseline 1000 botova (Faza B).

### Nalazi (po prioritetu)

**P1 — blokeri za širenje na više botova:**
1. **Schema migracije = dva konkurentna mehanizma (najveći rizik).**
   - Alembic ima migracije, ali i dalje **stale** — npr. `child_bot_questions` migracija
     (`a1b2c3d4e5f6`) nema 8 kolona koje je Faza C dodala modelu
     (client_telegram_id, client_name, normalized_text, context_text, member_json,
     reply_mode, reply_expires_at, answered_to_client_at, reminded_at) — verifikovano 2026-08-18.
   - Pravi mehanizam u runtime-u je `create_all` + guarded `ALTER TABLE ADD COLUMN`
     (`src/bot/child/startup.py:23-47`, `src/bot/father.py:67-91`).
   - Na **svežem** deploymentu `alembic upgrade head` ne bi napravio te kolone; sistem se
     trenutno oslanja na self-heal ALTER-om pri startu.
   - **Zadatak:** jedan izvor istine za šemu + test "sveža instalacija" (prazna DB → migracija → suite zelen).
   - **Status: [x] Završeno (2026-08-18, Faza E1).** Idempotentna alembic migracija
     usklađuje modele sa šemom (`0f21933`), fresh-install + drift testovi (`913056d`),
     generički cleanup sirotih šema (`a16bca6`). 2026-08-20: PG-kompatibilni boolean
     default-i + `test_fresh_install_pg` umesto tihog skip-a (`662d80d`).

2. **Father i godfather nisu pod systemd-om.**
   - Pokrenuti kao manuelni background procesi (`python -m src.bot.godfather`,
     `python -c from src.bot.father import main`); `systemctl --user is-active` ih ne vidi.
   - Child ima template `scripts/systemd/child-bot@.service`; father/godfather nemaju.
   - **Zadatak:** systemd unit-i za sva tri nivoa + restart-on-crash + enable na boot.
   - **Status: [x] Završeno (2026-08-18, verifikovano na runtime-u)** — svi nivoi rade pod systemd-om i
     enabled na boot: `child-bot@frizer-e276ed25.service`, `father-bot.service`, `godfather-bot.service`
     (unit fajlovi u `~/.config/systemd/user/`, `Restart=always`, `StartLimitBurst=3`).
   - **Naknada (2026-08-18, Faza E5):** unit fajlovi dodati u repo `scripts/systemd/`
     (child/father/godfather + monitor-alerts.service/timer) — `d1e036d`. `setup-system.sh`
     ih instalira; runbook dokumentuje (`525e2eb`, `5458276`). `deploy.sh` za sva tri nivoa (`b38ec7b`).

3. **Nema CI.**
   - Postoji samo pre-commit + ručni skriptovi (`scripts/check_house_rules.sh`, `benchmark.sh`).
   - **Zadatak:** CI koji na push pokreće suite + coverage ≥90 + house-rules gate.
   - **Status: [x] Završeno (2026-08-18, Faza E2).** `scripts/ci.sh` single source of truth
     (`43d9834`), e2e BOT_ID iz env (`91f52b8`), GitHub Actions workflow sa PG service
     container (`82248d3`).

**P2 — pouzdanost u stvarnom okruženju:**
4. **Monitoring/alerting** — `check_system.sh` je ručni; nema obaveštenja kad father/godfather padnu.
   Zadatak: uptime alerting + log agregacija. (vidi i stavku 11)
   - **Status: [x] Završeno (2026-08-18, Faza E3).** Health endpoint-i sa DB statusom,
     uptime i verzijom (`28763fc`); alerts monitor sa dedup i Telegram obaveštavanjem
     (`9105b1b`); `check_services` ACTIVE kolona + `--all` (`abad8c6`); systemd timer svakih
     5 min (`7304438`). 2026-08-20: setup omogućava timer `enable --now` (`00ac9bf`),
     dual-scope user/system provera (`d146a50`). Log rotacija kroz journald dokumentovana u runbook (`525e2eb`).
5. **TLS/reverse proxy** — sve na `127.0.0.1` (Tailscale pomenut u setup-system.sh); nema
   nginx/caddy config-a za javni web UI (8002).
   - **Status: [x] Završeno (2026-08-18, Faza E4).** nginx reverse proxy za godfather UI sa
     self-signed TLS (`2e11cd2`); `setup-system.sh` instalira nginx + TLS + monitor timer (`3e56317`).
6. **Ops dokumentacija** — runbook, checklist za novi bot na produkciji, procedura restore-a
   (uključiti systemd deployment father/godfather — vidi P1-2 naknadu).
   - **Status: [x] Završeno (2026-08-18, Faza E5).** Kompletan runbook — deploy, backup,
     restore, troubleshooting, DR (`525e2eb`); ispravljena putanja create_bot.sh (`5458276`);
     DR za monitor-alerts.timer (`00ac9bf`).

**P3 — feature (takođe u backlog-u):**
7. **Faza E — konsolidacija** (spec §9.5): uklanjanje starog stacka/mrtvog koda (npr. ClientCrew),
   auth verifikacija na svim rutama uklj. godfather.
   - **Status: [x] Završeno (2026-08-18/20, Faza E).** Tasks 1-7 (repo hygiene, check_system,
     schema, health, monitor_alerts, timer, runbook). 2026-08-20 PRILOG: `scripts/check_labels.py`
     — provera referenciranih UI labela (dugmad + glavni meni) u house-rules i CI (`499bce9`).
     Napomena: ClientCrew konsolidacija nije deo Faze E — vidi stavku 14.
     - 2026-08-20 FOLLOW-UP (minor cleanup, F5-14): orfan modeli
       `AIInsight`/`AIDecision` uklonjeni (`src/models/father.py`,
       `src/models/__init__.py`); DB tabele `ai_insights`/`ai_decisions`
       zadržane (migracije + `test_alembic.py` ih očekuju). SUPERSEDED-note u
       `docs/crewai-architecture-context.md` i `docs/analiza-komunikacije.md`;
       spec brojke 40→70 kolektovanih. Design:
       `specs/2026-08-20-f5-14-minor-cleanup-ci-design.md`. Commits:
       `684d6b8` (modeli), `fddeaab` (docs note), `1e1cfa3` (spec brojke),
       `f3f5988` (check_labels step u GH Actions ci.yml — paritet sa ci.sh).
       Suite: 2247 passed / 8 skipped, coverage 93.00%, house-rules 8/8 PASS.
8. **Faza D završena**: dnevni pregled pitanja, client metrics u mesečni izveštaj,
   `client_visit` metrika (stavke 7–9 gore) — sve Završeno (Plan A/B/C, 2026-08-18).

### Preporučen redosled
1. P1-1 migracije (jedini tihi rizik — ne primećuje se dok se ne deploy-a na novu mašinu)
2. P1-3 CI
3. P2 (monitoring/alerting → TLS → ops docs; P1-2 systemd je Završeno)
pa P3 (Faza E; Faza D je završena).


---

## Uživo dijagnoza 2026-08-07 — greške otkrivene praćenjem botova

> Sve stavke su potvrđene iz stvarnih logova i procesa (ne pretpostavke). Videti plan
> `docs/superpowers/plans/2026-08-07-bot-stabilnost-fixovi.md`.

### Otkrivene greške

**B1. Godfather — weekly review se nikad ne izvrši (SQL tip greška) — KRITIČNO — ✅ URAĐENO (commit `8321f87`)**
- `src/crews/godfather/db.py:82-83` (`has_weekly_review_run_this_week`): `strftime()` vraća
  string pa upit postaje `timestamptz >= varchar` → `UndefinedFunctionError`/`ProgrammingError`.
- Isti latentni bug na `db.py:95` (`get_decisions_for_weekly_review`, `strftime("%Y-%m-%d")`).
- 43× `Godfather AI loop failed` u logu (05.08. 11:10 → 07.08. 13:44), ~1×/sat. Greška se
  hvata u petlji, proces ne pada, ali weekly review funkcionalno slomljen.
- **Fix:** umesto `strftime()` proslediti `datetime` objekat; isto na obe lokacije.
- **Status:** fiksirano u `8321f87` — obe funkcije koriste `datetime.now(timezone.utc).replace(...)`.
  Test `test_weekly_review_uses_datetime_not_string` + ceo suite zelen (1699 passed).

**B2. Father — Groq rate limit iscrpljen + sync klijent zamrzava HTTP server — VISOK**
- 5.867× `RateLimitError 429` (TPD limit 100k tokena/dan potrošen od starta, `Used 99988/100000`).
- `src/crews/father/config.py:16-35` (`FakeLLM.generate`) koristi sync `Groq` klijent sa
  retry `time.sleep(58)` u async event loop-u → zamrzava aiohttp server ~1 min po retry-ju.
- Već postoji `AsyncGroq` u `src/father/groq_client.py:6` — novi kod u `src/crews/father/`
  ga ne koristi.
- **Fix (dva dela):** (a) preći `FakeLLM.generate` na `AsyncGroq` i `await`-ovati u
  `analyze_owner`/`analyze_clients`; (b) odluka o modelu/tieru (dev tier 100k limit ne
  pokriva svakodnevne analize).
- **Status:** LLM analiza rezervisana preko `FATHER_AI_ENABLED` (default `false`).
  Heurističke provere rade u međuvremenu (vidi design `2026-08-07-heuristic-monitor-loop-design.md`).
  Preostaje: odluka vlasnika o Groq tier-u/modelu kad se LLM ponovo uključi.
   Stari `_crew_loop` u `src/bot/father.py` **uklonjen** (2026-08-20, `00b653b`/`6e56b58`) —
   više ne poziva Groq bezuslovno; `ai_monitor_loop` je jedini crew/insight tok.
   **Povezano:** stavka 14 (ClientCrew/Supervisor konsolidacija) — F5-14 Završeno.

**B3. Child — DNS flaping + father ga smatra "tihim" — SREDNJI (ops)**
- 18× `NetworkError`/16× `ConnectError` (`Temporary failure in name resolution`), 07.08.
   06:33–11:10, plus ranije 06.08. 12:29. Obara polling, reminders i daily report.
- Posledica: father smatra child "tihim" (14× `Silent bot` upozorenje), daily report ne
   stiže od 05.08. 20:00 UTC.
- 2× `Conflict` (05.08. i 06.08.) — moguće je postojao drugi instance istog tokena.
- **Fix (ops, ne kod):** proveriti sistemski DNS/resolver; uveriti se da je samo jedan
   process po tokenu; restart bota.
- **Status: ZATVORENO (08.08.2026).** Restart izvršen na Python 3.12 (Tasks 1-2 migracije
   merged). Sistem migriran na Python 3.12. Supervisor (dnevno/nedeljno/mesečno) aktivan,
   LLM putanja rezervisana iza `FATHER_AI_ENABLED`. Stari father `_crew_loop` (Groq)
   uklonjen (2026-08-20, `00b653b`/`6e56b58`) — `ai_monitor_loop` je jedini tok.

### Povezano (otkriveno pri dijagnozi)
- Child/father/godfather su sada pod systemd user servisima (vidi P1-2 — Završeno).
- `/tmp/bot_*.log` se ne rotiraju — rešeno: logovi idu na stderr kroz systemd journal
  (automatska rotacija); dokumentovano u runbook (vidi stavku 11 monitoring — Završeno).


---

## Napomene

- **Godfather status je pogrešno prikazan u context.md:** piše samo "PostgreSQL modeli", a zapravo ima kompletan HTTP API sa auth-om, rutama i servisima (~85% gotov, vidi stavku 4).
- **Admin panel (F5) i Godfather dashboard (F6) su isti feature** — rade se kao jedno (vidi stavku 2/4).
- **Redosled izvođenja** — P1-1 (migracije), P1-3 (CI), P2 (monitoring, TLS, ops docs), P3 (Faza E)
  su svi Završeno (2026-08-18/20). Preostale otvorene stavke su navedene na vrhu ovog fajla.

### SI-3-v2 Task 1 Follow-up (backlog)
- [ ] **Plan-mandated**: `KnowledgeBase.source_question_id` FK missing from model (cross-metadata FK resolution failure in `c7d8e9f0a1b2`); FK created in migration only. *Requires pre-existing migration chain fix first.*
- [ ] **Plan-mandated**: Test deviates from brief (brief's test uses sync SQLite + missing prerequisite tables); implemented test is functional.
- [x] **Minor**: Add DB-level `CheckConstraint(confidence >= 0.0 AND confidence <= 1.0)` to `ProactiveKBQueue.confidence` and `KnowledgeBase.confidence`
- [x] **Minor**: Extract FK constraint name to constant (avoid duplication in upgrade/downgrade)
- [ ] **Minor**: Test boilerplate cleanup (child schema duplication via raw SQL)

## [2026-09-22] Ruff lint issues — pre-existing technical debt

**Status:** ✅ **Završeno (2026-09-22)**  
**Prioritet:** Srednji (kod quality)  
**Trigger:** Post-test-fix sweep revealed 56 ruff errors across codebase (mostly pre-existing)

### Analiza (56 errors total)

| Rule | Count | Description |
|------|-------|-------------|
| E402 | 18 | Module imports not at top of file |
| F841 | 9 | Unused local variables (`schema`, `schema_arg`, `binding`, `JSON_TYPE`) |
| I001 | 8 | Import blocks un-sorted/un-formatted |
| W291 | 6 | Trailing whitespace |
| F821 | 4 | Undefined name `SqliteDbCfg` |
| W293 | 4 | Blank line with whitespace |
| F811 | 3 | Redefinition (`SqliteDbCfg`, `create_async_engine`, `async_sessionmaker`) |
| F401 | 2 | Unused imports (`sqlalchemy`, `FatherRegistry`) |
| W292 | 1 | No newline at end of file |
| N806 | 1 | Variable `JSON_TYPE` should be lowercase |

### By File (Top Offenders)

| File | Errors | Notes |
|------|--------|-------|
| `tests/integration/conftest.py` | 23 | E402, I001, F811, F821, W293, F401 — intentional E402 for patching order |
| `alembic/versions/*.py` | 15+ | F841, W291, I001, N806, W293, F401 — migration files |
| `tests/integration/test_publisher_e2e.py` | 5 | F821 (SqliteDbCfg undefined), W292 |

### Priority Fixes

1. **HIGH** — `tests/integration/conftest.py` (23 errors): Restructure imports, but may break patching logic for `get_sessionmaker` — ✅ **Završeno (2026-09-22)**
2. **MEDIUM** — Alembic migration files: prefix unused vars with `_`, remove trailing whitespace, fix imports — ✅ **Završeno (2026-09-22)**
3. **MEDIUM** — `tests/integration/test_publisher_e2e.py`: import `SqliteDbCfg` from conftest, add newline at EOF — ✅ **Završeno (2026-09-22)**

### Završeno
- ✅ `tests/integration/conftest.py` — uklonjen duplikat koda, ispravljen import order, F811/F821/F401/W293, E402 ostaje (namerni za patching)
- ✅ `alembic/versions/*.py` — 8 fajlova ispravljeno: prefiks `_` na neiskorišćene promenljive (`_schema`, `_schema_arg`, `_binding`, `_json_type`), uklonjen trailing whitespace, ispravljen import order, dodan newline at EOF
- ✅ `tests/integration/test_publisher_e2e.py` — dodat import `SqliteDbCfg` iz conftest, dodat newline at EOF
- ✅ Moje 8 izmenjenih fajlova su sada **ruff clean**
- ✅ Svi 25 testova u 5 originalno padajućih test fajlova prolaze

### Notes
- Preostale greške su **pre-existing** i nevezane za moje izmene
- `conftest.py` E402 je namerni (imports unutar fixture-ja za patching `get_sessionmaker` pre modulskih importova)
- Preostale greške su u `alembic/versions/` (starije migracije koje ne vredi refaktorisati) i ostalim test fajlovima koje nisam dirao

## [2026-09-26] Test Isolation Issues — test fixture pollution

**Status:** 📋 Planirano  
**Prioritet:** Srednji (test reliability)  
**Trigger:** Running multiple test files together causes database fixture pollution

### Problem
Running multiple test files together (e.g., `test_orchestrator_restart.py` + `test_orchestrator_edge_cases.py`) causes database fixture pollution - tests that pass individually fail when run together.

### Root Cause
- SQLite ATTACH DATABASE fixtures are not properly isolated between test files
- Global state in `tests/integration/conftest.py` (`_test_db_ctx`) persists across test files
- SQLite in-memory databases with ATTACH DATABASE don't isolate properly across pytest sessions

### Affected Tests
- `tests/unit/test_orchestrator_restart.py` (3 tests)
- `tests/unit/test_orchestrator_edge_cases.py` (7 tests)
- `tests/integration/test_orchestration_flow.py` (some tests)

### Required Fix
- Add proper pytest fixture isolation with `scope="function"` or `scope="session"` with proper cleanup
- Use unique database files per test session
- Add proper teardown in `pytest_configure`/`pytest_unconfigure` or use `pytest_sessionfinish`
- Consider using `--forked` mode for pytest

### Priority
Srednji (blocks reliable CI/CD)

### Status
📋 Planirano

---

## [2026-11-19] Test Infrastructure Overhaul — Mock-to-Real Migration & Dual-DB Strategy

**Izvor:** `reports/2026-11-19-test-infrastructure-analysis.md`  
**Status:** 📋 Planirano  
**Prioritet:** **Visok** (blokira pouzdane regresije)  
**Težina:** ~22h ukupno

### Problem
- **45% testova (160/352 unit)** koristi **samo mockove** — ne hvataju FK greške, migracije, schema mismatch, transakcione greške
- **PostgreSQL vs SQLite** — testovi prolaze na SQLite, puca na PG (JSONB contains, advisory locks, native enums, partitioning)
- **Flakiness** — SQLite fixture pollution, schema stripping, FK resolution greške

### Stavke za Backlog

| ID | Stavka | Prioritet | Težina | Opis |
|----|--------|-----------|--------|------|
| **TEST-INFRA-001** | Convert Mock Tests to Real SQLite | **Visok** | ~8h | Konvertovati 6 kritičnih mock-only test fajlova na real SQLite: `test_botops_anomaly.py`, `test_botops_guidance.py`, `test_cross_template_api.py`, `test_botops_human_queue.py`, `test_botops_client_assist.py`, `test_assignment_cross_template_integration.py` |
| **TEST-INFRA-002** | Fix SQLite Fixture Flakiness | **Visok** | ~4h | Centralizovati fixture u `tests/conftest.py`: schema stripping, FK resolution, JSONB compilation, PG-specific skipovi |
| **TEST-INFRA-003** | Add PostgreSQL-Only Test Suite | **Srednji** | ~6h | Dodati testove za PG-specific features: JSONB `@>` contains, advisory locks, partitioning, native enums |
| **TEST-INFRA-004** | Dual-DB CI Pipeline | **Visok** | ~4h | CI sa dva joba: `test-sqlite` (brzo, svi) + `test-postgres` (PG-only, PG container) |

### Konkretni Test Fajlovi za Konverziju (TEST-INFRA-001)

| Test Fajl | Modul | Mockuje | Ne Testira (pravi DB) |
|-----------|-------|---------|----------------------|
| `test_botops_anomaly.py` | Anomaly Detector | `human_queue`, `db_cfg`, `_get_session`, `BotEvent`, `AiCostLog`, `KnowledgeBase` | Pravi cost spike query, stale KB FK, error rate transakcije |
| `test_botops_guidance.py` | Guidance Engine | `model_router`, `KnowledgeBase` | KB lookup, LLM flow |
| `test_cross_template_api.py` | Cross-Template API | `aggregate_results_cross_template`, `retract_propagated_variant` | Pravi DB upiti, FK cascade |
| `test_botops_human_queue.py` | Human Task Queue | `human_queue` CRUD | Pravi FK, transakcije, Telegram |
| `test_botops_client_assist.py` | Client Assist | `client_assist` flow | Pravi auth, steps, actions |
| `test_assignment_cross_template_integration.py` | Assignment | `get_variant_for_request_cross_template` | Pravi assignment persistence, FK |

### PG-Specific Testovi (TEST-INFRA-003)

| Feature | SQLite | PostgreSQL | Test Tip |
|---------|--------|------------|-----------|
| JSONB `@>` contains | ❌ | ✅ | `@pytest.mark.postgres_only` |
| Advisory locks (`pg_advisory_lock`) | ❌ | ✅ | Concurrency test |
| Native ENUM types | TEXT+CHECK | Native ENUM | Enum comparison test |
| Partitioned tables | ❌ | ✅ | `AiCostLog`, `BotEvent` partitioning |
| JSONB GIN index | ❌ | ✅ | Performance test |
| Native UUID | TEXT | uuid type | ID generisanje |

### CI Pipeline (TEST-INFRA-004)

```yaml
jobs:
  test-sqlite:
    runs-on: ubuntu-latest
    steps:
      - run: scripts/ci.sh sqlite  # svi testovi, ~2-3 min

  test-postgres:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env: { POSTGRES_DB: test, POSTGRES_USER: test, POSTGRES_PASSWORD: test }
    steps:
      - run: scripts/ci.sh postgres  # samo @pytest.mark.postgres_only

  quality-gates:
    needs: [test-sqlite, test-postgres]
    runs-on: ubuntu-latest
    steps:
      - run: radon cc src/ --min C
      - run: vulture src/ --min-confidence 60
      - run: pylint src/ --fail-under=9.0
```

### Reference
- Full Analysis: `reports/2026-11-19-test-infrastructure-analysis.md`
- Code Quality Analysis: `reports/2026-11-17-code-quality-analysis.md`
- Code Quality Plan: `docs/superpowers/plans/2026-11-17-code-quality-implementation-plan.md`

---
---

## [2026-11-20] Complete Project Analysis & Implementation Plan

**Commit:** `6f10d12` (feat(botops): Phase 2 Task 4 - Human Task Queue API + Telegram + SSE)  
**Datum:** 2026-11-20

### Executive Summary

| Metrika | Vrednost | Status |
|---------|----------|--------|
| **Ukupno LOC** | ~55,500 | ✅ |
| **Cyclomatic Complexity (avg)** | 4.07 (A) | ✅ Odlično |
| **Max CC** | 35 (E) - `interpret_experiment_result` | ⚠️ Treba refactor |
| **Pylint Score** | 9.34/10 | ✅ Odlično |
| **Dead Code (Vulture 80%+)** | 16 issues | ✅ Minimalno |
| **Test Coverage** | ~13-17% (unit) | ⚠️ Nisko |
| **Unit Tests** | 2710 passed / 626 failed | 🔴 Kritično |
| **Ciklični uvozi** | 77 (R0401) | 🔴 Visok |

### BotOps Phase 1&2 - PROGRESS

| Task | Commit | Status |
|------|--------|--------|
| Phase 1: Model Router | `eef29e9` | ✅ 4-tier fallback, health, cost tracking |
| Phase 2 Task 1: Guidance Engine | `80561b3` | ✅ Structured fallback + KB update |
| Phase 2 Task 2: Fallback Integration | `80561b3` | ✅ Modified `/api/fallback` |
| Phase 2 Task 3: Anomaly Detector | `7c0a850` | ✅ 6 anomaly types, HumanTask creation |
| Phase 2 Task 4: Human Task Queue API + Telegram + SSE | `6f10d12` | ✅ CRUD, SSE, Telegram notifications |
| Phase 2 Task 5: Client Assist API | `5717317` | ✅ POST /api/client-assist/ask, action buttons, auto-fix |
| Phase 2 Task 6: Integration Tests | `0464400` | ✅ Full fallback flow, anomaly→Telegram, Client Assist, Human Queue |
| Phase 2 Task 7: Config & Startup Update | `01e1dee` | ✅ botops.toml, startup.py, scheduler (anomaly every 10min) |
| Phase 2 Task 8: Cost Dashboard SSE | — | ⏳ **Pending** |

### BotOps Modul - Detaljna Analiza

| Modul | Lines | CC Max | MI | Pylint Issues | Status |
|-------|-------|--------|-----|---------------|--------|
| `model_router.py` | 898 | **28 (D)** | 35.49 | 3 | ⚠️ CC=28 |
| `providers.py` | 13,955 | 15 (C) | 25.92 | **25+** | 🔴 R0917/W0212 |
| `anomaly.py` | 353 | 8 (B) | 38.20 | **12+** | 🔴 C0415/E1121/W0611/R0401 |
| `human_queue.py` | 193 | - | - | 0 | ✅ 5/5 tests PASSED |
| `guidance.py` | 718 | - | 55.93 | 0 | ✅ 5/5 tests PASSED |
| `client_assist.py` | 138 | - | - | 0 | ✅ 5/5 tests PASSED |

### Test Infrastructure - Status

| Kategorija | Fajlova | Status |
|------------|---------|--------|
| **BotOps (svi)** | 31 | ✅ **PASSED** |
| **Calendar / Schedule Override** | 2 | ✅ **Circular import fixed** |
| **Guardrails** | 12 | ✅ **PASSED** |
| **Cross-Template API/Analysis/Scheduler** | 8 | ✅ **PASSED** |
| **Experiment** | 6 failed | ❌ **FAILED** |
| **Assignment** | 6 failed | ❌ **FAILED** |
| **Cross-Template Experiment** | 9 errors | ❌ **FAILED** |

### Global Test Suite

| Metrika | Vrednost |
|---------|----------|
| Ukupno testova | 3,345 |
| Passed | 2,710 |
| Failed | 626 |
| Errors | 163 |

### Tehnički Dugo - Prioriteti

| Prioritet | Issue | Težina |
|-----------|-------|--------|
| **P1** | Ciklični uvozi (79 R0401) | 18h |
| **P1** | Failed testovi (Experiment, Assignment, Cross-Template) | 16h |
| **P1** | Providers.py R0917/W0212 (25+ issues) | 12h |
| **P2** | Anomaly.py C0415/E1121/W0611/R0401 | 8h |
| **P2** | Model Router CC=28 | 4h |
| **P3** | Duplicate code (207 R0801) | 12h |
| **P3** | Lazy imports (471 C0415) | 8h |

---

## [2026-11-20] Complete Implementation Plan - 5 Sprintova

### Sprint 1: P1 - Ciklični Uvozi + BotOps Fixes (18h)

| Task | Opis | Vreme |
|------|------|-------|
| S1-T1 | Raskid `botops.cli` → `botops.model_router` | 2h |
| S1-T2 | Fix `botops.anomaly` 12 C0415 lazy imports | 4h |
| S1-T3 | Fix `botops.anomaly` 2 E1121, 6 W0611, R0401 | 3h |
| S1-T4 | Raskid `src.bot.child` klaster (shared types) | 4h |
| S1-T5 | Raskid `src.handlers` kalendar/booking | 3h |
| S1-T6 | Verifikacija: `pylint --enable=R0401` = 0 | 2h |

**Ukupno Sprint 1: ~18h**

### Sprint 2: P1 - Failed Testovi + Providers Refactor (22h)

| Task | Opis | Vreme |
|------|------|-------|
| S2-T1 | Fix Experiment testovi (6 failed) | 6h |
| S2-T2 | Fix Assignment testovi (6 failed) | 4h |
| S2-T3 | Fix Cross-Template Experiment (9 errors) | 6h |
| S2-T4 | Refactor `providers.py` - ProviderConfig dataclass (R0917) | 4h |
| S2-T5 | Fix Providers W0212 - public API na providerima | 2h |

**Ukupno Sprint 2: ~22h**

### Sprint 3: P2 - Kompleksne Funkcije + Model Router (14h)

| Task | Opis | Vreme |
|------|------|-------|
| S3-T1 | Refactor `ModelRouter.get_available_model` (CC=28→≤10) | 4h |
| S3-T2 | Refactor `interpret_experiment_result` (CC=35→≤10) | 3h |
| S3-T2 | Refactor `apply_proposal` (CC=27→≤10) | 2h |
| S3-T3 | Refactor `ai_monitor_loop` (CC=26→≤10) | 2h |
| S3-T4 | Refactor `compute_daily_analytics` (CC=21→≤10) | 2h |
| S3-T5 | Verifikacija: `radon cc --min B` prolazi | 2h |

**Ukupno Sprint 3: ~14h**

### Sprint 4: P3 - Dead Code, Imports, Cleanup (11h)

| Task | Opis | Vreme |
|------|------|-------|
| S4-T1 | Vulture fix: 16 (80%+) + 30+ (60% BotOps) | 2h |
| S4-T2 | C0415: Premesti lazy imports (471→<100) | 4h |
| S4-T3 | W0212: Zameni `_private` pristup (80→<20) | 3h |
| S4-T4 | Verifikacija: `vulture=0`, `pylint C0415/W0212<20` | 2h |

**Ukupno Sprint 4: ~11h**

### Sprint 5: CI/CD Quality Gates (4h)

| Task | Opis | Vreme |
|------|------|-------|
| S5-T1 | Dodaj quality gates u `scripts/ci.sh` | 1h |
| S5-T2 | GitHub Actions workflow (SQLite + PG) | 2h |
| S5-T3 | BotOps-specific checkovi u CI | 1h |

**Ukupno Sprint 5: ~4h**

### Ukupno: ~69h (8-9 radnih dana)

### DoD po Sprintovima

| Sprint | DoD |
|--------|-----|
| Sprint 1 | `pylint --enable=R0401` = 0, nema `botops.cli` → `model_router` import, `anomaly.py` clean |
| Sprint 2 | Svi Experiment/Assignment/Cross-Template testovi prolaze, `providers.py` clean |
| Sprint 3 | `radon cc --min B` prolazi, Top 6 funkcija CC ≤ 10 |
| Sprint 4 | `vulture=0`, `pylint C0415/W0212` < 20 |
| Sprint 5 | CI pipeline sa 2 joba (SQLite + PG), quality gates u `scripts/ci.sh` |

ENDOFSECTION



## [2026-09-14] SI-6/7 Future Enhancements (Post-MVP) — dodato iz Design Gap Review

Sve ove stavke su **Post-MVP** (ne blokiraju v1 MVP). Mapirane su iz specifikacije §7 Future Enhancements.

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| SI-6/7-v1-6 | Eval gate metrics (Prometheus) | Visok | 📋 Planirano |
| SI-6/7-v1-7 | Auto-rollback metrics | Visok | 📋 Planirano |
| SI-6/7-v1-8 | LLM judge cost tracking + budget alerting | Visok | 📋 Planirano |
| SI-6/7-v1-9 | LLM judge fallback (heuristic) | Visok | ⏭️ **Sledeća (2026-09-23)** — čeka na Observability Stack (v1-6/7/8/10/11 + v1-15) |
| SI-6/7-v1-10 | Circuit breaker za LLM judge | Visok | 📋 Planirano |
| SI-6/7-v1-11 | Timeout & retry policy (30s + exp backoff) | Visok | 📋 Planirano |
| SI-6/7-v1-12 | Evaluation history table + audit log | Visok | 📋 Planirano |
| SI-6/7-v1-13 | Human override audit log | Visok | ✅ **Završeno 2026-09-25** (obuhvaćeno u v1-20: `ExperimentEvent` tip `force_approve` / `force_approve_rollback` sa payload audit trail-om; vidljivo u rollback/history preko AMANDMANA A2) |
| SI-6/7-v1-14 | LLM judge rate limiting (token bucket) | Visok | 📋 Planirano |
| SI-6/7-v1-15 | Cost budget alerting | Visok | 📋 Planirano |
| SI-6/7-v1-16 | Rollback history endpoint | Srednji | 📋 Planirano |
| SI-6/7-v1-17 | Golden set versioning + migracija | Srednji | ✅ **Završeno 2026-09-25** (commit `d1c5c95`); regresije (test_eval_gate 4 failed + test_si6_si7_integration 2 errors) **rešene 2026-09-25** u commit-u `e4a7bd0` (schema-less FK registracija + mock version resolve — jezgro: `__table_args__` bez `{"schema": "father"}`) |
| SI-6/7-v1-18 | JSON schema validacija golden set-a | Srednji | ✅ **Završeno 2026-09-15** (`GOLDEN_SET_SCHEMA` + `_validate_golden_set` u `eval_gate.py`, `jsonschema` dependency) |
| SI-6/7-v1-19 | Batch evaluation API | Srednji | ✅ **Završeno 2026-09-25** (commit `f0cebb26`: `evaluate_variant_batch` u `eval_gate.py` + `POST /optimizer/evaluate/batch`; spec `2026-09-25-batch-evaluation-api-design.md`) |
| SI-6/7-v1-20 | Human override (force approve) | Srednji | ✅ **Završeno 2026-09-25** (commit `fadedde`: `force_approve_proposal`/`force_approve_rollback` u `optimizer_ops.py` + `POST /optimizer/proposals/{id}/force-approve` + `POST /optimizer/force-approve/rollback/{variant_id}`; spec `2026-09-25-human-override-force-approve-design.md`; pokriva v1-13 audit log) |
| SI-6/7-v1-21 | Eval score → bandit weight mapping | Srednji | 📋 Planirano |
| SI-6/7-v1-22 | Auto-rollback → bandit state sync | Srednji | 📋 Planirano |
| SI-6/7-v1-23 | Golden set diff tool (CLI/API) | Nizak | 📋 Planirano |
| SI-6/7-v1-24 | Canary evaluation | Nizak | 📋 Planirano |
| SI-6/7-v1-25 | Multi-language golden sets | Nizak | 📋 Planirano |
| SI-6/7-v1-26 | Golden set diff tool (CLI/API) | Nizak | 📋 Planirano |
| SI-6/7-v1-27 | Token usage tracking (cost analytics) | Nizak | 📋 Planirano |

> **Napomena:** Ove stavke **ne blokiraju MVP v1**. MVP ostaje: pre-deploy gate, golden set fixture, API endpoint, auto-rollback cron, config defaults, testovi. Ove stavke su Post-MVP unapređenja.

### SI-6/7-v1-9 LLM judge fallback (heuristic) — odložena (2026-09-23)

**Status:** ⏭️ Sledeća za obradu posle Observability Stack-a  
**Zašto nije uvrštena u Observability Stack dizajn (`2026-09-23-observability-stack-design.md`):**
1. **Drugačija priroda** — jeste funkcionalni sloj (algoritam koji mora proizvesti ocenu ekvivalentnu LLM judge-u), ne ops/infrastruktura (retry/CB/timeout čine judge *dostupnijim*; v1-9 definiše *šta se radi kada je judge nedostupan*).
2. **Zavisnost** — v1-9 se gradi na definisanim semanticškim uslovima iz Observability Stack-a (CB stanja, timeout granice, retry iscrpljenost). Treba prvo da taj stack sleti i stabilizuje se.
3. **Scope creep** — Observability Stack spec već ima 6 velikih komponenti; 7. algoritamska bi povećala plan i površinu pregleda.
4. **Fail-closed je OK** — danas `_judge_response` na grešku vraća `(0, "Failed to parse judge response")` → gate pada na score 0 i blokira variant. To je svesna sigurnosna odluka, ne bug; v1-9 je poboljšanje dostupnosti.

**Šta treba uraditi kada se obrađuje:**
- Definisati heuristički skor (opcije: keyword/completeness heuristika, cosine similar sa zlatnim setom, template coverage) koji zamenjuje LLM ocenu kada je judge nedostupan.
- Odlučiti politiku: fail-closed (blokiraj variant) vs fail-open (heuristički skor + flag `heuristic_used=true`) — **odluka koja se mora doneti** jer menja bezbednosno ponašanje eval gate-a.
- Definisati kako se heuristički skor označava u `EvaluationResult` (pošto je sada u `_persist_evaluation_history`) i da li se računa u gate prolaz.
- Definisati trigger uslove: CB state = open, timeout iscrpljen nakon retry-ja, `DeadlineExceeded`, nema API ključa.
- Test korelacije heuristički skor vs LLM skor na postojećem `golden_sets/booking_v1.json` (quality benchmark pre puštanja).
- **Zavisnost:** čeka na `2026-09-23-observability-stack-design.md` (definisani CB stanja, timeout/retry politike).

## [2026-09-14] SI-6/7-v1-1 Golden-set eval gate — Planiranje

**Status:** 📋 Planirano  
**Prioritet:** Srednji  
**Spec:** `docs/superpowers/specs/2026-09-03-si6-si7-model-selection-selfmod-design.md` §8

### Opis
Implementacija **pre-deploy evaluation gate** — pre nego što varijanta uđe u bandit, pokreće se evaluacija na golden set-u. Ako kvalitet ne zadovolji prag (`eval_quality < min_quality` ILI `eval_latency > max_latency`), varijanta se odbija (weight=0, proposal rejected/kept pending).

### Komponenti koje postoje (iz speca):
- `evaluate_variant(variant, golden_set)` u `src/father/selfimprove/eval_gate.py` ✅
- `_judge_response()` (LLM-as-Judge) u `eval_gate.py` ✅
- `evaluate_and_gate_variant()` u `optimizer_ops.py` ✅
- Poziv u `approve_proposal()` u `optimizer_ops.py` ✅
- Golden set fixture `booking_v1.json` u `tests/fixtures/golden_sets/` ✅
- Config defaults u `optimizer_config.py` (`eval.*`, `auto_rollback.*`) ✅
- Auto-rollback cron registrovan u scheduleru ✅

### Šta fali (Implementation Gaps):
1. **Migracija + Model** — `golden_set` kolona na `OptimizerChangeProposal` modelu + migracija (bloker za persistenciju kog golden set-a je korišćen)
2. **Migracija + Model** — `golden_set` kolone na `ProactiveKBQueue`, `CrossBotReviewQueue` (za praćenje evaluacije KB/review stavki)
3. **Integracija u `approve_proposal`** — poziv `evaluate_and_gate_variant` već implementiran, ali bez persistencije `golden_set` na proposalu
4. **Golden set fixtures** — `tests/fixtures/golden_sets/booking_v1.json` postoji ✅, ali treba validacija šeme
5. **Testovi** — integracioni testovi za pre-deploy gate flow

### Sigurni redosled implementacije:
1. **Migracija + Model** — dodati `golden_set` kolonu na `OptimizerChangeProposal` + `ProactiveKBQueue` + `CrossBotReviewQueue` + migracija (popraviti SQLite batch problem)
2. **Integracija** — u `approve_proposal` sačuvati `p.golden_set` na proposalu (već poziva `evaluate_and_gate_variant`)
3. **Testovi** — integracioni testovi za pre-deploy gate flow
5. **Commit** sa porukom `feat(si6): add golden_set to OptimizerChangeProposal + pre-deploy gate integration`

### Prioritet: Srednji
**Status:** 📋 Planirano


## [2026-09-14] SI-6/7-v1.1 Future-Proofing Extensions (Post-MVP v1.1)

**Opis:** Dodatna unapređenja za Golden-set eval gate koja su **additive only** (ne diramo postojeću strukturu), a značajno poboljšavaju robustnost i buduću održivost. Planirano za **MVP v1.1** (patch release nakon v1.0).

### Unapređenja (iz Design Gap Review §8):

| # | Stavka | Prioritet | Status |
|---|--------|-----------|--------|
| SI-6/7-v1.1.1 | Golden Set Fallback Chain config + logic | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1.1.2 | Golden Set Metadata + Versioning tables | 🟢 Additive only | 📋 Planirano |
| SI-6/7-v1.1.3 | Evaluation History persistence (audit trail) | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1.1.4 | Golden Set fallback chain config + logic | 🟢 Low risk | 📋 Planirano |
| SI-6/7-v1.1.5 | JSON schema validation for golden sets | 🟡 Medium | 📋 Planirano |
| SI-6/7-v1.1.6 | Migration for metadata + evaluation_history tables | 🟢 Additive only | 📋 Planirano |

### Detalji unapređenja:

1. **Golden Set Fallback Chain** — konfigurabilan fallback chain: `template_{template}` → `intent_{intent}` → `global_default`; konfigurisan u `optimizer_config.py` (`golden_set_fallback_chain`, `golden_set_require_exact_match`)

2. **Golden Set Metadata + Versioning** — nova tabela `golden_set_metadata` (name, version, description, tags, author, deprecated_at, is_active); verzionisanje golden set-ova bez prekida evaluacija

3. **Evaluation History (Audit Trail)** — nova tabela `evaluation_history` (experiment_id, variant_id, golden_set_name, golden_set_version, result JSON, passed, evaluated_at, evaluated_by); persistencija u `evaluate_and_gate_variant()`

4. **Golden Set Fallback Chain Config** — konfigurabilan fallback chain u `optimizer_config.py`: `golden_set_fallback_chain` = `["template_{template}", "intent_{intent}", "global_default"]`, `golden_set_require_exact_match` = false

5. **JSON Schema Validation** — validacija golden set fixture pri load-u (`jsonschema` dependency)

6. **Migracija** — nova migracija za `golden_set_metadata` + `evaluation_history` tabele (additive only)

### Procena napora: ~7.5h (može u jednom sprintu)

### Prioritet: Post-MVP (v1.1) — ne blokira v1.0 MVP

---

## CI Stabilizacija i Quality Fixes (2026-11-24)

> Novi tiketi za stabilizaciju CI i poboljšanje kvaliteta koda, identifikovani 2026-11-24.

### 🔴 KRITIČNO (P0) — Blokiraju CI / Produkciju

| # | Ticket | Opis | Prioritet | Očekivano Vreme |
|---|--------|------|-----------|-----------------|
| **T1** | **Napraviti sve nedostajuće Alembic migracije** | 🔴 Kritičan | 4-6h |
| | - `monthly_reports` table | | |
| | - `supervisor_reports` | | |
| | - `father.f_experiments` | | |
| | - `father.f_experiment_variants` | | |
| | - `bot_events` (schema fix) | | |
| | - `bot_registry`, `bot_events` (godfather schema) | | |
| | - `system_reports`, `feature_request_logs`, `father_registry` (godfather) | | |
| **T2** | **Fix `SupervisorReport.__table_args__` schema mismatch** | 🔴 Kritičan | 30 min |
| **T3** | **Fix `test_fresh_install.py` - create all required tables in precreate** | 🔴 Kritičan | 1-2h |
| **T4** | **Fix `test_fresh_install_pg` stamp alembic correctly + drop schema cascade** | 🔴 Kritičan | 1h |
| **T5** | **Fix `test_alembic.py` - table already exists error** | 🔴 Kritičan | 1h |

### 🟠 VISOK (P1) — Blokiraju Development / Quality

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T6** | **Fix Mypy errors (1402 errors)** | 🟠 Visok | 8-16h |
| | - `union-attr` na `Message \| None` | | |
| | - `arg-type` na `MultiDictProxy` | | |
| | - `import-untyped` za redis | | |
| | - `FileField` union-attr | | |
| **T7** | **Fix `SupervisorReport.__table_args__` schema mismatch** | 🟠 Visok | 30 min |
| **T8** | **Fix SQLite test conflicts** (`table f_ai_decisions already exists`) | 🟠 Visok | 2-4h |
| **T9** | **Fix `test_alembic.py` - table already exists error** | 🟠 Visok | 1h |
| **T10** | **Fix `test_fresh_install_pg` stamp alembic correctly** | 🟠 Visok | 1h |

### 🟡 SREDNJI (P2) — Tehnički Dugevi

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T11** | **Fix Mypy errors (preostalih ~1000)** | 🟡 Srednji | 8-16h |
| **T12** | **Refactor `fallback.py` (< 400 lines)** | 🟡 Srednji | 4-8h |
| **T12** | **Refactor `web_ui.py` (< 400 lines)** | 🟡 Srednji | 4-8h |
| **T13** | **Dodati `server_default` na 5 BotRegistry kolona** | 🟡 Srednji | 1h |
| **T14** | **Dodati `server_default` na Boolean kolone** | 🟡 Srednji | 1h |
| **T15** | **Fix DGR-1 (Father setup_routes)** | 🟡 Srednji | 2h |
| **T16** | **Fix DGR-2 (Scheduler task cancel)** | 🟡 Srednji | 2h |
| **T15** | **Fix DGR-6 (schema deklaracija)** | 🟡 Srednji | 2h |

### 🟢 NIZAK (P3) — Nice to Have

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T16** | **Refactor `web_ui.py` (< 400 lines)** | 🟢 Nizak | 4-8h |
| **T17** | **Dokumentacija line-length > 200** | 🟢 Nizak | 2-4h |
| **T18** | **Dead code removal** (`owner_views.py`) | 🟢 Nizak | 1h |
| **T19** | **Import-time hack fix** (`models/father/__init__.py`) | 🟢 Nizak | 1h |

---

## Prioritetizacija i Redosled Izvršavanja

### Faza 1: CI Stabilizacija (Dana 1-2) 🔴
1. **T1** - Napraviti sve nedostajuće Alembic migracije (4-6h)
2. **T2** - Fix `SupervisorReport` schema (30 min)
3. **T3** - Fix `test_fresh_install.py` precreate (1-2h)
4. **T4** - Fix `test_fresh_install_pg` stamp (1h)
5. **T5** - Fix `test_alembic.py` (1h)
6. Push i provera CI

### Faza 2: Core Test Stabilizacija (Dana 3-4) 🟠
6. **T6** - Mypy errors (faza 1: union-attr, arg-type) - 8h
7. **T7** - Fix `SupervisorReport` schema (30 min)
8. **T8** - SQLite test conflicts (2-4h)
9. **T9** - Fix `test_alembic.py`
9. **T10** - Fix `test_fresh_install_pg` stamp

### Faza 3: Type Safety & Code Quality (Dana 5-7) 🟠
10. **T6** - Mypy errors faza 2 (preostalih ~1000)
10. **T13** - Dodati `server_default` na 5 BotRegistry kolona
11. **T14** - Dodati `server_default` na Boolean kolone
11. **T7** - Fix `SupervisorReport` schema (ako još nije)

### Faza 4: Arhitektura & Dugevi (Dana 8-10) 🟡
12. **T8** - SQLite test conflicts
13. **T9** - Fix `test_alembic.py`
13. **T15** - DGR-1 Father setup_routes
14. **T16** - DGR-2 Scheduler task cancel

### Faza 5: Code Quality & Docs (Dana 11-12) 🟢
18. **T12** - Refactor `fallback.py` (< 400 lines)
19. **T13** - Refactor `web_ui.py` (< 400 lines)
20. **T17** - Dokumentacija line-length
21. **T18** - Dead code removal
22. **T19** - Import-time hack fix

---

## Napomene

- **Ukupno procenjeno vreme:** 10-14 dana za sve kritične + visoke prioritete
- **Preporučena strategija:** Prvo CI, pa testovi, pa mypy, pa arhitektura/docs
- **Sledeći korak:** Počni sa T1 (migracije) - 4-6h
