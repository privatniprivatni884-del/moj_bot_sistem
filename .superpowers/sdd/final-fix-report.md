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

---

# Final whole-branch review fixes — Faza 3 self-improving loop (end-to-end wiring)

Date: 2026-08-16
Branch: `fix/faza3-selfimproving`
Commit: `00a3f66`

## CRITICAL #1 — Wire the self-improve loop end-to-end
`src/crews/godfather/weekly_review.py`:
- `godfather_ai_loop` now branches `decision_type == "content_gap"` AWAY from `analyze_escalation` (strategist LLM) and calls the new `_process_content_gap(app, escalation)` then `continue`.
- `_process_content_gap`: skips if `details.notified`; runs `_validate_content_gap` (analyst, no LLM), reconstructs a `GapProposal` via `_gap_proposal_from_details` (meta fields excluded, `repeat_count` preserved for the message), calls `notify_owner_proposal(app, decision_id, proposal, verdict)`, and marks the decision via the new `mark_proposal_notified` ONLY if the notification was actually sent (so a missing bot is retried, never blocked).
- `src/crews/godfather/db.py`: new `mark_proposal_notified(db_cfg, decision_id, verdict)` writes `details.notified / notified_at / notified_verdict` while keeping `status="pending"` — this preserves the partial-unique gap_key dedup index (dedup bumps the same pending row instead of creating duplicates) and the callbacks later transition pending → applied/rejected.
- `src/godfather/telegram/proposal_notify.py`: `notify_owner_proposal` now returns `bool` (True when sent) so the loop marks only delivered proposals.
- Tests: `_process_content_gap` notify+mark, already-notified skip, notify-failed-not-marked, and a loop-level test asserting strategist is NOT awaited for content_gap while `_process_content_gap` IS called with the right decision id.

## IMPORTANT #2 — Detect/apply schema mismatch (heuristic proposals)
- `detect.py`: location heuristic now emits `suggestion={"name": "Lokacija"}`, schedule heuristic emits `suggestion={"day": None}` so proposals carry the field the apply step needs.
- `apply.py`: rejects missing required fields with specific messages — service: `nedostaje naziv` / `nedostaje cena` / `nedostaje trajanje` (no more silent price=0/duration=30 defaults); location: `nedostaje adresa`; schedule_override: `nedostaje termin`.
- `analyst.py` `_validate_content_gap`: same required-field reasons → verdict `risk` (owner notified, apply refuses until edited via the Izmeni flow).

## IMPORTANT #3 — Config params (§8)
`proposals.py`: `max_proposals_per_bot_day` and `proposal_ttl_days` are read per-call from env `SELFIMPROVE_MAX_PROPOSALS_PER_BOT_DAY` / `SELFIMPROVE_PROPOSAL_TTL_DAYS` with the module constants (5, 7) as documented fallbacks; new `NOTIFY_CLIENT_ON_APPLY = False` module constant (feature out of scope). No config file slot exists (father config is per-bot TOML without a selfimprove section), so env+defaults was the minimal fix.

## IMPORTANT #4 — `_validate_content_gap` TypeError on string price/duration
`analyst.py`: new `_as_number(value)` coerces `int(float(value))`, returns `None` on non-numeric — no more `"1800" <= 0` TypeError, and it runs inside the normal reason-collection (no crash of the caller). String-price and non-numeric tests added.

## IMPORTANT #5 — gap_key stale on edit
`proposal_callbacks.py` `_update_decision_details`: for `decision_type == "content_gap"` recomputes and sets `gap_key = f"{bot_id}:{gap_type}:{name_or_question}"` (same format as `proposals._gap_key`), so the partial-unique pending index dedups against the edited name. Test: edit changes `details.name` AND `gap_key`.

## IMPORTANT #6 — Approve not idempotent
`proposal_callbacks.py` `gap_approve_handler`: after loading the decision, if `status != "pending"` it replies "Predlog je već obrađen." and returns without re-applying (no more fake-conflict → rejected flip on re-tap). Tests: already-processed (applied) not reapplied; still-pending (notified) still applies.

