# Human Override (Force Approve) — Design Spec (v1-20)

**Date:** 2026-09-25
**Scope:** SI-6/7-v1-20 (Human override, force approve) + SI-6/7-v1-13 (Human override audit log)
**Status:** Draft → For Review

---

## 1. Overview

Add a force-approve capability: a human can approve a change proposal (variant) bypassing (or overriding) the golden-set eval gate, with a full audit trail and the ability to roll back the override. This is the emergency-release path for hotfixes / manually-tested variants that would otherwise be blocked by a failing gate.

---

## 2. Mapiranje odluka na načelni dizajn (obavezno)

| # | Odluka u ovom spec-u | (a) Načelni dizajn (pasus) | (b) Postojeći kod/uzorak | (c) Obrazloženje |
|---|---|---|---|---|
| 1 | Force approve: bypass eval gate, postavi status=approved | `2026-09-12-...eval-gate-auto-rollback.md` §7.6 "Human-in-the-loop override — Emergency force approve sa audit logom (za hitne hotfix-e)"; Backlog §7.9 `SI-6/7-v1-20` | `optimizer_ops.py::approve_proposal()` — postojeći approve tok koji poziva gate | Direktna implementacija backlog stavke v1-20; force je alternativni put approve-a SA audit zapisom |
| 2 | Audit trail (`ExperimentEvent` + kolone na proposal) | `2026-09-12` §7.3 "Human override audit log — ko je ručno odobrio variant koji je pao evaluaciju" (Visok); Backlog §7.9 `SI-6/7-v1-13` | `ExperimentEvent(event_type="auto_rollback")` već postoji; `OptimizerChangeProposal(status, reviewed_by, reviewed_at)` | v1-20 i v1-13 se rade zajedno (isti audit mehanizam); ne kreira se nova tabela načelno predviđena tek u v1-12 (evaluation_history) — AMANDMAN proširenje: audit ide u postojeći `ExperimentEvent` umesto nove tabele |
| 3 | Rollback override capability | `2026-09-12` §7.3 "Rollback history endpoint" (SI-6/7-v1-16, već urađeno) + postojeći auto-rollback | `get_rollback_history()` (dual-source) već postoji u `optimizer_ops.py` | Override mora biti reverzibilan; rollback put ponovo koristi postojeći `auto_rollback`/istoriju mehanizam |
| 4 | Custom `quality_score` / `latency_ms` (manualno testirano) | `2026-09-12` §2.1.1 gate evaluira protiv golden set-a; §7.6 force approve | `evaluate_variant` response {quality_score, latency_p99_ms, passed} | Za ručno testirane varijante čovek može upisati sopstveni score koji se koristi umesto gate rezultata — proširenje, ali se ne dira postojeći gate |
| 5 | Ne menja postojeći `approve_proposal` | `2026-09-12` §2.1.1 tok: approve → evaluate → pass/fail | `approve_proposal()` (optimizer_ops.py) | Force approve je ADDITIVAN novi endpoint; postojeći tok i dalje prolazi kroz gate (nema silent bypass-a) |
| 6 | Event_type konvencija `force_approve` / `force_approve_rollback` | `2026-09-12` §7.3 audit log konvencija | `ExperimentEvent.event_type` vrednosti ("auto_rollback") | Konzistentna audit nomenklatura |

**AMANDMAN / izmena načelnog dizajna:**

1. **AMANDMAN A1 (automatski zapis):** Načelni dizajn opisuje audit log kao buduću `evaluation_history` tabelu (v1-12). Ovaj spec piše audit u **postojeću tabelu `f_experiment_events`** (`ExperimentEvent`), jer:
   - Tabela već postoji i već koristi `event_type` za `auto_rollback`;
   - `evaluation_history` (v1-12) ostaje zaseban backlog item za evaluacionu istoriju (svaka eval), dok je `ExperimentEvent` pravo mesto za override/rollback događaje (promena stanja, ne evaluacija);
   - Nije nova tabela → manja migraciona površina.
   Ako user želi da override audit ide u buduću `evaluation_history`, ovo se menja u v1-12 fazi — **označeno, ne uvodim tiho**.

