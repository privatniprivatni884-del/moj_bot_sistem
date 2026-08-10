# Final whole-branch review fixes — heuristic monitor loop

Date: 2026-08-07
Branch: `dev`

## Fixes applied

### Fix 1 (Important) — Client escalate → EscalationManager
`src/crews/father/monitor.py`: the heuristic client branch now routes `res["action"] == "escalate"` results to `manager.push(...)` (module-level `EscalationRequest`, matching the owner-branch pattern), and saves all other client results via `save_insight_dedupe`.

### Fix 2 (Important) — thread owner timezone
`src/crews/father/monitor.py`: heuristic booking path now calls `get_upcoming_appointments(db_cfg, bot_id, tz=owner_tz)` where `owner_tz = (owner or {}).get("timezone") or "Europe/Belgrade"`, using the already-fetched owner dict.

### Fix 3 (Important) — Telegram send failure no longer swallows notification
- `_notify_owner(db_cfg, bot_id, result, owner) -> bool` now returns `send_telegram` success; early-return paths and exceptions return `False` (still never raises).
- Caller: `if inserted and not await _notify_owner(...): await delete_insight(db_cfg, bot_id, res["action"], res["message"])` so a transient send failure deletes the just-inserted row and the alert is retried next cycle.
- New `delete_insight(db_cfg, bot_id, insight_type, message)` in `src/crews/father/db.py` (deletes open rows matching bot_id + insight_type + message).

### Minor
1. `_notify_owner` now receives the already-fetched `owner` dict instead of re-calling `get_owner_data`.
2. `src/crews/father/rules.py`: user-visible Serbian messages tidied with proper diacritics (fixed "dolaazi" → "dolazi", "nemas" → "nemaš", "podesavanjima" → "podešavanjima", "cesto" → "često", etc.).

## Do NOT change (honored)
- `recent_insight_sent` in `telegram_sender.py` — untouched.
- Dedup key semantics — untouched.
- LLM path behavior — untouched.
- Flag semantics — untouched.

## Verification

### Covering tests
```
.venv/bin/python -m pytest tests/unit/test_crews_father_monitor.py tests/unit/test_crews_rules.py -v --no-cov
============================== 34 passed in 1.35s ==============================
```

New tests added:
- `test_ai_monitor_loop_escalates_client` (cancellations=5 → manager.push)
- `test_ai_monitor_loop_client_alert_saved_not_escalated` (cancellations=3 → dedupe, not pushed)
- `test_ai_monitor_loop_passes_owner_timezone` / `test_ai_monitor_loop_defaults_owner_timezone`
- `test_heuristic_deletes_insight_when_telegram_fails` (send fails → row removed for retry)
- `test_notify_owner_returns_false_when_send_fails` + updated notify tests for new signature
- `tests/unit/test_crews_father_db.py`: `test_delete_insight_removes_matching_open_row`, `test_delete_insight_keeps_non_matching_row`

### Full suite
```
.venv/bin/python -m pytest -q
1740 passed, 6 skipped, 143 warnings in 29.52s
TOTAL ... 93.58%  (Required test coverage of 90% reached.)
```

### Ruff
```
.venv/bin/ruff check src/crews/father/ tests/unit/test_crews_father_monitor.py tests/unit/test_crews_rules.py
All checks passed!
```

## TDD note
Tests were written first and observed to fail (RED), then implementation made them pass (GREEN): initial run produced 10 expected failures (notify signature, client escalation, timezone threading, retry-delete) before implementation.

---

# Final whole-branch review fixes — button-redesign (M1, S2, S1)

Date: 2026-08-10
Branch: `button-redesign`

## M1 (Must Fix) — Owner-as-solo-worker feature
`src/handlers/guidance_employee_view.py`: added `_resolve_worker_identity(update, context, session)` returning a `_WorkerIdentity` (employee_id OR owner-as-worker sentinel). When the acting user is the owner, `_owner_is_worker` is ON and no `Employee` row matches, the owner resolves as worker by `owner_id`:
- schedule → owner has no `EmployeeSchedule` → globalni fallback message
- appointments → `Appointment.owner_id` scope
- services → `Service.owner_id` (active) scope
Normal employee flow (`employee_id` path) unchanged and takes precedence if the owner has a self-added Employee row.

## S2 (Must Fix) — Blokade u Sistemsko
`src/bot/child/owner_menus.py`: `_OWNER_CATEGORIES["sistemsko"]` is now `["sistem", "profil", "blacklist"]` so `/blokiraj`, `/odblokiraj`, `/lista_blokiranih` render as `cmdw:block`, `cmdw:unblock`, `cmdw:exec:list_blocked` buttons under Sistemsko.

## S1 (Should Fix) — Wizard confirm + backstep
`src/handlers/command_wizard.py`: after the last field is collected, the wizard shows "✅ Potvrdi / ◀️ Nazad (promeni poslednje polje) / ❌ Odustani" before executing. New callbacks `cmdw:confirm` (runs the handler with collected `context.args`, clears state) and `cmdw:backstep` (returns to the last field, keeps entered values). `cmdw:cancel`, `cmdw:exec:*` and the owner role gate preserved; `_run_command`/`_exec_command` unified via `_spec_for` + `_message_update`.

## Nits
- Removed dead `_owner_back_button` from `owner_menus.py` (and its test) — command-keyboard inlines back.
- Removed unused `_owner_categories` re-export from `handlers.py`; tests import it from `owner_menus` directly.

## Tests (TDD: written first, observed RED)
- `TestShowEmployeeViewsOwnerAsWorker` (5 tests) in `test_guidance.py` — genuine DB-layer coverage via in-memory SQLite `sm` fixture (owner without Employee row resolves schedule/appointments/services; toggle OFF still denied; owner with Employee row uses employee path).
- `test_sistemsko_section_includes_blacklist_buttons` + updated `test_owner_categories_mapping` in `test_menu.py`.
- Wizard confirm/backstep/role-gate tests (4) in `test_command_wizard.py`.

## Verification
```
python -m pytest -q
1938 passed, 6 skipped, 141 warnings in 34.03s
Required test coverage of 90% reached. Total coverage: 93.57%
```
```
ruff check src/ tests/
All checks passed!
```
