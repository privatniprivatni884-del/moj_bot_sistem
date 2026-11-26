# ADR 005: Refactor src/handlers/booking/booking_core.py (401 lines)

## Context
src/handlers/booking/booking_core.py has 401 lines, handling core booking logic.

## Decision
Split into logical modules:
- `src/handlers/booking/booking_core/__init__.py` - router registration and exports
- `src/handlers/booking/booking_core/handlers.py` - message/callback handlers
- `src/handlers/booking/booking_core/keyboards.py` - inline/reply keyboards
- `src/handlers/booking/booking_core/states.py` - FSM states for booking flows
- `src/handlers/booking/booking_core/services.py` - business logic (booking CRUD, validation)

## Consequences
- Each file < 400 lines
- Clear separation of concerns
- Easier testing and maintenance
- Import paths updated in router registration