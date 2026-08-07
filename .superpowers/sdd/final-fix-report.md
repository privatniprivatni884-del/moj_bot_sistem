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
