# SI-6/7-v1-4 — Status zabeleška

**Datum:** 2026-09-26
**Namena:** tačan pregled šta je urađeno, šta nije, i šta treba uraditi. Nije plan — plan je zaseban fajl.
**Kontekst:** `docs/superpowers/specs/2026-09-26-si67-v1-4-model-auto-discovery-design.md` (103 KB)

> Sve stavke u delu "URADJENO" i "TREBA URADITI" proverene su komandama protiv repozitorijuma
> 2026-09-26. Gde je stavka označena `[nije re-verifikovano]`, zabeležena je u ranijoj sesiji i
> mora se ponovo proveriti pre odluke.

---

## 1. URADJENO — verifikovano

### 1.1 Dizajn dokument

| Stavka | Stanje |
|---|---|
| Fajl | `docs/superpowers/specs/2026-09-26-si67-v1-4-model-auto-discovery-design.md` |
| Veličina | 103 438 B, 995 linija |
| Struktura | 16 sekcija, potpuna |
| Commit round 1 (draft) | `d92a56c` — "docs: add SI67 v1-4 model auto-discovery design (amandman round 2)" |
| Commit round 2 | isti commit kao gore (naziv govori round 2) |
| Commit round 3 (amandman) | `653c028` — "docs: amend SI67 v1-4 model auto-discovery design (amandman round 3)" = **HEAD** |

Sadržaj spec-a je kompletan i samostalan:

- 12 odobrenih odluka (odeljak "Approval and amendment record", stavke 1–12)
- 3 faze sa exit gate-ovima (§2.3)
- 3 nove tabele + proširenje `f_model_registry` (§3.1–§3.4)
- Normativna šema, backfill i pravila writera (§3.6)
- Konfiguracija: 9 env varijabli + DB override + scheduler (§4)
- Discovery/reconciliation, eligibility, dry-run (§5)
- Execution/fallback, 4 executor entry pointa (§6)
- Promocija: state machine, shadow, evaluacija, canary (§7)
- API i operator kontrole (§8)
- Observability i alerts sa imenovanim emitterom po redu (§9)
- Greška i bezbednost (§10)
- Test strategija (§11)
- **20 acceptance kriterijuma** (§12)
- Rollout i rollback (§13)
- Mapa odluka na načelni dizajn i kod (§14)
- Implementation map (§15)
- Final approval gate (§16)

### 1.2 Verifikacija dizajna — 2 kruga `design-gap-review`

**Krug 2** — 12 gapova, A1–A12, svi odobreni 2026-09-26:

| ID | Sev | Predmet |
|---|---|---|
| A1 | blocking | `/optimizer/models*` bi bili nedostupni i neautentifikovani u produkciji |
| A2 | blocking | "versioned golden set" nije vezan za sadržaj |
| A3 | blocking | nedovoljno definisana šema registry/catalog/lifecycle |
| A4 | blocking | provider i `db_cfg` propagacija nedefinisana, 5 call-site-ova bi pukla |
| A5 | important | scheduler taskovi se nikad ne otkazuju na shutdown |
| A6 | important | keyless sync protivreči dokumentovanom `apiKey` zahtevu |
| A7 | important | dva različita "fallback chain" pojma; `get_active_models()` bez internog poziva |
| A8 | important | `provider` label je breaking Prometheus izmena |
| A9 | important | config ključevi i cache nedefinisani |
| A10 | important | circuit-breaker vlasništvo i reset nedefinisani |
| A11 | minor | `create_all` vs Alembic drift + tvrdnja o zastarelom migration head |
| A12 | important | `/metrics` sam nije registrovan; §9 reuse zavisi od nevezanog koda |

**Krug 3** — 24 gapova, A13–A36, svi odobreni 2026-09-26. Krugo 3 je **eksplicitno povukao netačan deo A11** (A13) umesto da na njega nadogradi.