## Minor findings — triaged, NOT changed (as instructed)
apply config reload, `_run_detection` cap order, TTL sweep, `details.contains` LIKE, global edit text handler, `_SERVICE_RE` single word, migration PG branch, analyst duplicate/template checks, IntegrityError race test.

## Constraints honored
INSERT-only apply; `require_owner` + handler ordering preserved; client answer never blocked (fire-and-forget detection kept).

## Verification
Covering tests (targeted):
```
.venv/bin/python -m pytest tests/unit/test_crews_weekly_review.py tests/unit/test_crews_godfather_analyst.py tests/unit/test_selfimprove_apply.py tests/unit/test_selfimprove_proposals.py tests/unit/test_godfather_proposal_callbacks.py tests/unit/test_godfather_proposal_notify.py tests/unit/test_selfimprove_detect.py tests/unit/test_crews_godfather_db.py -q -p no:cacheprovider --no-cov
84 passed, 1 warning in 5.16s
```
Full suite (baseline 2173 → 2199, +26 new tests):
```
.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov
2199 passed, 7 skipped, 95 warnings in 24.10s
```
Ruff (matches house-rules hook scope `src/ tests/`):
```
.venv/bin/ruff check src/ tests/
All checks passed!
```
Pre-commit hook passed on commit (`kucni-red ... Passed`).

## TDD note
All new tests were written first and observed failing (RED: 23 failures — missing `mark_proposal_notified`, `_process_content_gap`, verdict changes, apply/detect/notify changes), then implemented to GREEN. One loop-level test initially failed because its `controlled_sleep` recursed into the patched `asyncio.sleep` (it contained `await asyncio.sleep(0)`); aligned it with the existing strategist-path tests (no inner sleep) — the existing tests do the same.

---

# Final Fix — approve-missing-fields dead-end (stopgap fix)

## Status
DONE — all targeted + full suite green, ruff clean, committed.

## Commit
`fix: neuspešna primena ostaje pending (owner moze edit+retry) + reasons u notifikaciji`

## Changes
- `src/godfather/telegram/proposal_callbacks.py` — `gap_approve_handler`: on failed `apply_proposal` keep decision `pending` (owner can tap Izmeni + retry); only a conflict (`"već postoji"`) sets `rejected`. Failure reply now suggests editing (`✏️ Izmenite predlog i pokušajte ponovo: {msg}`) instead of implying it's dead. `applied`/`conflict` logging unchanged; nothing logged on recoverable failure.
- `src/godfather/telegram/proposal_notify.py` — `notify_owner_proposal(..., reasons=None)`; when present, appends reasons to analysis line: `[Analiza: risk — nedostaje cena, nedostaje trajanje]`.
- `src/crews/godfather/weekly_review.py` — `_process_content_gap` passes `verdict["reasons"]` through to the notification.
- Tests: +`test_approve_failed_apply_keeps_pending_for_edit_retry` (apply `(False, "nedostaje cena")` → status NOT changed, no rejected log, reply suggests edit/retry), +`test_notify_includes_reasons_when_present`, weekly-review test asserts reasons forwarded. Existing conflict/idempotency tests unchanged and passing.

## Verification
Targeted:
```
.python -m pytest tests/unit/test_godfather_proposal_callbacks.py tests/unit/test_godfather_proposal_notify.py tests/unit/test_crews_weekly_review.py -q -p no:cacheprovider --no-cov
29 passed
```
Full suite:
```
.python -m pytest tests/unit -q -p no:cacheprovider --no-cov
2201 passed, 7 skipped, 91 warnings
```
Ruff on changed files: `All checks passed!`

## Concerns
- `gap_edit_text_handler` only supports `name price duration` free text for service proposals; other gap types (location/schedule/KB) still have no in-chat edit path, so a `location` missing address remains unfixable via Telegram even though status stays pending. Out of scope for this stopgap.
