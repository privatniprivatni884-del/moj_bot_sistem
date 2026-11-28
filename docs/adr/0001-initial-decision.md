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