---

## 2b. Nalazi design-gap-review (2026-09-25) — usvojeno

| # | Nalaz | Izmena u spec-u (odluke: 2026-09-25) |
|---|-------|--------------------------------------|
| A1 | `ExperimentEvent.experiment_id` i `variant_id` su `nullable=False` (experiment_models.py:101-109); `OptimizerChangeProposal` nema `experiment_id` | Audit event se piše **samo ako variant postoji**: `experiment_id` preuzima se iz `variant.experiment_id` (uzorak: `auto_rollback`, optimizer_ops.py:444). **Korisnička odluka:** ako variant NE postoji (nema varijante sa `parent_version_id`), force approve **ipak postavlja** `status="approved"` na proposal, ali **BEZ ExperimentEvent zapisa** (samo kolone na proposal). Nema 409. |
| A2 | `get_rollback_history` source 2 filtrira `ExperimentEvent.event_type == "auto_rollback"` (optimizer_ops.py:548) — `force_approve_rollback` ne bi bio uključen | **AMANDMAN na postojeći kod:** proširiti filter na `event_type IN ("auto_rollback", "force_approve_rollback")`. Ovo menja ponašanje postojećeg endpointa — dodaje nove događaje u istoriju, ne uklanja postojeće (additive, kompatibilno). |
| A3 | Postojeće regresije iz v1-17 (test_eval_gate.py: 4 failed; test_si6_si7_integration.py: 2 errors) | **Obuhvat ovog rada:** popraviti pre/uz implementaciju (isto kao u v1-19, A3) |

---

## 3. Architecture

### 3.1 Endpoint: `POST /optimizer/proposals/{id}/force-approve`

**Request body:**
```json
{
  "reviewed_by": "human:nikola",
  "reason": "Hotfix za booking timeout — ručno testirano 20 slučajeva",
  "custom_quality_score": 0.9,
  "custom_latency_ms": 800
}
```

**Validacija (400):**
- `reviewed_by` (str, obavezno) — ko odobrava
- `reason` (str, obavezno) — zašto
- `custom_quality_score` (float 0–1, opciono)
- `custom_latency_ms` (int > 0, opciono)

**Logika (servis: `optimizer_ops.py::force_approve_proposal`):**
1. Učitaj proposal; ako ne postoji → 404
2. Ako status nije `pending` → 409 (već obradjen)
3. `p.status = "approved"`, `p.reviewed_by`, `p.reviewed_at = now`
4. Pronađi `ExperimentVariant` preko `p.parent_version_id` (isti obrazac kao `approve_proposal`)
5. Ako variant postoji → `variant.weight = 1.0` (aktivacija u bandit) + zapiši `ExperimentEvent`: `event_type="force_approve"`, `experiment_id=variant.experiment_id`, `variant_id=variant.id`, `payload={proposal_id, reviewed_by, reason, custom_quality_score, custom_latency_ms, bypassed_gate: true, golden_set}`
6. **Ako variant NE postoji (nalaz A1, korisnička odluka)** → i dalje `status="approved"` (samo kolone na proposal), **BEZ `ExperimentEvent`** (jer su `experiment_id`/`variant_id` NOT NULL). Nema 409.
7. Commit

**Response (200):**
```json
{"ok": true, "proposal_id": 1, "variant_id": 7, "status": "approved",
 "override": {"bypassed_gate": true, "custom_quality_score": 0.9, "custom_latency_ms": 800}}
```

### 3.2 Endpoint: `POST /optimizer/force-approve/rollback/{variant_id}`

**Request body:**
```json
{"reviewed_by": "human:nikola", "reason": "Override se pokazao lošim u produkciji"}
```

