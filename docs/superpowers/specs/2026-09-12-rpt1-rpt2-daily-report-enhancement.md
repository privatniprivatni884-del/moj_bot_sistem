# RPT-1 & RPT-2: Daily Report Enhancement — Design Specification

**Status**: Draft → For Review (with amendments applied)
**Date**: 2026-09-12
**Related**: Backlog items RPT-1, RPT-2, RPT-8 (quick wins)
**Prerequisites**: Existing `reporter.py`, `visit_metrics.py`, `BotEvent` model

---

## 1. Overview & Goals

### Problem
Trenutni dnevni izveštaj (`reporter.py::generate_daily_report`) prikazuje:
- Novih termina (kreiranih danas)
- Otkazanih (kreiranih danas)
- Dolazaka (termini sa datum danas + status completed)
- Nedolazaka (termini sa datum danas + status no_show)
- Novih klijenata (prva poseta danas)
- Revenue (ukupna potrošnja svih klijenata)

**Nedostaje:**
1. **RPT-1**: Metrike poseta + konverzija — `visited_clients`, `booked_clients`, `visited_not_booked` (već postoje u `visit_metrics.py` ali nisu integrisani u dnevni izveštaj)
2. **RPT-2**: Razdvajanje "zakazano danas" vs "ukupno termini za danas" — trenutno `new_bookings` broji sve termine kreirane danas bez obzira na status

### Goals
| Metrika | Target |
|---------|--------|
| RPT-1 integracija | `visited_clients`, `booked_clients`, `visited_not_booked`, `conversion_rate` u dnevnom izveštaju |
| RPT-2 razdvajanje | Tri reda: "Novih termina (kreirani danas, confirmed)", "Zakazano danas (confirmed)", "Ukupno termini za danas (svi statusi)" |
| Quick wins (RPT-8) | `no_show_rate`, `cancellation_rate` — iz postojećih brojača, bez novih upita |
| API kompatibilnost | `/api/visit-metrics` ostaje nepromenjen |
| Test coverage | TDD: testovi PRVO u `tests/unit/test_reporter.py` |

---

## 2. Current Architecture

### 2.1 Existing Components

| Komponenta | Lokacija | Odgovornost |
|------------|----------|-------------|
| `generate_daily_report` | `src/services/reporter.py:115` | Glavna funkcija dnevnog izveštaja |
| `ReportData` dataclass | `src/services/reporter.py:30` | Struktura rezultata |
| `compute_visit_metrics` | `src/father/visit_metrics.py:78` | Agregacija `client_visit` / `appointment_booked` |
| `aggregate_visit_metrics` | `src/father/visit_metrics.py:22` | Per-bot + totals |
| `/api/visit-metrics` | `src/father/routes/visit_metrics.py` | REST endpoint |

### 2.2 Data Flow (Current)

```
generate_daily_report(sm, owner_id)
    │
    ├─> Appointment queries (created_at today, appointment_date today)
    ├─> ClientHistory queries (first_visit today, total_spent)
    ├─> BotQuestion / UnmetDemand / FeatureRequest
    │
    └─> Returns ReportData(text, total_appointments, cancellations, completed, no_shows, new_clients, revenue)
```

### 2.3 Visit Metrics Data (Available)

`compute_visit_metrics(sm, start, end)` vraća:
```python
{
    "per_bot": [
        {"bot_id": "frizer-001", "visited_clients": 12, "booked_clients": 8, "visited_not_booked": 4},
        ...
    ],
    "totals": {
        "bots": 3,
        "visited_clients": 35,
        "booked_clients": 24,
        "visited_not_booked": 11,
    }
}
```

**Eventi u `BotEvent`:**
- `client_visit` — klijent je posetio bot (payload: `client_telegram_id`)
- `appointment_booked` — klijent je zakazao termin (payload: `client_telegram_id`)

---

## 3. Design Changes

### 3.1 RPT-1: Visit + Conversion Metrics in Daily Report

#### 3.1.1 Modify `generate_daily_report`
Dodaj poziv `compute_visit_metrics(sm, today, today)` i koristi `totals` za nove linije u izveštaju.

**Nove linije u ReportData.text:**
```
📈 Konverzija:
  • Posetio bota: 35
  • Zakazao termin: 24
  • Nije zakazao: 11
  • Konverzija: 68.6%
```

#### 3.1.2 Extend `ReportData` dataclass
```python
@dataclass
class ReportData:
    text: str
    total_appointments: int = 0
    cancellations: int = 0
    completed: int = 0
    no_shows: int = 0
    new_clients: int = 0
    revenue: float = 0.0
    # RPT-1 novi polja:
    visited_clients: int = 0
    booked_clients: int = 0
    visited_not_booked: int = 0
    conversion_rate: float = 0.0
```

#### 3.1.3 Father integration (`send_report_to_father`)
Proširi payload sa novim metricama (opciono, za Father analytics).

---

### 3.2 RPT-2: Filter "Zakazano danas" vs "Ukupno za danas"

#### 3.2.1 Current Logic (Problem)
```python
new_bookings = count(Appointment).where(
    created_at == today, status == "confirmed"
)
```
Ovo broji sve `confirmed` termine kreirane danas — **bez obzira na datum termina**.