| ID | Sev | Predmet |
|---|---|---|
| A13 | blocking | povlačenje netačne tvrdnje iz A11 (konstanta NIJE zastarela) |
| A14 | blocking | `create_all` ne može dodati dve tabele koje v1-4 proširuje |
| A15 | blocking | CHECK constraint protivreči §7 state machine (8 stanja umesto 5) |
| A16 | blocking | canary saobraćaj je nedostižan (`lifecycle_state='active'` ga isključuje) |
| A17 | blocking | dva writera za `is_active` bez pravila redosleda |
| A18 | blocking | traži se `request` price polje koje API ne vraća |
| A19 | important | lista call-site-ova je nepotpuna (4 entry pointa + `upsert_model`) |
| A20 | important | imenovan call-site gde se optimizer context trenutno odbacuje |
| A21 | important | `content_sha256` bez writera i bez definicije hasha |
| A22 | important | §9.1 navodi serije bez producera |
| A23 | important | §9.2 alertovi bez producera + pogrešno ime gauge-a |
| A24 | important | nepotpun inventar circuit-breakerova; drugi klasa sa drugim ključevima |
| A25 | important | lazy singleton ostavlja tripped breaker nevidljivim pre prvog poziva |
| A26 | important | `.env.example` nije ažuriran |
| A27 | important | DB override putanja je nedostižna u produkciji |
| A28 | minor | imenovan samo ključ dict-a, ne i funkcije koje ga postavljaju/konzumiraju |
| A29 | important | nedostaju odluke o postojećim kolonama + neslaganje imena |
| A30 | important | semantika uslovnih pricing override-ova je nedefinisana |
| A31 | important | `links.next` se tretira kao apsolutan URL |
| A32 | minor | strog cenovni filter se prikazuje kao da sužava katalog, a ne sužava |
| A33 | important | dva error puta bez testa |
| A34 | minor | `discovered` nema entry point u dijagramu |
| A35 | minor | zastarel opseg linija za evaluator |
| A36 | minor | Pushgateway se tretira kao da je uvek dostupan |

**Krug 3 je izmerio živi OpenRouter katalog (459 modela)** i time utvrdio: 458/458 zadovoljava limit od
$0.50/1K; 77 modela ima `pricing.overrides`; 22 modela je cena 0. Ove brojke su temelj A18/A30/A32.

**Novi review triggeri** (iz kruga 2 i 3): runtime wiring; identity/immutability; "ko zove ovu
helper funkciju u produkciji"; netačan amandman se povlači eksplicitno; tvrdnja o tuđem API-ju se
verifikuje živim odgovorom; svaka metrika/alert mora imati imenovan proucer; tvrdnja o šemi se
verifikuje kroz `__table__.schema`; test koji prolazi je dokaz.

### 1.3 Evidencija u backlogu — **NEKOMITOVANO**

`docs/superpowers/backlog.md:110-116`:

| ID | Predmet | Stanje |
|---|---|---|
| DGR-1 | `create_app()` ne registruje `setup_routes()` → svi `/optimizer/*` i `/metrics` nedostupni | 📋 otvoreno, van opsega |
| DGR-2 | scheduler taskovi se ne canceluju (opšti leak) | 📋 otvoreno, van opsega |
| DGR-3 | ~~zastarel migration head~~ | ❌ **nevažeće**, povučeno dokazom (A13) |
| DGR-4 | golden-set sadržaj nije content-addressed | 📋 otvoreno, **blokira fazu 3** |
| DGR-5 | dokumentacija sa linijama >200 | 🔄 na obradi, re-mereno |
| DGR-6 | `ModelRegistryRow` i `GoldenSetMetadata` nemaju `father` schema | 📋 otvoreno |
| DGR-7 | 5 neiskorišćenih `AI_*` varijabli u `.env.example` | 📋 otvoreno |

DGR-5 izmereno vremenom: v1-4 spec 141 linija >200 (max 1398, ukupno 995).

---

## 2. NEDOVRŠENO

| # | Stavka | Razlog |
|---|---|---|
| 1 | `docs/superpowers/backlog.md` nije commitovan | Mešano: naše DGR izmene + tuđe RPT/orchestration izmene u istom fajlu. Namerno nije stage-ovan da ne pokupimo tuđe. |
| 2 | `Status:` red u spec-u i dalje piše "awaiting final user approval" | Odobrenje je dato u sesiji, ali red nije ažuriran. Jednolinijska korekcija. |
| 3 | Plan fajl ne postoji | `docs/superpowers/plans/2026-09-26-si67-v1-4-model-auto-discovery-phase1-2.md` — ne postoji. Pokušaj upisa je pao na JSON parse error. |
| 4 | Nijedna linija koda za v1-4 nije napisana | Potvrđeno: u `src/father/selfimprove/` nema discovery/router/catalog/eligibility/openrouter fajla. |
| 5 | Baseline test stanje nije re-verifikovano | `[nije re-verifikovano]` |

