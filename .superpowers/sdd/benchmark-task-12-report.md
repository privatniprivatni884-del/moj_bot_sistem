# Benchmark Task 12: Fix N+1 Query in Booking Employee Availability

## Status: DONE

## Problem
`_assign_any_employee` in `src/handlers/booking/queries.py` exhibited a classic N+1 query pattern:
1. Query 1: `SELECT * FROM employees WHERE owner_id=? AND is_active=1` — fetches all active employees
2. Queries 2..N+1: For each employee, a separate `SELECT * FROM appointments WHERE employee_id=? AND appointment_date=? AND start_time < ? AND end_time > ? AND status IN (...)` — checks for conflicting appointments

With N employees, this made N+1 database round-trips.

## Solution
Replaced the loop with a single query using `NOT IN` subquery:

```python
busy_subq = (
    select(Appointment.employee_id)
    .where(
        Appointment.appointment_date == slot.day,
        Appointment.start_time < slot.end,
        Appointment.end_time > slot.start,
        Appointment.status.in_(["confirmed", "pending"]),
    )
)
stmt = (
    select(Employee.id)
    .where(Employee.owner_id == owner_id, Employee.is_active)
    .where(~Employee.id.in_(busy_subq))
    .limit(1)
)
result = await session.execute(stmt)
return result.scalar_one_or_none()
```

## Query Count: Before vs After
| Metric | Before | After |
|--------|--------|-------|
| Queries (best case, all free) | 2 | 1 |
| Queries (worst case, N employees all busy) | N+1 | 1 |
| Queries (typical, 5 employees) | 6 | 1 |

## Test Changes
Updated `TestAssignAnyEmployee` class:
- `test_returns_none_when_all_busy` — verifies `scalar_one_or_none()` returns None; asserts exactly 1 query
- `test_returns_free_employee` — verifies returns an employee ID; asserts exactly 1 query
- `test_query_uses_not_in_subquery` — verifies the compiled SQL contains `NOT IN`, references both `employees` and `appointments` tables

## Test Results
```
tests/unit/test_booking.py — 60 passed in 1.48s
tests/unit/test_scheduler.py + test_booking.py — 82 passed in 1.14s
```

## Concerns
None. The behavior is preserved: returns the first free employee ID, or None if all are busy.
