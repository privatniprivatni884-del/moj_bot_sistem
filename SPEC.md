# Specification

## Intent
Refaktoring 5 velikih fajlova (>400 linija) na manje module.

Cilj je podeliti veliki fajlove na manje, logičke module sa očuvanom funkcionalnošću.

Ključni domenski pojmovi: Refactoring, Module Split, Handler, Service, Utility.

## Goals
- Podeliti 5 velikih fajlova (>400 linija) na manje module (<400 linija)
- Očuvati svu postojeću funkcionalnost
- Logička grupacija koda (handlers, services, utils, keyboards, states)
- Očuvanje import putanja
- Max 400 linija po fajlu

## Non-Goals
- Menjanje eksterne funkcionalnosti
- Menjanje javnih API-ja
- Uvođenje novih zavisnosti

## Constraints
- Language: Python 3.11+
- Max 400 linija po fajlu
- Očuvanje import putanja
- Očuvanje funkcionalnosti
- Logička grupacija (handlers, services, utils, keyboards, states)

## Approaches
### Approach 1: Modular Split by Responsibility (Chosen)
Split each file by responsibility: handlers, services, utils, keyboards, states.

**Pros:** Clear separation of concerns, each file < 400 lines
**Cons:** Requires careful import management

### Approach 2: Split by Feature
Split by feature/domain rather than responsibility.

**Pros:** Feature-based organization
**Cons:** Can lead to scattered related logic

### Approach 3: Single Large Refactor
Rewrite entire file structure at once.

**Pros:** Clean slate
**Cons:** High risk, harder to review

**Chosen: Approach 1** — Modular split by responsibility, maintainable and reviewable.

## Data Model
| Term | Definition | Aliases |
|------|------------|---------|
| Refactoring | Restructuring existing code without changing external behavior | Code restructuring |
| Module Split | Dividing a large file into smaller, focused modules | Code splitting |
| Handler | Function that processes specific bot commands/events | Command handler |
| Service | Business logic layer separate from handlers | Business logic layer |
| Utility | Helper functions shared across modules | Helper, Util |
| Keyboard | Telegram inline/reply keyboard markup | Keyboard markup |
| Router | Aiogram router for grouping handlers | Router, Dispatcher |
| Middleware | Function that processes requests before handlers | Middleware |
| State Machine | FSM for managing multi-step user interactions | FSM, Finite State Machine |
| FSMContext | Aiogram context for storing FSM state data | FSM Context |
| Callback Query | Telegram callback from inline button press | Callback |
| Message Handler | Function processing incoming messages | Message handler |
| Callback Handler | Function processing callback queries | Callback handler |
| Router Registration | Process of adding router to dispatcher | Router include |
| Module Import Path | Python import statement path | Import path |
| Circular Import | Two modules importing each other | Import cycle |
| Single Responsibility | Principle that module has one reason to change | SRP |
| Cohesion | Degree to which module elements belong together | Cohesion |
| Coupling | Degree of interdependence between modules | Coupling |
| Max Line Limit | Maximum lines per file (400) | Line limit |
| Logical Grouping | Organizing code by functional domain | Domain grouping |
| Refactoring | Restructuring existing code without changing external behavior | Code restructuring |
| Module Split | Dividing a large file into smaller, focused modules | Code splitting |

## ADRs
# ADR 001: Fix FK declaration for f_cohort_assignment_ttl.experiment_id

## Context
Refaktoring 5 velikih fajlova (>400 linija) na manje module:
1. src/handlers/promotion.py (427 linija) - split na manje module
2. src/handlers/guidance_owner.py (420 linija) - split na manje module  
3. src/bot/child/handlers.py (418 linija) - split na manje module
4. src/godfather/telegram/kb_review.py (404 linija) - split na manje module
5. src/handlers/booking/booking_core.py (401 linija) - split na manje module

Svaki fajl treba da se podeli na logičke module (handlers, services, utils, keyboards, itd.) sa očuvanom funkcionalnošću. Pravila: max 400 linija po fajlu, logička grupacija, očuvanje import putanja.

The model `f_cohort_assignment_ttl` has a ForeignKey on `experiment_id` referencing `f_experiments.id`.
However, `f_experiments` model is not declared with `schema=FATHER_SCHEMA`, causing the FK target
resolution to fail when `create_all(father_tables)` is called on a fresh database.

## Decision
1. Add `schema=FATHER_SCHEMA` to `f_experiments` model `__table_args__`
2. Ensure `f_cohort_assignment_ttl.experiment_id` FK uses schema-qualified target: `father.f_experiments.id`
3. Create Alembic migration to add `f_experiments` to father schema

## Consequences
- `create_all(father_tables)` will work on fresh database
- Cross-schema FK resolution will work correctly
- Existing production data unaffected (checkfirst=True)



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

# ADR 002: Refactor src/handlers/guidance_owner.py 

... (truncated, see docs/adr/ for full ADRs)

## Risks
- Import path changes may break existing imports
- Circular import risk when splitting modules
- Functionality regression if not thoroughly tested
- Import path updates needed in router registration
