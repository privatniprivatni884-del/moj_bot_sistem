# TICKET-003: Fix existing tests failing due to SQLite schema limitation

## Description
Fix postojeće testove koji pucaju zbog SQLite ne podržava schema (father schema, FK constraints, etc.). Identify all failing tests, categorize by root cause, and implement fixes. Prioritize: father schema tests, FK constraint tests, cross-schema FK tests.

## Acceptance Criteria
- [ ] Criterion 1
- [ ] Criterion 2

## Dependencies
TICKET-001, TICKET-002
