# Onboarding Flow — Design Spec

## Overview
New owners get an auto-triggered setup wizard on first `/start` that collects services, employees, working hours, and locations. Data is persisted to the database on completion.

## Existing Infrastructure
- `src/services/guidance.py` — generic guidance session framework (`start_guidance`, `end_guidance`, `is_guidance_active`)
- `src/handlers/guidance_owner.py` — owner wizard with steps: `add_service` → `ask_employees` → `add_employee` → `set_hours` → `ask_locations` → `done`. Collects data in `context.user_data["guidance"].data` but does NOT persist to DB.
- `src/services/onboarding.py` — `sync_config_to_db()` syncs config to DB on bot startup (creates Owner, Services, Schedules from config)
- `tests/unit/test_guidance_owner.py` — 12 existing tests for wizard flow
- `tests/unit/test_onboarding.py` — tests for `sync_config_to_db`

## Critical Finding
`_wizard_set_hours` and `_wizard_add_location` are **placeholders** ("Funkcija u pripremi"). They must be fully implemented as part of this work.
- `src/services/guidance.py` — generic guidance session framework (`start_guidance`, `end_guidance`, `is_guidance_active`)
- `src/handlers/guidance_owner.py` — owner wizard with steps: `add_service` → `ask_employees` → `add_employee` → `set_hours` → `ask_locations` → `done`. Collects data in `context.user_data["guidance"].data` but does NOT persist to DB.
- `src/services/onboarding.py` — `sync_config_to_db()` syncs config to DB on bot startup (creates Owner, Services, Schedules from config)
- `tests/unit/test_guidance_owner.py` — 12 existing tests for wizard flow
- `tests/unit/test_onboarding.py` — tests for `sync_config_to_db`

## Changes

### 0. Implement missing wizard steps (`guidance_owner.py`)

**`_wizard_set_hours`**: Replace placeholder with interactive hours entry per employee:
- For each employee, ask for working hours in format: `pon 09:00 17:00`
- Accept multiple entries per employee, "gotovo" to move to next employee or next step
- Store in `data["hours"]` as `{employee_name: [(day, start, end), ...]}`

**`_wizard_add_location`**: Replace "funkcija u pripremi" with proper save message.
- Already collects `data["locations"]` correctly — just fix the reply text.

### 1. Persist wizard data to DB (`guidance_owner.py`)

Add `_wizard_save_to_db()` function that reads `context.user_data["guidance"].data` and saves to DB:

| Wizard data | DB Table | Fields mapped |
|-------------|----------|---------------|
| `services` (list of `{name, duration, price}`) | `Service` | `owner_id`, `name`, `duration_minutes`, `price` |
| `employees` (list of names) | `Employee` | `owner_id`, `name`, `is_active=True` |
| `hours` (dict: `employee_id → [(day, start, end)]`) | `EmployeeSchedule` | `employee_id`, `day_of_week`, `start_time`, `end_time` |
| `locations` (list of names) | `Location` | `owner_id`, `name`, `is_active=True` |

Modified `_wizard_done()`: calls `_wizard_save_to_db()` before `end_guidance()`.

### 2. Auto-start wizard for new owners

Add `_maybe_start_onboarding()` function that checks if owner has any services in DB. Called from `/start` handler after owner verification.

### 3. New/Modified Files

| File | Change |
|------|--------|
| `src/handlers/guidance_owner.py` | Add `_wizard_save_to_db()`, modify `_wizard_done()` |
| `src/bot/child.py` | Add `_maybe_start_onboarding()`, call from `/start` handler |
| `tests/unit/test_guidance_owner.py` | Add tests for `_wizard_save_to_db` and modified `_wizard_done` |
| `tests/unit/test_onboarding.py` | Add tests for `_maybe_start_onboarding` |

## Error Handling
- If DB is unavailable → show error, don't clear wizard state (user can retry via `/setup`)
- If saving partially fails → rollback, show error
- If owner has no services → auto-start
- If owner already has services → do nothing

## Backlog
- Edit/re-run wizard via `/setup` command
- Resume wizard after interruption