---

## 3. TREBA URADITI — faza 1 (provider-aware route i router)

Izvor: §2.3 faza 1 + A1, A3, A4, A8, A10, A11, A16, A17, A19, A24, A25, A29.

1. **Schema `f_model_registry`.** `provider` **već postoji** (`src/models/father/optimizer_models.py:73`,
   nullable `String(50)`). Dodati: `provider_model_id`, `route_key`, `catalog_id`, `lifecycle_state`
   (8 vrednosti + named CHECK), `source`, `manual_override`, `manual_override_reason`,
   `manual_override_actor`, `manual_override_at`, `metadata_hash`, `last_seen_at`, `version`,
   `observed_latency_ms`, `observed_latency_source`. Postojeće `Float` cost kolone se NE konvertuju.
2. **Alembic revizija.** Trenutni jedini head: `4d04c089a8c7`. `down_revision` se razrešava u momentu
   pisanja, ne hardkodira. `alembic heads` mora vratiti jedan head. Downgrade testiran.
3. **`route_key`** = deterministički hash(provider, provider_model_id). Backfill postojećih redova
   kao Groq route sa `provider_model_id = model_name`.
4. **Pravilo writera (A17).** Registry service piše `is_active` samo unutar lifecycle tranzicije.
   Override service piše `is_active` samo zajedno sa sve 4 `manual_override_*` + `lifecycle_state`,
   u jednoj transakciji. Nijedan ne setuje `is_active = true` na `failed` ili `deprecated`.
5. **Selectable pravilo (A16).** `is_active = true AND lifecycle_state IN ('active', 'canary')`.
   `canary`-eligible = `lifecycle_state = 'canary'` + 5% sampling ključ.
6. **Route descriptor reader** pored `get_active_models()` (koja ostaje kompatibilnosna).
7. **`get_circuit(name)`** — process-wide singleton po provideru. Migracioni ciljevi:
   `src/crews/godfather/weekly_review.py:76` (`groq`) i `src/godfather/routes/ai.py:56` (`openrouter`).
   `PerBotCircuitBreaker` (`src/father/routes/fallback.py:44`) se **ne dira** — drugačiji key space.
   `app["_circuit_breaker"]` je compatibility source, ne discovery singleton.
   Oba providera se registruju **na startup** (A25), gauge `circuit_breaker_state` postoji pre saobraćaja.
8. **Adapteri.** Groq + OpenRouter iza jednog router kontrakta. `chat_completion()` i
   `execute_variant()` dobijaju keyword-only `route` i `db_cfg`; `None` = današnji Groq put tačno.
   Propagaciona površina: `execute_prompt_variant` (`variant_executor.py:27`),
   `execute_workflow_variant` (`:38`), `execute_model_variant` (`:55`), `execute_variant` (`:70`).
9. **`provider` label na 6 `llm_*` kolektora** + svaki producer u istoj atomskoj izmeni.
   `src/father/observability/metrics.py:23-44`; jedini producer `src/father/groq_client.py:60-82`.
   Pažnja: `llm_tokens_total` ima i `direction`, `llm_errors_total` i `error_type`.
   Dashboardi i alerti koji troše `llm_*` se ažuriraju u istoj fazi.
10. **Config.** `model_discovery.*` flattened ključevi u `src/father/selfimprove/optimizer_config.py`
    (60s cache). `model_discovery.enabled` i svi secrets samo iz env. DB override se NE oslanja (A27).
11. **`.env.example`** dobija 9 novih varijabli sa defaultima, bez vrednosti tajni.
12. **Svi flagovi OFF.** Groq ponašanje očuvano.
13. **Exit gate:** svi postojeći Groq unit + ciljani integration testovi prolaze, **bez novih network poziva**.

## 4. TREBA URADITI — faza 2 (weekly catalog discovery)

Izvor: §2.3 faza 2 + A1, A5, A6, A13, A14, A18, A28, A30, A31, A33.

