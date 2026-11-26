# ADR 002: Refactor src/handlers/guidance_owner.py (420 lines)

## Context
src/handlers/guidance_owner.py has 420 lines, handling owner onboarding, guidance, and setup flows.

## Decision
Split into logical modules:
- `src/handlers/guidance_owner/__init__.py` - router registration and exports
- `src/handlers/guidance_owner/handlers.py` - message/callback handlers
- `src/handlers/guidance_owner/keyboards.py` - inline/reply keyboards
- `src/handlers/guidance_owner/states.py` - FSM states for guidance flows
- `src/handlers/guidance_owner/services.py` - business logic (onboarding, setup flows)

## Consequences
- Each file < 400 lines
- Clear separation of concerns
- Easier testing and maintenance
- Import paths updated in router registration