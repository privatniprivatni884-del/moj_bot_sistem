# RPT-4, RPT-5, RPT-6: Service-level, Peak Hours, Employee Performance Reports

**Status**: Draft → For Review
**Date**: 2026-09-13
**Related**: Backlog items RPT-4, RPT-5, RPT-6
**Prerequisites**: RPT-1/2/8 completed (daily report with visit metrics, conversion, quick wins)

---

## 1. Overview & Goals

### Problem
Trenutni dnevni/mesečni izveštaji pokrivaju osnovne метрике (termini, posete, konverzija), ali nedostaje **operativna analitika** za poslovne odluke:
- Koje usluge su najtraženije / najprofitabilnije
- Kada su najzauzetiji periodi (sati/dani)
- Koje zaposleni su najproduktivniji

### Goals
| Report | Target |
|--------|--------|
| **RPT-4: Service-level analitika** | Top usluge po broju termina / prihodu; prihod po usluzi; terminima po tipu usluge |
| **RPT-5: Peak hours / day-of-week** | Raspodela termina po satima i danima nedelje; komandе `/izvestaj_raspored [dana]` |
| **RPT-6: Employee performance** | Broj termina po zaposlenom; no-show stopa po zaposlenom; prihod po zaposlenom |

### Commands
| Komanda | Opis |
|---------|------|
| `/izvestaj_usluge [dana]` | Service-level analitika za zadati period (default 30 dana) |
| `/izvestaj_raspored [dana]` | Peak hours / day-of-week analitika |
| `/izvestaj_zaposleni [dana]` | Employee performance analitika |

---

## 2. Current Architecture

### 2.1 Existing Data Models
| Model | Tabela | Relevantna polja |
|-------|--------|------------------|
| `Appointment` | `appointments` | `service_id`, `employee_id`, `appointment_date`, `start_time`, `end_time`, `status`, `owner_id` |
| `Service` | `services` | `id`, `name`, `duration_minutes`, `price`, `currency` |
| `Employee` | `employees` | `id`, `name`, `owner_id` |
| `ClientHistory` | `client_history` | `owner_id`, `total_spent`, `total_visits` |

### 2.2 Existing Reports
- `generate_daily_report` (RPT-1/2/8) — `src/services/reporter.py`
- `generate_monthly_report` — postoji u `reporter.py` (samo osnovne метрике)
- `/api/visit-metrics` — RPT-1 podaci

---

## 3. Design Changes

### 3.1 RPT-4: Service-level Analitika

#### 3.1.1 Nova funkcija: `generate_service_report`
**Fajl**: `src/services/reporter.py`
**Ulaz**: `sm`, `owner_id`, `days` (default 30)
**Izlaz**: `ServiceReportData` dataclass

#### 3.1.2 Metrike
| Metrika | Izračunavanje |
|---------|---------------|
| **Broj termina po usluzi** | `COUNT(*) GROUP BY service_id` |
| **Prihod po usluzi** | `SUM(Service.price) GROUP BY service_id` (samo `status=completed`) |
| **Prosečna cena termina** | `AVG(Service.price) GROUP BY service_id` |
| **Procenat otkazivanja** | `cancelled / total * 100` po usluzi |
| **No-show rate** | `no_show / (completed + no_show) * 100` po usluzi |

#### 3.1.3 Izlazni format (Markdown)
```
📋 Analitika Usluga — poslednjih 30 dana

🏆 Top 5 usluga po broju termina:
  1. Boja kose — 45 termina (32%)
  2. Šišanje — 38 termini (27%)
  3. Pramen — 25 termini (18%)

💰 Prihod po usluzi:
  1. Boja kose — 67.500 RSD (45%)
  2. Šišanje — 38.000 RSD (25%)
  3. Pramen — 15.000 RSD (10%)

📊 Efikasnost:
  • Boja kose — otkazivanja: 5%, no-show: 3%
  • Šišanje — otkazivanja: 8%, no-show: 5%
```

