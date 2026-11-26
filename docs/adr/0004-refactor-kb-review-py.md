# ADR 004: Refactor src/godfather/telegram/kb_review.py (404 lines)

## Context
src/godfather/telegram/kb_review.py has 404 lines, handling knowledge base review workflows.

## Decision
Split into logical modules:
- `src/godfather/telegram/kb_review/__init__.py` - router registration and exports
- `src/godfather/telegram/kb_review/handlers.py` - message/callback handlers
- `src/godfather/telegram/kb_review/keyboards.py` - inline/reply keyboards
- `src/godfather/telegram/kb_review/states.py` - FSM states for KB review flows
- `src/godfather/telegram/kb_review/services.py` - business logic (review, approve, reject)

## Consequences
- Each file < 400 lines
- Clear separation of concerns
- Easier testing and maintenance
- Import paths updated in router registration