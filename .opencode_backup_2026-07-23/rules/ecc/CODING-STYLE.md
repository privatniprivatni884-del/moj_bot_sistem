# Pravila stila (adapted from ECC)

## Immutability
- Uvek kreiraj nove objekte, nikad ne mutiraj postojeće
- Nema izuzetaka

## KISS / DRY / YAGNI
- Najjednostavnije rešenje koje radi
- Bez duplikacije koda
- Ne gradi spekulativne feature-e

## Organizacija fajlova
- Mnogo manjih fajlova > nekoliko velikih
- 200-400 linija po fajlu, max 800
- Organizacija po domenu/feature-u, ne po tipu

## Error handling
- Eksplicitno na svakom nivou
- User-friendly poruke na srpskom
- Logovanje detaljnog konteksta pre crash-a

## Input validacija
- Uvek na sistemskim granicama (API, user input, file)
- Fail fast sa jasnom porukom

## Imenovanje
- Promenljive i funkcije: `snake_case` (Python)
- Klase: `PascalCase`
- Konstante: `UPPER_SNAKE_CASE`
- Booleans: `is_`, `has_`, `should_` prefiksi