#### 3.1.4 Komanda
`/izvestaj_usluge [dana]` — default 30, max 365

---

### 3.2 RPT-5: Peak Hours / Day-of-Week

#### 3.2.1 Nova funkcija: `generate_schedule_report`
**Fajl**: `src/services/reporter.py`
**Ulaz**: `sm`, `owner_id`, `days` (default 30)
**Izlaz**: `ScheduleReportData` dataclass

#### 3.2.2 Metrike
| Metrika | Izračunavanje |
|---------|---------------|
| **Termini po satu** | `COUNT(*) GROUP BY HOUR(start_time)` |
| **Termini po danu nedelje** | `COUNT(*) GROUP BY WEEKDAY(appointment_date)` |
| **Zauzeće po zaposlenom po satima** | Matrix: zaposleni × sat |

#### 3.2.3 Izlazni format
```
📅 Raspoređivanje termina — poslednjih 30 dana

⏰ Po satima (svi zaposleni):
  09:00-10:00: ████████ 12%
  10:00-11:00: ████████████ 18%
  11:00-12:00: ██████████████ 22%
  14:00-15:00: ██████████ 15%
  16:00-17:00: ████████ 12%

📅 Po danima nedelje:
  Pon: ████████ 14%
  Uto: ████████████ 18%
  Sre: ██████████ 15%
  Čet: ██████████ 15%
  Pet: ██████████████ 22%
  Sub: ██████ 9%
  Ned: ████ 5%

💡 Preporuka: Najzauzetiji period 11:00-12:00 u petak
```

#### 3.2.3 Komanda
`/izvestaj_raspored [dana]` — default 30, max 365

---

### 3.3 RPT-6: Employee Performance

#### 3.3.1 Nova funkcija: `generate_employee_report`
**Fajl**: `src/services/reporter.py`
**Ulaz**: `sm`, `owner_id`, `days` (default 30)
**Izlaz**: `EmployeeReportData` dataclass

#### 3.3.2 Metrike
| Metrika | Izračunavanje |
|---------|---------------|
| **Broj termina** | `COUNT(*) WHERE employee_id = X AND status=completed` |
| **Prihod** | `SUM(Service.price) WHERE employee_id = X AND status=completed` |
| **No-show rate** | `CASE WHEN completed + no_show > 0 THEN no_show * 100.0 / (completed + no_show) ELSE 0.0 END` po zaposlenom |
| **Otkazivanja** | `cancelled / total * 100` po zaposlenom |
| **Prosečna ocena** | (opciono/FUTURE) ako postoji feedback sistem — **TODO/FUTURE** |

#### 3.3.3 Izlazni format
```
👥 Performanse zaposlenih — poslednjih 30 dana

🏆 Top performeri:
  1. Ana Petrović — 45 termina, 67.500 RSD, no-show: 2%
  2. Marko Jovanović — 38 termina, 54.000 RSD, no-show: 5%
  3. Jelena Nikolić — 32 termina, 41.000 RSD, no-show: 3%

⚠️ Pažnja:
  • Marko Jovanović — visok no-show (5%), preporučeno proveriti potvrde
  • Jovan Đorđević — niska učestalost (8 termina), da li je deo tima?
```

#### 3.3.4 Komanda
`/izvestaj_zaposleni [dana]` — default 30, max 365

---

## 4. Implementation Plan

### Task 0: Database Indexes + Migration (Performance)
**Migration**: indeksi za performanse upita + `golden_set` kolona na `OptimizerChangeProposal`
```python
# indeksi za service/employee/date upite
op.create_index("ix_appointments_service_date", "appointments", ["service_id", "appointment_date"])
op.create_index("ix_appointments_employee_date", "appointments", ["employee_id", "appointment_date"])
op.create_index("ix_appointments_employee_start", "appointments", ["employee_id", "start_time"])  # RPT-5
op.create_index("ix_appointments_owner_date_status", "appointments", ["owner_id", "appointment_date", "status"])
# Migration za golden_set na OptimizerChangeProposal
op.add_column("f_optimizer_change_proposals", sa.Column("golden_set", sa.String(100), nullable=True))
```

