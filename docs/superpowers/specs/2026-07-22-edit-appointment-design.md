# Edit Appointment (Izmena termina) — Design Spec

## Overview
Owner-initiated appointment modification with client notification and approval. Owner can change date/time, service, and/or employee of an existing appointment. Client receives a proposal and can accept or cancel.

## Actors & Permissions
- **Owner**: Full edit access (date/time, service, employee). Must provide reason.
- **Client**: Receives proposal via Telegram notification. Can accept (→ update) or cancel (→ appointment cancelled).

## Flow

```
[Owner] 📋 Termini → list of upcoming appointments
  → taps "✏️ Izmeni" on one
  → chooses what to change:
     [📅 Datum/Vreme] [👤 Zaposleni] [🛠 Usluga] [✅ Gotovo]
  → each sub-flow re-uses booking patterns (service list, employee list, date picker, slot picker)
  → "✅ Gotovo" → bot prompts for REASON (required free text)
  → summary screen: old vs new + reason
  → [✅ Pošalji predlog] [❌ Odustani]

[Bot] → sends notification to client:
  "📝 Predlog izmene termina
   Salon predlaže promenu vašeg termina:
   🟢 Staro: petak 10:00 - Šišanje (Ana)
   🆕 Novo: petak 14:00 - Farbanje (Marko)
   Razlog: Ana na bolovanju
   [✅ Prihvati] [❌ Otkaži termin]"

[Client] → ✅ Prihvati: DB updated, both notified
         → ❌ Otkaži: status = cancelled, both notified
```

## Validation Rules
1. **Availability re-check at accept time** — slot may be taken between proposal and acceptance
2. **Service↔Employee consistency** — verify employee supports selected service
3. **Appointment not already cancelled** — can't edit cancelled appointments
4. **Appointment not in past** — can't edit past appointments
5. **Reason required** — cannot submit empty reason
6. **No duplicate pending edits** — block new proposal if one is already pending for this appointment
7. **Client reachable** — if bot cannot message client, edit is aborted with notification to owner

## Data Model
No new models needed. `Appointment` table already has all required fields.

When appointment is edited:
- `appointment_date`, `start_time`, `end_time` — updated if date/time changed
- `service_id` — updated if service changed
- `employee_id` — updated if employee changed
- `reminder_sent_24h`, `reminder_sent_2h` — reset to `False` if date/time changed

## State Management (context.user_data)
```
edit_appointment_id: int
edit_changes: dict  # {"date": bool, "service": bool, "employee": bool}
edit_new_date: date | None
edit_new_start_time: time | None
edit_new_end_time: time | None
edit_new_service_id: int | None
edit_new_employee_id: int | None
edit_reason: str
```

## Callback Patterns
```
edit_sel:{appt_id}           — select appointment to edit
edit_svc:{appt_id}:{svc_id}  — pick new service
edit_emp:{appt_id}:{emp_id}  — pick new employee
edit_date:{appt_id}:{date}   — pick new date
edit_slot:{appt_id}:{time}   — pick new slot
edit_done:{appt_id}          — done making changes (→ reason prompt)
edit_what:{appt_id}          — what to change menu (re-entry)
edit_submit:{appt_id}        — owner confirms and submits proposal
edit_cancel:{appt_id}        — owner cancels edit
client_edit_accept:{appt_id} — client accepts proposal
client_edit_reject:{appt_id} — client rejects & cancels appointment
```

## Availability During Edit
When checking available slots for the edited appointment, exclude the current appointment's slot(s) from the occupied list. Add `exclude_appointment_id` parameter to `_get_existing_slots()`.

## New Files
- `src/handlers/edit.py` — all edit flow logic
- `tests/unit/test_edit.py` — unit/integration tests

## Modified Files
- `src/handlers/booking.py` — add `exclude_appointment_id` param to `_get_existing_slots()`
- `src/bot/child.py` — register edit handlers, add "✏️ Izmeni" button to appointment list
- `src/services/scheduler.py` — no changes needed (Slot dataclass is generic)

## Notification Delivery
Use `context.bot.send_message(chat_id=client_telegram_id, ...)` for client notifications.
If the client hasn't interacted with the bot, the send will fail — catch `telegram.error.Forbidden` and notify owner.

## Timeout
If client does not respond within 24 hours (or before appointment start time, whichever is sooner), the proposal expires. Owner receives notification that client did not respond, and the edit is voided.

## Return to "What to Change" Menu
After each sub-flow (date, service, employee), owner returns to the same "Šta želite da izmenite?" menu. State is tracked to show which changes were already made (e.g., "✅ Datum/Vreme (promenjeno)").

## Current Value Display
When owner picks a new value, show the current value alongside available options:
- Service: "Trenutno: Šišanje" → list of other services
- Employee: "Trenutno: Ana" → list of other employees
- Date: "Trenutno: 25.07." → date picker

## Dependencies
This feature reuses the following existing functions:
- `_get_existing_slots()` — add `exclude_appointment_id` parameter
- `generate_slots()` — no changes needed
- `_get_employee_hours()` — no changes needed
- `_get_overrides()` — no changes needed
- `_get_employees_for_service()` — no changes needed
- `show_owner_appointments()` — add edit buttons per appointment

## Rollback on Error
If anything fails during client acceptance (notification delivery fails, DB error, slot taken), the entire edit is rolled back. The appointment remains unchanged. Owner is notified of the failure.

## Backlog (future)
- Client counter-proposal (propose different time)
- Edit history / audit log
- Owner can edit client name/phone/notes
- Bulk edit (same change to multiple appointments)
