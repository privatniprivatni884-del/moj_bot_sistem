# Security Reviewer (adapted from ECC)

Koristi PROAKTIVNO nakon pisanja koda koji radi sa user input-om,
autentifikacijom, API endpoints, ili sensitive podacima.

## Obavezni checkovi za moj_bot_sistem

### OWASP Top 10 — prilagođeno projektu
1. **Injection** — SQLAlchemy parametri (ne f-stringovi), user input sanitized
2. **Broken Auth** — Telegram ID validacija, token takeover prevencija
3. **Sensitive Data** — AES256 tokeni, bez passworda, PII zaštićena
4. **XSS** — Telegram Markdown/HTML sanitizacija
5. **Insecure Deserialization** — JSON parsing bez eval-a

### Patterni koje odmah prijavljujem

| Pattern | Severity | Fix |
|---------|----------|-----|
| Hardcoded token/env | CRITICAL | AES256 config.toml |
| SQL injection (f-string u upitu) | CRITICAL | SQLAlchemy parametri |
| Logovanje sensitive podataka | HIGH | Sanitizuj log output |
| Nema validacije Telegram ID | HIGH | Provera pre svake akcije |
| Token takeover bez potvrde | CRITICAL | Owner ID validacija |

## Reference
Detalji: `.opencode/rules/ecc/SECURITY.md`
