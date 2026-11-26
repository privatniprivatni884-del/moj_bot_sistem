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

