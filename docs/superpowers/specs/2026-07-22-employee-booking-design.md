# Employee Booking — Design Spec

## Problem

Vlasnik može dodati zaposlene, ali klijent ne može izabrati kod koga želi da zakaže termin.
Booking flow preskače zaposlene i uvek zakazuje na vlasnika.

## Goal

Dodati izbor zaposlenog u booking flow, sa podrškom za:
- EmployeeService (koji zaposleni rade koje usluge)
- EmployeeSchedule (sopstveni raspored ili pad na owner-ov)
- "Bilo ko" opcija — sistem dodeljuje prvom slobodnom

## Booking Flow

```
Usluga → Zaposleni → Datum → Termin → Potvrda
```

### Pravila prikaza

1. Ako owner nema aktivnih zaposlenih → preskoči izbor (single-user režim, nema promene)
2. Ako ima tačno 1 aktivnog zaposlenog koji pruža izabranu uslugu → preskoči izbor, automatski dodeli
3. Ako ima 2+ → prikaži inline dugmad: imena + "📋 Bilo ko" na kraju
4. Filtriraj zaposlene: samo oni koji imaju izabranu uslugu u EmployeeService (ili EmployeeService prazan → sve usluge)

### "Bilo ko" ponašanje

- Prikazuje se samo kad ima 2+ zaposlenih za izabranu uslugu
- Slotovi = union svih slobodnih slotova svih zaposlenih koji rade tu uslugu
- Pri potvrdi: sistem iterira kroz zaposlene, proverava `is_available` za svakog, dodeljuje prvom slobodnom
- Ako nijedan zaposleni nije slobodan u međuvremenu → poruka "Termin je već zauzet, izaberite drugi"
- Provera uključuje i employeeId i employeeSchedule filter

## Data Model Changes

### Novi model: EmployeeService

```python
class EmployeeService(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "employee_services"

    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), nullable=False)
```

- Ako je tabela prazna za employee → radi sve usluge
- Ako ima unosa → samo navedene usluge

## Scheduler Changes

### generate_slots — novi parametar

```python
def generate_slots(
    day: date,
    service: ServiceConfig,
    hours: list[WorkingHours],
    existing: list[Slot],
    overrides: list[DayOverride] | None = None,
    step_minutes: int = 15,
    employee_id: int | None = None,       # ← NOVO
    employee_hours: list[WorkingHours] | None = None,  # ← NOVO
) -> list[Slot]:
```

- `employee_id != None` → `_get_existing_slots` filtrira po employee_id
- `employee_hours != None` → koristi umesto owner `hours`
- `employee_id = None` (Bilo ko) → union svih slotova svih zaposlenih

### is_available — isti obrazac

## Booking Handler Changes

### Novi callback pattern

- `emp:<employee_id>` — izabran konkretan zaposleni
- `emp:any` — izabrano "Bilo ko"
- `book_back_employees` — nazad na izbor zaposlenog

### Promene u handle_booking_callback

Posle `svc:` handlera, umesto direktnog `_build_date_keyboard()`:
1. Proveri employee-e
2. Ako ima 2+ → prikaži izbor (novi keyboard)
3. Ako 1 → preskoči
4. Ako 0 → preskoči (single-user)

### Promene u _get_available_slots

- Ako `selected_employee` postoji → prosledi employee_id u scheduler
- Ako employee ima EmployeeSchedule → prosledi employee_hours
- Ako "Bilo ko" → sakupi slotove svih zaposlenih (union)

### Promene u _get_existing_slots

- Dodati opcioni `employee_id` parametar
- Ako prisutan → filtrirati `Appointment.employee_id == employee_id`

### Promene u _confirm_booking

- Upisati `employee_id` u Appointment

## Employee Keyboard Builder

Novi helper:

```python
def _build_employee_keyboard(
    employees: list[Employee],
    service_id: int | None = None,
) -> InlineKeyboardMarkup:
```

- Generiše inline dugmad sa imenima zaposlenih
- Ako 2+ → dodaje "📋 Bilo ko"
- callback_data: `emp:<id>` ili `emp:any`

## Test Plan

### test_booking.py — novi testovi

1. `test_employee_selection_shown_when_multiple_employees` — prikaz izbora
2. `test_employee_selection_skipped_when_no_employees` — single-user
3. `test_employee_selection_skipped_when_one_employee` — automatski dodeli
4. `test_bilo_ko_selects_first_available` — bilo ko dodela
5. `test_slots_filtered_by_employee` — slotovi samo za izabranog
6. `test_slots_union_for_bilo_ko` — unija slotova
7. `test_employee_service_filter` — filtrira po usluzi
8. `test_employee_schedule_used` — koristi EmployeeSchedule umesto owner
9. `test_employee_id_stored_on_confirm` — employee_id u Appointment-u
10. `test_book_back_employees` — nazad na izbor zaposlenog

### test_scheduler.py — novi testovi

1. `test_generate_slots_with_employee_id` — prosleđen employee_id
2. `test_generate_slots_with_employee_hours` — koristi EmployeeSchedule
3. `test_generate_slots_bilo_ko` — union slotova

### test_models.py

1. `test_employee_service_create` — pravi EmployeeService
2. `test_employee_service_relationship` — veza sa Employee i Service

## Edge Cases

- Employee obrisan (is_active=False) posle početka booking session → proveriti validnost employee_id pri potvrdi
- Employee više nema termin (neko drugi ga je zauzeo) → "Termin je već zauzet"
- Employee radi 0 usluga (EmployeeService prazan + sve je aktivno) → employee je u izboru
- Employee radi 0 usluga (EmployeeService ima unose, ali nijedna ne odgovara) → employee NIJE u izboru
- Svi zaposleni zauzeti za ceo dan → poruka "Nema slobodnih termina" (već postoji)

## Files Changed

| Fajl | Promena |
|------|---------|
| `src/models/child.py` | Dodati EmployeeService model |
| `src/services/scheduler.py` | Proširiti generate_slots, is_available sa employee_id/employee_hours |
| `src/handlers/booking.py` | Dodati employee korak, izmeniti _get_existing_slots, _get_available_slots, _confirm_booking |
| `tests/unit/test_booking.py` | ~10 novih testova |
| `tests/unit/test_scheduler.py` | ~3 nova testa |
| `tests/unit/test_models.py` | ~2 nova testa |
