# Test Checklist

> Svi mogući testovi za sistem. Služi za praćenje napretka.

## Database

- [x] T001 — Child bot šema: tabele postoje
- [x] T002 — search_path na pool konekcijama
- [ ] T010 — Database: migracije rade kroz alembic (ako se koristi)
- [ ] T011 — Database: rollback nakon greške

## Botovi

- [x] T003 — Father bot registracija kod Godfather-a
- [x] T004 — Komanda `/pomoc`
- [x] T012 — Child bot startuje i odgovara na Telegram komande
- [ ] T013 — Booking flow: odabir usluge do kraja
- [ ] T014 — Booking flow: potvrda termina
- [ ] T015 — Booking flow: otkazivanje termina
- [ ] T016 — Pitanja: questions_loop radi
- [ ] T017 — Pitanja: odgovaranje na pitanja

## Mreža

- [x] T006 — Godfather forward interval
- [x] T005 — Telegram API dostupnost (trenutno blokirano)
- [ ] T018 — Proxy konfiguracija za Telegram API (trenutno nije potrebno — API je dostupan)

## Web UI

- [x] T007 — Godfather login
- [x] T008 — Father lista
- [ ] T019 — Godfather dashboard: prikaz child botova
- [ ] T020 — Godfather dashboard: prikaz izveštaja
- [ ] T021 — Godfather dashboard: manualno slanje komandi

## Template

- [x] T009 — Template dodati (zubar, profesor)
- [ ] T022 — Template: kreiranje child bota iz template-a
- [ ] T023 — Template: validacija template fajla

## Integracija

- [ ] T024 — Father restart bez gubitka podataka
- [ ] T025 — Godfather restart bez gubitka podataka
- [ ] T026 — Child bot restart nakon pada
- [ ] T027 — Više child botova istovremeno