#### 3.2.2 New Logic
Tri odvojena brojača:

1. **Novih termina (kreirani danas, confirmed)** — postojeći `new_bookings`
   ```python
   new_bookings = count(Appointment).where(
       created_at == today, status == "confirmed"
   )
   ```

2. **Zakazano danas (confirmed, appointment_date == today)**
   ```python
   scheduled_today_confirmed = count(Appointment).where(
       appointment_date == today, status == "confirmed"
   )
   ```

3. **Ukupno termini za danas (svi statusi, appointment_date == today)**
   ```python
   total_appointments_for_today = count(Appointment).where(
       appointment_date == today
   )
   ```

#### 3.2.3 Update ReportData.text — **EXPLICIT LABELS (AMENDMENT)**
Zameni postojeći red:
```
  • Novih termina: 5
```
sa **TRI reda** (da izbjegne mešanje tri brojača):
```
  • Novih termina (kreirani danas, confirmed): 5
  • Zakazano danas (confirmed): 3
  • Ukupno termini za danas (svi statusi): 7
```

#### 3.2.4 Update `ReportData` polja
```python
@dataclass
class ReportData:
    ...
    scheduled_today_confirmed: int = 0      # RPT-2
    total_appointments_for_today: int = 0   # RPT-2
    # total_appointments ostaje za backward compat (broji kreirane danas, confirmed)
```

---

### 3.3 QUICK WINS (RPT-8): Derived Rates from Existing Counters
**Dodato na osnovu dubinskog pregleda — 0 novih upita, samo aritmetika na postojećim brojačima:**

#### 3.3.1 No-show Rate
```python
# Postoje: completed (appointment_date=today, status=completed)
#          no_shows   (appointment_date=today, status=no_show)
attended = completed + no_shows
no_show_rate = (no_shows / attended * 100) if attended > 0 else 0.0
```

#### 3.3.2 Cancellation Rate
```python
# Postoje: new_bookings (created_at=today, status=confirmed)
#          cancellations (created_at=today, status=cancelled)
total_created = new_bookings + cancellations
cancellation_rate = (cancellations / total_created * 100) if total_created > 0 else 0.0
```

#### 3.3.3 Extend `ReportData` dataclass
```python
@dataclass
class ReportData:
    ...
    # RPT-8 quick wins:
    no_show_rate: float = 0.0
    cancellation_rate: float = 0.0
```

#### 3.3.4 Nove linije u ReportData.text
```
📊 Efikasnost:
  • Nedolazaka (no-show): 15.4%
  • Otkazivanja: 8.3%
```

---

### 3.5 AMENDMENT: Test-First (TDD) Requirement
**Dodato na osnovu design-gap-review:**

Task 1 u planu implementacije MORA početi sa pisanjem failing testova u `tests/unit/test_reporter.py` (novi fajl) PRE implementacije.

---

### 3.6 API Changes — NONE
`/api/visit-metrics` ostaje nepromenjen (već vraća `visited_clients`, `booked_clients`, `visited_not_booked`).

---

## 4. Implementation Plan

**Files:**
- Create: `alembic/versions/xxxx_bot_event_visit_metrics_index.py`
- Test: verify index exists after migration

### Task 1: Extend ReportData + Visit Metrics + Quick Wins (RPT-1 + RPT-2 + RPT-8) + TDD
**Files:**
- Create: `tests/unit/test_reporter.py` (failing tests FIRST)
- Modify: `src/services/reporter.py` (extend `ReportData`, add visit metrics call, quick wins)

**Steps (TDD):**
1. Write failing tests in `test_reporter.py` (visit metrics in text, ReportData fields, conversion rate, scheduled vs total, no-show rate, cancellation rate)
2. Add all new fields to `ReportData`: `visited_clients`, `booked_clients`, `visited_not_booked`, `conversion_rate`, `scheduled_today_confirmed`, `total_appointments_for_today`, `no_show_rate`, `cancellation_rate`
3. In `generate_daily_report`: call `compute_visit_metrics(sm, today, today)` 
4. Populate RPT-1 fields from `visit_metrics.totals`
6. Add conversion lines to `lines` list in text output
7. Add three appointment lines (RPT-2 explicit labels)
8. Calculate and populate RPT-8 quick wins (`no_show_rate`, `cancellation_rate`)
9. Add efficiency lines to text output
9. Update `send_report_to_father` payload (optional)

### Task 2: Regression
Run existing tests: `test_visit_metrics.py`, full suite.

---

## 5. Schema / Migration

| Migration | Opis |
|-----------|------|
| `xxxx_bot_event_visit_metrics_index.py` | Index na `f_bot_events(event_type, created_at)` za `compute_visit_metrics` performanse |

---

## 6. Acceptance Criteria

