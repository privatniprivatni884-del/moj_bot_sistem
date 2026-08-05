# Employee Schedule Command — Design Spec

## Motivation
Employee `EmployeeSchedule` model exists in DB and scheduler already supports
employee-specific working hours, but there is no Telegram command for the owner
to manage them. This spec adds `/raspored_zaposlenog`.

## Command: `/raspored_zaposlenog`

Single command with subcommands, following the existing employee‑management
pattern. Only the **owner** may use it.

### Syntax

```
/raspored_zaposlenog              → list employees with their ID
/raspored_zaposlenog <id>         → show schedule for employee <id>
/raspored_zaposlenog <id> add <dan> HH:MM HH:MM  → add working‑hours entry
/raspored_zaposlenog <id> remove <entry_id>      → delete an entry
```

### Subcommands

#### Day mapping

| Srpski | Python weekday | Broj |
|--------|---------------|------|
| pon | Monday | 0 |
| uto | Tuesday | 1 |
| sre | Wednesday | 2 |
| čet | Thursday | 3 |
| pet | Friday | 4 |
| sub | Saturday | 5 |
| ned | Sunday | 6 |

### No args — list employees
Shows each active employee as a numbered line:
```
1. Marko
2. Milena
```
No schedule detail, just the reference list so the owner knows IDs.

#### Show schedule (`/raspored_zaposlenog 1`)
Queries `EmployeeSchedule` rows for employee 1 and displays them grouped by day:
```
Raspored za Marko:
  pon: 09:00 — 17:00
  uto: 09:00 — 17:00
  sre: 09:00 — 13:00
```
If employee has no schedule entries, shows `Nema definisanog rasporeda — koristi se globalni raspored.`

#### Add entry (`/raspored_zaposlenog 1 add pon 09:00 17:00`)
Parses args:
1. Employee ID (int) — required, must exist and be active
2. `add` — literal subcommand
3. Day name — required, one of: `pon`, `uto`, `sre`, `čet`, `pet`, `sub`, `ned`
4. Start time — required, `HH:MM` format
5. End time — required, `HH:MM` format

Validation:
- Day name must be valid → else `Nepoznat dan.`
- Start < end → else `Početak mora biti pre kraja.`
- Times in `HH:MM` format → else `Nevalidan format vremena.`

On success:
```
Dodato radno vreme: pon 09:00 — 17:00 za Marko.
```

#### Remove entry (`/raspored_zaposlenog 1 remove 3`)
Parses args:
1. Employee ID (int) — required
2. `remove` — literal subcommand
3. Entry ID (int) — the EmployeeSchedule.id to delete

On success:
```
Obrisan unos 3 (pon 09:00 — 17:00).
```
If entry does not belong to that employee → `Unos sa ID 3 ne pripada ovom zaposlenom.`

## Validation & Error messages

| Scenario | Message |
|----------|---------|
| Not owner | `Samo vlasnik može da koristi ovu komandu.` |
| Unknown employee ID | `Zaposleni sa ID 5 ne postoji.` |
| Unknown day | `Nepoznat dan. Dozvoljeni: pon, uto, sre, čet, pet, sub, ned` |
| Invalid time format | `Nevalidan format vremena. Koristi HH:MM (npr. 09:00).` |
| Start >= end | `Početak mora biti pre kraja.` |
| Missing subcommand | `Koristi: /raspored_zaposlenog <id> add <dan> HH:MM HH:MM ili remove <entry_id>` |
| Remove entry wrong employee | `Unos sa ID 3 ne pripada ovom zaposlenom.` |

## Implementation

### New file: `src/handlers/employee_schedule.py`

Pattern follows `src/handlers/employees.py` exactly:
- Decorator `@owner_only` for auth
- `_get_owner_id(context)` helper
- Session from `context.bot_data["_sessionmaker"]`
- `load_config` to get owner's telegram_id
- Query `Employee` + `Owner` models

### Handler registration in `src/bot/child.py`
Add `employee_schedule_handler` to handlers list.

### Data flow for booking
No changes needed — `_get_employee_hours` and `_get_available_slots` already
use `EmployeeSchedule` rows from DB. The new command simply populates that table.

## Tests

File: `tests/unit/test_employee_schedule.py`

| Test | Description |
|------|-------------|
| `test_list_employees_shows_list` | /raspored_zaposlenog returns employee list |
| `test_show_schedule_with_entries` | Shows formatted schedule rows |
| `test_show_schedule_empty` | Shows "Nema definisanog rasporeda" message |
| `test_add_entry_valid` | Adds weekday hours successfully |
| `test_add_entry_invalid_day` | Rejects unknown day name |
| `test_add_entry_invalid_time` | Rejects bad time format |
| `test_add_entry_start_after_end` | Rejects start >= end |
| `test_remove_entry_valid` | Removes existing entry |
| `test_remove_entry_wrong_employee` | Rejects entry that does not belong to employee |
| `test_not_owner_rejected` | Non‑owner gets error |
| `test_handler_pattern` | Verifies handler is a `MessageHandler(filters.COMMAND, ...)` |