### Task 1: Core Functions (RPT-4, RPT-5, RPT-6)
**Files:**
- Modify: `src/services/reporter.py` — dodaj 3 nove funkcije + 3 nove dataclass-e + refactor `generate_monthly_report`
- Test: `tests/unit/test_reporter_rpt4_rpt6.py` (TDD)

**Steps (TDD):**
1. Write failing tests: service report, schedule report, employee report
2. Implement `generate_service_report`, `generate_schedule_report`, `generate_employee_report`
3. Add dataclasses: `ServiceReportData`, `ScheduleReportData`, `EmployeeReportData`
4. **Refactor `generate_monthly_report`** da koristi nove funkcije (RPT-4/5/6)
5. **Guard clause** za `no_show_rate`: `CASE WHEN completed + no_show > 0 THEN ... ELSE 0.0`
6. **Prosečna ocena** — označi kao TODO/FUTURE (feedback sistem ne postoji)
7. Integrate with existing `send_report_to_father` (opciono)

### Task 2: Bot Commands + Registration
**Files:**
- Modify: `src/handlers/report.py` — dodaj 3 nove komande
- Modify: `src/commands/spec_data_child.py` — dodaj 3 `CommandSpec` entiteta
- Modify: `src/commands/wiring.py` — registracija u `register_commands`
- Test: `tests/unit/test_report_commands.py`

**Commands:**
- `/izvestaj_usluge [dana]` → `generate_service_report`
- `/izvestaj_raspored [dana]` → `generate_schedule_report`
- `/izvestaj_zaposleni [dana]` → `generate_employee_report`

**Provera konflikata:** Proveri `spec_data_child.py` da ne postoje komande sa istim imenima (postoje `daily_report`, `statistics` — nismo u konfliktu).

### Task 3: API Endpoints (Optional)
**Files:**
- Modify: `src/father/routes/report.py` (novi fajl) ili extend `reporter.py` routes
- Test: `tests/unit/test_report_api.py`

### Task 4: Migration + Regression
**Migration:** indeksi za performanse + `golden_set` kolona
**Regression:** existing tests + new tests

---

## 5. Acceptance Criteria

| Kriterijum | Verifikacija |
|------------|--------------|
| RPT-4: `/izvestaj_usluge 30` vraća service report sa top 5 usluga, prihodom, efikasnošću | Test asserts na ključne metrike |
| RPT-5: `/izvestaj_raspored 30` vraća peak hours + day-of-week + preporuku | Test asserts na strukturu |
| RPT-6: `/izvestaj_zaposleni 30` vraća employee performance sa no-show rate | Test asserts na metrike |
| Komande rade u Telegram | Integration test |
| Ruff clean | `ruff check src/services/reporter.py src/handlers/report.py` |
| Testovi (TDD) | Testovi napisani PRVO → PASS |

---

## 6. Risks & Mitigations

| Rizik | Mitigacija |
|-------|------------|
| Veliki dataset → spor upit | Indeksi (Task 0), paginacija ako treba |
| Vremenske zone (start_time vs appointment_date) | Koristi `appointment_date` + `start_time` u lokalnom vremenskom zoni |
| **Division by zero** (no_show_rate) | **Guard clause**: `CASE WHEN completed + no_show > 0 THEN ... ELSE 0.0` |
| Employee bez termina u periodu | Prikazi 0 metrika, ne sklanjaj iz liste |
| Service/Employee promeni vlasnika | Filter po `owner_id` u svim upitima |
| **Prosečna ocena** — nema feedback model | **TODO/FUTURE**: označeno u spec, ne blokira MVP |
| **Valuta** — hardcoded RSD | Koristi `Service.currency` za formatiranje |

---

## 8. Approval Gate

> **Design written to `docs/superpowers/specs/2026-09-13-rpt4-rpt6-service-peak-employee-reports.md`. Please review before implementation.**