| Kriterijum | Verifikacija |
|------------|--------------|
| RPT-1: `visited_clients` u izveštaju | `generate_daily_report` vraća `ReportData.visited_clients > 0` kada ima `client_visit` eventa |
| RPT-1: `booked_clients` u izveštaju | `ReportData.booked_clients` = `visit_metrics.totals.booked_clients` |
| RPT-1: `conversion_rate` | `booked_clients / visited_clients * 100` (0 ako visited=0) |
| RPT-2: "Novih termina (kreirani danas, confirmed)" | Tekst sadrži tačan label i broj |
| RPT-2: "Zakazano danas (confirmed)" | Tekst sadrži "Zakazano danas (confirmed): N" |
| RPT-2: "Ukupno termini za danas (svi statusi)" | Tekst sadrži "Ukupno termini za danas (svi statusi): N" |
| RPT-8: `no_show_rate` | `no_shows / (completed + no_shows) * 100` (0 ako attended=0) |
| RPT-8: `cancellation_rate` | `cancellations / (new_bookings + cancellations) * 100` (0 ako total_created=0) |
| API `/api/visit-metrics` | Neproveren, vraća isti format |
| Ruff | Čist na `reporter.py` |
| Testovi (TDD) | Testovi napisani PRVO, pa implementacija → svi PASS |

---

## 7. Risks & Mitigations

| Rizik | Mitigacija |
|-------|------------|
| `BotEvent` tabela nema indeks na `(event_type, created_at)` | **AMENDMENT**: Migracija Task 0 pre implementacije |
| `visit_metrics` koristi `_parse_payload` iz `client_metrics` | Implementer recon: proveri da funkcija postoji i parsira `client_telegram_id` |
| Vremenske zone — `today` vs UTC | Koristi `now_aware().date()` konzistentno (već koristi `reporter.py`) |
| Backward compat `send_report_to_father` | Dodaj nova polja opciono, ne breakaj postojeće |
| Tri brojača termina — mešanje u UI | **AMENDMENT**: Eksplicitne labele u tekstu (3 reda) |
| Division by zero u rate kalkulacijama | Default 0.0 kada je denominator 0 |

---

## 8. Future Enhancements (Out of Scope — Backlog RPT-4–RPT-9)

| Stavka | Podaci dostupni | Napomena |
|--------|----------------|----------|
| RPT-4: Service-level analitika | `Appointment.service_id` → join `Service` | Top usluge, prihod po usluzi |
| RPT-5: Peak hours / day-of-week | `Appointment.start_time`, `appointment_date` | Kad su najčešći termini |
| RPT-6: Employee performance | `Appointment.employee_id` → join `Employee` | Br termina, no-show, prihod po zaposlenom |
| RPT-7: Client retention trend | `ClientHistory.first_visit`, `total_visits` | Novi vs povratni klijenti |
| RPT-8: Conversion funnel | **DODATO OVDE** (visit → book → attend) | Dolazak → zakazivanje → dolazak → plaćanje |
| RPT-9: Trend (WoW/MoM) | Istorijski podaci u `Appointment`/`ClientHistory` | Week-over-week / month-over-month |

---

## 9. Approval Gate

> **Design written to `docs/superpowers/specs/2026-09-12-rpt1-rpt2-daily-report-enhancement.md` with all amendments applied. Please review before implementation.**

---

## Appendix: Current `ReportData` Usage

```python
# In daily_report_loop:
result = await generate_daily_report(...)
if isinstance(result, str): ...
await _send_owner_message(app.bot, owner_id, result.text)
await send_report_to_father(..., result.total_appointments, result.new_clients, result.revenue, ...)
```

Novi polja se prosleđuju samo ako Father API prihvata (opciono).

---

## 10. Design Decision: Implementation Prioritization

### Recommendation: Implement RPT-1/RPT-2/RPT-8 First

**Decision Date:** 2026-09-15  
**Rationale:** The spec for RPT-1/RPT-2/RPT-8 is complete with all amendments applied, TDD plan defined, and acceptance criteria clear. The spec has undergone design-gap-review and all gaps have been addressed (BotEvent index migration, explicit labels, quick wins, TDD requirement).

**Tasks NOT yet specified (deferred):**
| Task | Reason for Deferral |
|------|---------------------|
| SI-6/7-v1-3 Rollback History Endpoint | No spec yet — will create spec before implementation |
| SI-6/7-v1-5 POST /optimizer/proposals/{id}/reject | No spec yet — will create spec before implementation |
| SI-6/7-v1-4 Model Auto-discovery | Lower priority, feature flag protected |

### Next Implementation: RPT-1/RPT-2/RPT-8 Daily Report Enhancement

**Phase 1: Database Index Migration (Task 0)**
- Create: `alembic/versions/xxxx_bot_event_visit_metrics_index.py`
- Index: `f_bot_events(event_type, created_at)`

**Phase 2: Core Implementation (TDD)**
1. Create `tests/unit/test_reporter.py` — failing tests FIRST
2. Extend `ReportData` dataclass with 9 new fields
3. Modify `generate_daily_report` to call `compute_visit_metrics`
4. Add RPT-1 (visit/conversion), RPT-2 (3 appointment lines), RPT-8 (quick wins)
5. Update `send_report_to_father` payload (optional)

**Phase 3: Bot Commands (Optional)**
- Extend `spec_data_child.py` with 3 new commands
- Register in `wiring.py`

**Phase 4: Regression + Documentation**
