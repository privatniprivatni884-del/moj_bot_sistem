# GATES: refaktor-regresije

> Problem statement i evidencija za regresije uvedene refaktorom `cb93cf6`
> (C1 — split 7 modula u pakete) i nastavljenim u `c333c97` / `dcdc4fa`.
> Sve brojke u ovom fajlu su izmerene, ne procenjene. Izvori su navedeni uz
> svaku tvrdnju. Baseline je `653c028` (poslednji commit pre C1).

OWNS: src/father/selfimprove/eval_gate/, src/father/selfimprove/power_analysis/,
src/father/selfimprove/sequential_test.py, src/father/selfimprove/optimizer_ops.py,
tests/unit/test_power_analysis.py, tests/unit/test_eval_gate.py

Scope: 159 novih test padova uvedenih refaktorom, klasifikovanih i delimično
rešenih. Ne obuhvata 353 nasleđena padova koja postoje i na `653c028`.

---

## Problem

C1 je bio predstavljen kao „refaktor: split oversized modula u pakete". Diff
pokazuje da to nije bilo premestanje: **12 javnih funkcija je obrisano** iz
postojećih modula, a njihove implementacije su u paketima **zamenjene**, ne
premeštene. Pozivači nisu migrirani — adaptiran je samo `design.py`, fajl koji je
sam C1 i napravio.

```
src/father/selfimprove/power_analysis.py   +0 / -6 javnih def
src/father/selfimprove/sequential_test.py   +0 / -4 javnih def
src/father/selfimprove/eval_gate.py        +0 / -1 javni def
src/father/selfimprove/optimizer_ops.py    +0 / -1 javni def
```

Mereno poređenjem sa `653c028`.

## Stanje suite-a

| Revizija | Pokvareni | Izvor |
|---|---|---|
| `653c028` baseline | 353 | 57 failed + 296 errors |
| `dcdc4fa` | 509 | 213 failed + 296 errors |
| `827e995` (sada) | 486 | — |

`[M]` Razlika 509 − 353 = **159 novih padova**, 3 popravljena, 350 nasleđenih
zajedničkih. Nakon `827e995`: **23 popravljena, 0 novih, 136 ostalo.**

> **Upozorenje — suite je nedeterministički.** `test_father_engine.py::
> test_background_tasks_exclude_crew_loop` pao je u jednom pokretanju i prošao
> u sledećem, bez promene koda. Nema `pytest-randomly`, `xdist` ni `pytest-order`,
> pa redosled jeste stabilan — zagađenje je vremenski osetljivo. Zato ukupni
> brojevi imaju marginu od nekoliko padova. **Tačni su brojevi po fajlu.**

## Klasifikacija 136 preostalih padova

`[M]` Svaki fajl pokrenut izolovano i upoređen sa padovima u punom sudu.

### A. Stvarne regresije — padaju i izolovano (92)

| Fajl | Padovi | C1 promenio |
|---|---|---|
| `test_outcomes_dashboard_routes.py` | 16 | — |
| `test_optimizer_ops.py` | 14 | `optimizer_ops.py` −1 def |
| `test_sequential_test_cohort.py` | 10 | `sequential_test.py` −4 def |
| `test_sequential_test.py` | 9 | `sequential_test.py` −4 def |
| `test_outcomes_dashboard.py` | 7 | — |
| `test_crews_weekly_review.py` | 6 | — |
| `test_orchestration_flow.py` | 6 | — |
| `test_orchestrator_spawn.py` | 5 | — |
| `test_eval_gate_integration.py` | 5 | — |
| `test_variant_executor.py` | 4 | — |
| `test_auto_rollback.py` | 4 | — |
| `test_orchestrator_shutdown.py` | 3 | — |
| `test_scheduler_registration.py` | 2 | — |
| `test_abtest_integration.py` | 1 | — |

### B. Žrtve zagađenja — prolaze izolovano (44)

