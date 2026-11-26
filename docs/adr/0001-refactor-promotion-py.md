# ADR 001: Refactor src/handlers/promotion.py (427 lines)

## Context
src/handlers/promotion.py has 427 lines, exceeding the 400-line limit. It handles promotion creation, editing, listing, and management.

## Decision
Split into logical modules:
- `src/handlers/promotion/__init__.py` - router registration and exports
- `src/handlers/promotion/handlers.py` - message/callback handlers
- `src/handlers/promotion/keyboards.py` - inline/reply keyboards
- `src/handlers/promotion/states.py` - FSM states for promotion flows
- `src/handlers/promotion/services.py` - business logic (CRUD operations)

## Consequences
- Each file < 400 lines
- Clear separation of concerns
- Easier testing and maintenance
- Import paths updated in router registration