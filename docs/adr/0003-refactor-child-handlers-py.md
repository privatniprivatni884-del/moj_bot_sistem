# ADR 003: Refactor src/bot/child/handlers.py (418 lines)

## Context
src/bot/child/handlers.py has 418 lines, handling child bot command/message processing.

## Decision
Split into logical modules:
- `src/bot/child/handlers/__init__.py` - router registration and exports
- `src/bot/child/handlers/commands.py` - command handlers (/start, /help, etc.)
- `src/bot/child/handlers/callbacks.py` - callback query handlers
- `src/bot/child/handlers/states.py` - FSM states for child bot flows
- `src/bot/child/handlers/services.py` - business logic (message processing)

## Consequences
- Each file < 400 lines
- Clear separation of concerns
- Easier testing and maintenance
- Import paths updated in router registration