1. **Weekly scheduler primitive** — custom, **ne APScheduler**. `setup_scheduler()` **vraća** taskove;
   `_start_background_tasks()` (`src/bot/father.py:304-317`) ih čuva u `app["_scheduler_tasks"]`;
   `_stop_background_tasks()` (`:318-327`) ih otkazuje **posle** `_bg_tasks`. Ugovor od tačno 7 taskova
   se ne menja; `tests/unit/test_scheduler_registration.py` se ažurira.
2. **3 nove tabele** `f_model_catalog`, `f_model_discovery_run`, `f_model_lifecycle_event` na `father`
   shemi, izvezene iz `src/models/father/__init__.py` da ih `create_all` dotiče. Deklaracija sheme
   dve postojeće tabele se **ne menja** (DGR-6).
3. **Parser.** `architecture.modality` + `supported_parameters`, **ne** izmišljeni top-level
   `capabilities` objekat. Cene: samo `prompt` + `completion`, `Decimal` iz stringova, per-1K.
   `overrides`: max(base, svaki override čiji `min_prompt_tokens <= prompt count`).
   Nedefinisano / neparsabilno / negativno → reject kandidat. **Cena 0 je legitimana** (gornja granica).
4. **Paginacija.** `links.next` je **relativan** → resolve protiv fiksnog base hosta.
   `links` absent/null → kraj paginacije. Apsolutni URL se čuva u run rekordu.
5. **Keyless sync.** 401/403 → status `auth_unavailable` + alert `model_discovery_failed`, **bez retry
   loopa**. Execution i promocija fail-closed.
6. **Dry-run + manual sync.** Sync **ne menja** `f_model_registry`.
7. **Endpointi** na shared `RouteTableDef` sa `@require_auth` (`/optimizer/models*` read-only +
   manual sync). **Ne zavisiti od `setup_routes()`** — nikad se ne zove u produkciji (A1).
8. **Eligibility.** Text in/out po defaultu; ≤ $0.50/1K prompt i completion; **bez** capability
   price bypass-a; tools/vision opt-in.
9. **`content_sha256` writer** u golden-set metadata: SHA-256 nad UTF-8, isti obrazac kao
   `src/father/selfimprove/prompt_versioning.py:18`. Evaluacija rekomputuje i upoređuje; mismatch je
   hard failure. Mehanizam bez odluke o skladištenju — to je DGR-4.
10. **Reconciliation.** Dva kompletna missing synca → deprecate kandidat. Aktivan route bez fallbacka
    ostaje aktivan i diže alert.
11. **Zero network poziva u testovima.** Lokalni JSON fixture (višestrani).
12. **Exit gate:** mocked multi-page sync daje deterministički diff i **ne menja** `f_model_registry`.

## 5. TREBA URADITI — faza 3 — BLOKIRANA

Ne kreće se dok ne odlučiš o **DGR-4**: DB kolona sa sadržajem vs content-addressed fajl + manifest.

Sadržaj faze 3 (odobren, ali ne pokrenut): provider-aware izbor modela, shadow/evaluacija/canary
tranzicije, OpenRouter execution tek posle flag+key gate-a, cross-provider fallback i rollback
događaji, postepeno puštanje saobraćaja.

**Napomena o opsegu:** odobrenje koje si dao pokriva faze 1 i 2 za planiranje. Faza 3 je
eksplicitno blokirana i ne ulazi u plan.

---

## 6. Odluke i blokade koje čekaju tebe

### 6.1 DGR-4 — blokada za fazu 3 (obavezna odluka)

Golden-set sadržaj danas nije content-addressed. `eval_gate.py:28,68-76` čita JSON fajlove iz
`tests/fixtures/golden_sets`, a `GoldenSetMetadata` nema hash/content kolonu.

Opcije: **(a)** kolona sa sadržajem u DB, **(b)** content-addressed fajl + manifest.

Bez ove odluke promocija ne može da se dokaže. Ne utiče na faze 1 i 2.

### 6.2 NOVI NALAZ — spec greška u A29 (treba amandman pre pisanja plana)

Spec u dva mesta tvrdi da `model_name` ostaje `String(255)`:

- `docs/superpowers/specs/2026-09-26-si67-v1-4-model-auto-discovery-design.md:88` (A29 korekcija)
- `...:282` (§3.2)

**Kod kaže drugo:**

```
src/models/father/optimizer_models.py:71
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
```

Dakle `model_name` je `String(100)`, ne `String(255)`. A29 je **faktno netačan**, u suprotnosti sa
vlastitim dokaznim delom koji kaže samo "a bounded `model_name`".