| Fajl | Padovi u sudu | Izolovano |
|---|---|---|
| `test_promotion_state_machine.py` | 27 | **60 passed** |
| `test_golden_set_content_hash.py` | 7 | **14 passed** |
| `test_catalog_reconcile.py` | 5 | **10 passed** |
| `test_model_registry_migration.py` | 3 | **9 passed** |
| `test_father_engine.py` | 1 | **54 passed** |
| `test_catalog_migration.py` | 1 | **14 passed** |

`[I]` Mehanizam zagađenja u klasi B **nije utvrđen**. Pretraga globalnih stanja
u `src/father` vratila je jedan globalni instancer (`llm_router.py:113`) i nula
`post_init` / `startup` / `add_job` / `BackgroundTask` registracija. Sledeći
korak je bisect, ne tvrdnja o mehanizmu.

> Ova podela obara raniju pretpostavku iz sesije da je zagađenje „mala stvar sa
> 2 fajla". Izmereno je 6 fajlova, 44 padova.

## Rešeno, sa dokazanim korenima

- [x] G0: Baseline meren na `653c028` umesto nasleđivanja iz hand-off-a
  CHECK: `git archive 653c028 | tar -x -C /tmp/opencode/baseline && cd /tmp/opencode/baseline && PYTHONPATH=$PWD <venv>/bin/pytest -q --no-cov`
  EVIDENCE: 353 pokvarenih. Validacija uvoza obavezna — venv ima
  `__editable__.moj_bot_sistem-0.1.0.pth` koji pokazuje na radno stablo, pa bez
  `PYTHONPATH` i pokretanja iz baseline cwd-a bi se testirao novi kod.

- [x] G1: `eval_gate` — vraćen monolitni ugovor
  COMMIT: `dcdc4fa`
  EVIDENCE: 53 passed u eval opsegu; obe rute se bind-uju bez mock-a

- [x] G2: `power_analysis` — vraćen ugovor i implementacije
  COMMIT: `827e995`
  KOREN 1: potpisi promenjeni bez migracije pozivalaca → 16 padova.
  Pozivači `abtest_power_api.py`, `power_agent_core.py`,
  `power_agent_interpret.py` nisu migrirani; poslednji traži `method="wald"`
  koji više nije postojao. `agresti_caffo` je bio izgubljen u potpunosti.
  KOREN 2: `sequential_sample_size` preuređen, pozivači ga zovu pozicionno sa
  `fixed_n` → 3 padova.
  KOREN 3: analitičke formule zamenjene hardkodiranim tabelama (Pocock/OBF),
  izbačena validacija `max_looks`/`alpha`, izbačena provera `mde > 0` → 7 padova.
  EVIDENCE: `test_power_analysis.py` 19 failed → 41 passed; ukupno 23 popravljena
  (19 + 2 `test_power_agent` + 2 `test_power_agent_e2e`), 0 novih;
  kućni red PASS=8 FAIL=0; ruff čist

## Metod

Sproveden na dva korena, dva puta potvrđen:

```
[ ] jedan test reprodukovan izolovano
[ ] koren dokazan pre pisanja koda (ne pretpostavljen)
[ ] referentna implementacija pročitana u celini iz 653c028
[ ] fix: pada pre -> prolazi posle
[ ] kućni red
[ ] suite delta: 0 novih padova
[ ] evidencija sa brojkama iz stvarnog pokretanja
```

Povezano sa `docs/superpowers/plans/2026-09-26-si67-v1-4-model-auto-discovery-CHECKLIST.md`:
ima 41 zelenu oznaku. **Nije provereno koliko ih je lažno** — brojanje oznaka
nije dokaz. Za to treba pokrenuti svaki `CHECK:` i uporediti sa `EXPECT:`.

## Preostalo

