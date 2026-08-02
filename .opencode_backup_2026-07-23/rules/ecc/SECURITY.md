# Bezbednosne smernice (adapted from ECC)

## Obavezne provere pre svakog commit-a
- [ ] Nema hardkodiranih secret-a (API keys, passwordi, tokeni)
- [ ] Svi user input-i su validirani
- [ ] SQL injection prevencija (SQLAlchemy parametri, ne f-stringovi)
- [ ] Error poruke ne cure sensitive podatke
- [ ] AES256 enkripcija tokena (po plan.md)

## Secret Management
- NIKAD ne hardkoduj secrete u source kodu
- Uvek .env ili config.toml sa AES256 enkripcijom
- Validiraj da su required secret-i prisutni pri startu
- Rotiraj secrete koji su potencijalno eksponirani

## Security Response
Ako se nađe security problem:
1. STOP odmah
2. Konsultuj `agents/ecc-security-reviewer`
3. Popravi Critical probleme pre nastavka
4. Rotiraj eksponirane secrete
5. Pregledaj ceo codebase za slične probleme

## Python specifično
- Koristi `bandit` za statičku security analizu: `bandit -r src/`
- Koristi `python-dotenv` za .env fajlove
