# Specification

## Intent
Derived from grill session. See `.main-flow/grill-transcript.md`.

## Goals
- TBD from grill

## Non-Goals
- TBD from grill

## Constraints
- Language: python
- Test framework: pytest

## Approaches
- Approach 1: TBD
- Approach 2: TBD
- **Chosen:** TBD

## Data Model
From GLOSSARY:
# Glossary

> **Source:** Generated from grill session for: Refaktoring 5 velikih fajlova (>400 linija) na manje module:
1. src/handlers/promotion.py (427 linija) - split na manje module
2. src/handlers/guidance_owner.py (420 linija) - split na manje module  
3. src/bot/child/handlers.py (418 linija) - split na manje module
4. src/godfather/telegram/kb_review.py (404 linija) - split na manje module
5. src/handlers/booking/booking_core.py (401 linija) - split na manje module

Svaki fajl treba da se podeli na logičke module (handlers, services, utils, keyboards, itd.) sa očuvanom funkcionalnošću. Pravila: max 400 linija po fajlu, logička grupacija, očuvanje import putanja.

| Term | Definition | Aliases |
|------|------------|---------|
| Todo | A task item with title, description, and completion status | Task, Item |
| User | Person who creates and manages todos | Actor |


## ADRs
# ADR: Initial Architecture Decision

## Context
Refaktoring 5 velikih fajlova (>400 linija) na manje module:
1. src/handlers/promotion.py (427 linija) - split na manje module
2. src/handlers/guidance_owner.py (420 linija) - split na manje module  
3. src/bot/child/handlers.py (418 linija) - split na manje module
4. src/godfather/telegram/kb_review.py (404 linija) - split na manje module
5. src/handlers/booking/booking_core.py (401 linija) - split na manje module

Svaki fajl treba da se podeli na logičke module (handlers, services, utils, keyboards, itd.) sa očuvanom funkcionalnošću. Pravila: max 400 linija po fajlu, logička grupacija, očuvanje import putanja.

## Decision
TBD - to be resolved during grilling.

## Consequences
TBD


## Risks
- TBD
