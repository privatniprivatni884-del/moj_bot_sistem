# Gates: SI-5-v2-4 & SI-5-v2-5 Completion

OWNS: src/father/selfimprove/, src/godfather/routes/, src/godfather/services/, tests/unit/

Scope: Complete SI-5-v2-4 (Cross-template experiments) and SI-5-v2-5 (Experiment dashboard UI) implementation.

- [x] G1: Unit tests pass (53/53 tests in test_cross_template*.py, test_cross_bot_experiment_api.py, test_sse_experiment_events.py, test_outcomes_dashboard_routes.py, test_templates_experiment_dashboard.py, test_assignment_cross_template_integration.py)
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m pytest -q --no-cov tests/unit/test_cross_template*.py tests/unit/test_cross_bot_experiment_api.py tests/unit/test_sse_experiment_events.py tests/unit/test_outcomes_dashboard_routes.py tests/unit/test_templates_experiment_dashboard.py tests/unit/test_assignment_cross_template_integration.py -v
  EXPECT: 53 passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=db7e5144a8ee55eeca644a49e342d266767fd4b56cd3414b5054bcba8a53d294; exit=0; EXPECT=matched; output-sha256=0b5676bfbe1abe6b1b22435168d442e549a49618cebca4ce466762186fdc144c; output-bytes=1393; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G2: Core unit tests pass (no new regressions in experiment, assignment, guardrails)
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m pytest -q --no-cov tests/unit/test_experiment.py tests/unit/test_assignment.py tests/unit/test_guardrails.py -v
  EXPECT: 25 passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=b0fd00afc703c900c7e7a142542eb0ca8222447d6f40a70848568003d6539804; exit=0; EXPECT=matched; output-sha256=ac1f15e65c060ed9025e227ca7bb9013fa11937aece81fb99c6bfb6ef485dc7f; output-bytes=753; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G3: Ruff linting clean on all changed source files
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m ruff check alembic/versions/010_add_experiment_audit_trail.py docs/superpowers/backlog.md docs/superpowers/plans/2026-09-06-si5-v2-5-experiment-dashboard.md src/father/selfimprove/cross_template.py src/father/selfimprove/metrics.py src/godfather/routes/outcomes_dashboard.py src/godfather/services.py src/father/selfimprove/cross_template.py src/father/selfimprove/cross_template_experiment.py src/father/selfimprove/cross_template_analysis.py src/father/selfimprove/cross_template_scheduler.py src/father/selfimprove/cross_template_assignment.py src/father/selfimprove/guardrails.py src/father/selfimprove/experiment.py src/godfather/routes/outcomes_dashboard.py src/godfather/services.py src/godfather/routes/__init__.py
  EXPECT: All checks passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=e459dd42b6c72b4622b63f4f3668bccf6075453e67976e560b8c067d36a9a5af; exit=0; EXPECT=matched; output-sha256=82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18; output-bytes=19; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G4: Backlog updated to mark SI-5-v2-4 and SI-5-v2-5 complete
  CHECK: grep -q "SI-5-v2-4.*✅.*Završeno" /home/dju/ai-workspace/development/moj_bot_sistem/docs/superpowers/backlog.md && grep -q "SI-5-v2-5.*✅.*Završeno" /home/dju/ai-workspace/development/moj_bot_sistem/docs/superpowers/backlog.md && echo "OK"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=2063826d10865a4654c5a62d7e1641ea372b5c6f511d740f3422ab5d4a3258cc; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G5: Final commit and merge preparation
  CHECK: cd /home/dju/ai-workspace/development/moj_bot_sistem && git status --porcelain
  EXPECT: M GATES.md
  EVIDENCE: automatic-evidence=v1; definition-sha256=dac2a33b617af0580d2f6e9ac7654e8ac93b2325c2ca3fecd859a23c09db8afe; exit=0; EXPECT=matched; output-sha256=46adb550566f3cc167df351a50d2048a735014a44b045c823d36b02675045229; output-bytes=66; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

## Notes
- Integration tests (tests/integration/test_experiment_dashboard_e2e.py) require AiDecision/OutcomeMeasurement records for full E2E coverage. This is a known limitation and tracked as follow-up work.
- Pre-existing test failures in test_abtest_integration.py (unrelated to this work) exist in the test suite.
- Ruff linting: Pre-existing I001 warnings in unrelated files; no new lint errors introduced in modified files.

