# Glossary

> **Source:** Generated from grill session for: Refaktoring 5 velikih fajlova (>400 linija) na manje module:
1. src/handlers/promotion.py (427 linija) - split na manje module
2. src/handlers/guidance_owner.py (420 linija) - split na manje module  
3. src/bot/child/handlers.py (418 linija) - split na manje module
4. src/godfather/telegram/kb_review.py (404 linija) - split na manje module
5. src/handlers/booking/booking_core.py (401 linija) - split na manje module

Svaki fajl treba da se podeli na logičke module (handlers, services, utils, keyboards, itd.) sa očuvanom funkcionalnošću. Pravila: max 400 linija po fajlu, logička grupacija, očuvanje import putanja.

## Terms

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
