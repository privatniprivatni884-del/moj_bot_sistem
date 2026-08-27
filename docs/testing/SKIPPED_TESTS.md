# Skipped Tests Documentation

## Conditionally Skipped (Expected - require external deps)

| Test | Skip Reason | Required For |
|------|-------------|--------------|
| test_frizer_e2e_smoke | BOT_TOKEN not set | E2E against real Telegram |
| test_postgres_schemas_created | No Postgres | Postgres integration |
| test_models_query_through_schemas | No Postgres | Postgres integration |
| test_schema_isolation | No Postgres | Postgres integration |
| test_fresh_install_pg | DATABASE_URL not set | Fresh install PG test |
| test_employee_without_telegram_still_notifies_owner | Missing mock | Notification test |
| test_start_unknown_invite_code_logs_warning | Conditional | Invite code test |
| test_shows_back_instruction_after_appointments | Conditional | UI test |
| test_add_employee_notification_failure_logs_and_informs | Conditional | Notification test |
| test_push_called_after_log | Missing father | Feature request pipeline |
| test_push_failure_does_not_crash | Missing father | Feature request pipeline |

These tests run in CI with proper environment. No action needed locally.