- [x] G3: `sequential_test` — 19 popravljena
  EVIDENCE: `test_sequential_test.py` 9 failed → 11 passed;
  `test_sequential_test_cohort.py` 10 failed → 14 passed; 0 novih padova
  KOREN 1: `_observed_stat` je čitao polje `z_statistic` koje pozivači ne šalju;
  z se izvodi iz `p_value` po formuli `-_norm_ppf(p/2)`
  KOREN 2: `_validate_config` bacao `ValueError` umesto `SequentialConfigError`
  KOREN 3: `state.look += 1` bez ograničenja na `max_looks` — brojač je rastao
  iznad K, pa je OBF granica `z_crit*sqrt(K/look)` padala i prestala prerano
  KOREN 4: `alpha_spent` računao `1 - _compute_boundary()` umesto
  `1 - _norm_cdf(boundary_z)`; vraćao je `-2.995` za `max_looks=4`, što je
  nemoguće za potrošenu alf-u. Sada `0.0125` = `alpha/4`. KOREN nije pokriven
  ni jednim testom — pronađen poređenjem sa referencom.
  REFERENCA: `653c028:src/father/selfimprove/sequential_test.py`

- [x] G4: `optimizer_ops` — 14 popravljena
  EVIDENCE: `test_optimizer_ops.py` 14 failed → 16 passed; 0 novih padova
  (`test_auto_rollback` 4 i `test_si6_si7_integration` 2 padaju i na `827e995`)
  KOREN: C1 nije premestio ove funkcije nego ih je **predefinisao**. Potpis je
  promenjen, ali i šta funkcija radi: `force_approve_rollback` je radio nad
  *proposalom* umesto *variantom* i nije pisao audit event; `reject_proposal`
  je upisivao u `rejection_reason` umesto da doprinese u `reasoning`;
  `get_rollback_history` je brojao `status='rolled_back'` umesto dva izvora
  (odbijene propozicije + `ExperimentEvent`) i vraćala listu umesto paginiranog
  objekta.
  DOKAZ DA JE NESREĆA: `docs/superpowers/plans/2026-09-25-batch-eval-and-human-override.md`
  specifikuje baš referentnu semantiku, sa imenima testova koja se poklapaju sa
  stvarnim fajlom, i sa AMANDMAN A2 za `get_rollback_history` filter
  (`event_type.in_(("auto_rollback", "force_approve_rollback"))`). Poruka za
  `cb93cf6` ne spominje rollback, force_approve, semantiku ni ugovor — tvrdi da
  je to mehanički split zbog limite od 400 linija. Dizajn je stariji od C1.
  Monolit od 762 linije ne može da se vrati (krši kućni red), pa je ugovor
  prenesen u paket.
  ŽIVI BUG: `routes/optimizer.py:327` je pozivao
  `reject_proposal(_cfg, proposal_id, reviewed_by, reason)` pozicionno, uz
  potpis `(db_cfg, proposal_id, reason, reviewed_by)` — dva argumenta obrnuta.
  Nije pokriven testom jer `test_optimizer_routes.py` mock-uje obe funkcije.

- [ ] G5: Klasa B — bisect zagađivača za 6 žrtvenih fajlova, 44 padova
- [ ] G6: `outcomes_dashboard_routes` (16) + `outcomes_dashboard` (7)
- [ ] G7: PR — grana je 5 commita ispred `main`; ništa nije spojeno

## Van opsega, ali nije provereno

C1 je dirao i `routes/models.py` i `routes/golden_sets.py`, a kolona „C1
promenio: —" u tabeli klase A za `outcomes_dashboard*` nije verifikovana.
Moguće je da i tamo postoji koren. Zahteva `git diff` proveru pre tvrdnje.

## Van opsega

296 nasleđenih errors postoji i na `653c028`. Veće su od svih naših 136 zajedno
i niko ih nije dodirnuo. Dok se ne odluči šta znači „done" kad 296 testova ne
pokreće, nijedna završna tvrdnja nema oslonac. Odluka, ne zadatak.
