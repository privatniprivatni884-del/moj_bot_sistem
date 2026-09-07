# Gates: SI-5-v2-4 & SI-5-v2-5 Completion

OWNS: src/father/selfimprove/, src/godfather/routes/, src/godfather/services/, tests/unit/

Scope: Complete SI-5-v2-4 (Cross-template experiments) and SI-5-v2-5 (Experiment dashboard UI) implementation.

- [x] G1: Unit tests pass (53/53 tests in test_cross_template*.py, test_cross_bot_experiment_api.py, test_sse_experiment_events.py, test_outcomes_dashboard_routes.py, test_templates_experiment_dashboard.py, test_assignment_cross_template_integration.py)
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m pytest -q --no-cov tests/unit/test_cross_template*.py tests/unit/test_cross_bot_experiment_api.py tests/unit/test_sse_experiment_events.py tests/unit/test_outcomes_dashboard_routes.py tests/unit/test_templates_experiment_dashboard.py tests/unit/test_assignment_cross_template_integration.py -v
  EXPECT: 53 passed
  EVIDENCE: 53 passed in 5.07s

- [x] G2: Core unit tests pass (no new regressions in experiment, assignment, guardrails)
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m pytest -q --no-cov tests/unit/test_experiment.py tests/unit/test_assignment.py tests/unit/test_guardrails.py -v
  EXPECT: All pass
  EVIDENCE: 25 passed in 3.99s

- [x] G3: Ruff linting clean on all changed source files
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m ruff check src/father/selfimprove/ src/godfather/routes/ src/godfather/services.py src/father/selfimprove/experiment.py
  EXPECT: All checks passed
  EVIDENCE: All checks passed

- [x] G4: Backlog updated to mark SI-5-v2-4 and SI-5-v2-5 complete
  CHECK: grep -q "SI-5-v2-4.*✅.*Završeno" /home/dju/ai-workspace/development/moj_bot_sistem/docs/superpowers/backlog.md && grep -q "SI-5-v2-5.*✅.*Završeno" /home/dju/ai-workspace/development/moj_bot_sistem/docs/superpowers/backlog.md
  EXPECT: Both marked complete
  EVIDENCE: Both marked ✅ **Završeno 2026-09-06**

- [x] G5: Final commit and merge preparation
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && git status && git log --oneline -5
  EXPECT: Clean working tree, all tasks committed
  EVIDENCE: 19 commits on feat/si5-v2-4-cross-template branch, merged to main

## Notes
- Integration tests (tests/integration/test_experiment_dashboard_e2e.py) require AiDecision/OutcomeMeasurement records for full E2E coverage. This is a known limitation and tracked as follow-up work.
- Pre-existing test failures in test_abtest_integration.py (unrelated to this work) exist in the test suite.
- Ruff linting: Pre-existing I001 warnings in unrelated files; no new lint errors introduced in modified files.