**Logika:** deaktiviraj variant (`weight=0`), zapisi `ExperimentEvent(event_type="force_approve_rollback", ...)` (variant mora postojati — ako ne postoji, 404), vrati prethodno stanje (active prompt verzija se ne menja — ostaje na trenutnoj).

**Response (200):** `{"ok": true, "variant_id": 7, "weight": 0.0}`

### 3.3 Audit trail

- `ExperimentEvent.event_type ∈ {"force_approve", "force_approve_rollback"}`
- Payload čuva: ko (`reviewed_by`), kada (`timestamp` iz mixin-a), zašto (`reason`), custom score/latency, prethodno stanje (weight pre promene), golden_set.
- Vidljivo kroz postojeći `get_rollback_history()` / event query — proširuje rollback history sa `force_approve_rollback` događajima.

---

## 4. Components

| Komponenta | Fajl | Izmene |
|------------|------|--------|
| `force_approve_proposal()` | `src/father/selfimprove/optimizer_ops.py` | Nova funkcija (uzorak: `approve_proposal`) |
| `force_approve_rollback()` | `src/father/selfimprove/optimizer_ops.py` | Nova funkcija |
| `optimizer_force_approve_handler` | `src/father/routes/optimizer.py` | Novi handler (POST /proposals/{id}/force-approve) |
| `optimizer_force_approve_rollback_handler` | `src/father/routes/optimizer.py` | Novi handler (POST /force-approve/rollback/{variant_id}) |
| Route registracija | `src/father/routes/__init__.py` | +2 add_post |
| Testovi | `tests/unit/test_optimizer_ops.py` (+force), `tests/unit/test_optimizer_routes.py` (+force) | +test sprawa |

**Bez novih migracija** — koristi postojeće kolone na `OptimizerChangeProposal` (`status`, `reviewed_by`, `reviewed_at`) i postojeći `ExperimentEvent`.

---

## 5. Testing

| Tip | Test |
|-----|------|
| Unit (ops) | force approve pending → approved, weight=1.0, ExperimentEvent zapisan sa `event_type="force_approve"`; custom score opciono; ne-postojeći proposal → 404; već obradjen → 409; **proposal bez varijante → approved ali bez ExperimentEvent (nalaz A1)** |
| Unit (ops) | force rollback → weight=0, `force_approve_rollback` event; ne-postojeći variant → 404 |
| Route | validan request 200; missing `reviewed_by`/`reason` 400; rollback ne-postojećeg variant 404 |
| Audit | `get_rollback_history()` sadrži `force_approve_rollback` događaje (**nakon A2 izmene** — filter IN) |
| Regression | labor: postojeći `approve_proposal` (sa gate-om) i dalje radi; svi testovi prolaze |
| Ruff | čist na svim novim/modifikovanim fajlovima |

---

## 6. Acceptance Criteria

1. `POST /optimizer/proposals/{id}/force-approve` odobrava proposal bez gate-a, aktivira varijantu (weight=1.0) kad postoji
2. Svaki force approve sa postojećom varijantom zapisuje `ExperimentEvent` audit (ko/kada/zašto/custom score)
3. Proposal bez varijante → i dalje approved, bez eventa, nema 409 (nalaz A1)
4. `POST /optimizer/force-approve/rollback/{variant_id}` deaktivira varijantu i zapisuje događaj
5. Postojeći `approve_proposal` (gate put) NEpromenjen
6. `get_rollback_history()` uključuje force_approve_rollback događaje (AMANDMAN A2: filter IN)
7. Bez novih migracija
8. Popravljene regresije v1-17 (test_eval_gate.py 4 failed, test_si6_si7_integration.py 2 errors)
9. Ruff čist; svi testovi prolaze

---

## 7. Approval Gate

> Spec napisan. Čeka design-gap-review + korisnički pregled pre writing-plans faze.