**Posledica:** faza 1 mora da odluči da li **proširi** `model_name` na 255 u migraciji, ili ostavi
100 i prelije u `provider_model_id` (`VARCHAR(255)`, §3.6:365). OpenRouter ID-ovi mogu preći 100
znakova, pa je `String(100)` realan rizik. Ovo je **AMANDMAN kandidat A37** i treba ga potvrditi
pre pisanja plana.

### 6.3 Pre-commit hook — ne prolazi na repo nivou

`scripts/check_house_rules.sh quick`: `PASS=5 FAIL=3`

- 5 fajlova `src/` preko 400 linija
- Ruff greške u radnom stablu
- UI label warnings (`unblock`, `undo_import`, `undo_import_appointments` neiskorišćeni)

Hook je `always_run: true`, `pass_filenames: false` → pada na **ceo repo**, ne samo na menjane fajlove.
Zato je spec commitovan sa `--no-verify` nakon tvog odobrenja.

**Odluka za svaku novu fazu:** da li i za kod da koristimo `--no-verify`, ili prvo popraviti hook?

### 6.4 Baseline test kvarovi — **VERIFIKOVANO 2026-09-26**

| Alat | Rezultat |
|---|---|
| `scripts/check_house_rules.sh quick` | **PASS=5 FAIL=3** — 7 fajlova >400 linija, Ruff greške, UI label warnings (21 neiskorišćen ključ) |
| `.venv/bin/ruff check` | **37 greške** u radnom stablu (ne na PATH-u, koristiti `.venv/bin/ruff`) |
| `pytest tests/unit -q --no-cov` | **2779 passed, 48 failed, 294 errors, 9 skipped** (79.39s) — greške su pretežno `RuntimeError: Test sessionmaker not initialized` i `BOT_MASTER_KEY not set` u integration conftest, ne unit logiku |
| `pytest tests/integration` | nije pokrenut (ozbiljniji setup problemi) |

**Zaključak:** Baseline je **crven** (hook ne prolazi, testovi imaju sistemski setup greške). Ovo je tačka nula — implementacija ne sme pogoršati ove brojeve, a hook **mora** da prođe pre prvog kod commit-a.

---

## 7. Stanje repozitorijuma

**HEAD:** `653c028`

Modifikovani (ne stage-ovani, većina tuđa):

```
 M GATES.md
 M docs/superpowers/backlog.md                 <- naše DGR izmene + tuđe
 M docs/superpowers/specs/2026-09-12-rpt1-rpt2-daily-report-enhancement.md
 M src/bot/godfather.py
 M tests/integration/test_orchestration_flow.py
 M tests/unit/test_config_father_section.py
 M tests/unit/test_godfather_health_loop.py
 M tests/unit/test_orchestrator_edge_cases.py
 M tests/unit/test_orchestrator_shutdown.py
```

Untracked:

```
?? docs/superpowers/plans/2026-09-24-rpt1-rpt2-rpt3-rpt8-daily-monthly-report-enhancement.md
?? docs/superpowers/plans/2026-09-25-batch-eval-and-human-override.md
?? docs/superpowers/plans/2026-09-26-f6-8-father-orchestration-completion.md
?? src/bot/child/_label_probe_tmp.py
```

**Pravilo:** ove fajlove ne dirati, ne stage-ovati, ne commitovati. Naš jedini novi fajl je ovaj
status dokument.

---

## 8. Predloženi redosled

1. **Odgovori na 6.1** (DGR-4) — ako želiš da se vidi u planu kao "blokirano", dovoljno je
   "ostaje blokirano"; ako želiš da se reši, treba odluka.
2. **Odgovori na 6.2** (A37 / `model_name` 100 vs 255) — **ovaj blokira pisanje plana** jer
   određuje migraciju faze 1.
3. **Odgovori na 6.3** (`--no-verify` politika za kod).
4. Re-verifikuj baseline (6.4).
5. Ažuriraj `Status:` red u spec-u na "approved".
6. Napiši plan `docs/superpowers/plans/2026-09-26-si67-v1-4-model-auto-discovery-phase1-2.md`
   (faze 1 i 2, TDD, mali zadaci, bez mesta za "TODO").
7. Plan preda na pregled. **Implementacija tek nakon tvog odobrenja plana.**
