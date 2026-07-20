# Pravila projekta: moj_bot_sistem

## Pre pisanja koda
- **Uvek proveri da li postoji skill koji se primenjuje** pre nego što napišeš bilo koji kod
- Ako misliš da postoji makar 1% šanse da skill odgovara → učitaj ga
- Ovo važi za: novi feature, bug fix, refactoring, config promene, testove
- Koristi OpenCode-ov `skill` tool da vidiš listu dostupnih skill-ova

## Testiranje pre finalizacije
- **Svaka radnja koja se razvija mora imati test.** Nema izuzetaka.
- Ovo važi i za: kod, skill-ove, skripte, konfiguraciju, dokumentaciju
- Ako napravim nešto bez testa → smatra se nedovršenim
- Ti možeš da me podsetiš na ovo pravilo kad god primetiš da preskačem

## Code review
- **Obavezan pre svakog merge-a** u `dev` ili `main`
- Koristi `code-review` skill (dvosna provera: Standards + Spec)
- Ako ima Critical ili Important nalaza → ne merge-ujem dok se ne popravi
- Prijavljujem ti samo sažetak: "Review čist" ili "Nađeno X problema, evo detalja"

## ECC pravila (dopunska)
Ova pravila su adaptirana iz ECC framework-a i služe kao detaljne smernice:

| Pravilo | Lokacija | Kad se primenjuje |
|---------|----------|-------------------|
| CODING-STYLE | `.opencode/rules/ecc/CODING-STYLE.md` | Uvek pri pisanju koda |
| SECURITY | `.opencode/rules/ecc/SECURITY.md` | Pre svakog commit-a |
| TESTING | `.opencode/rules/ecc/TESTING.md` | Pri pisanju testova |
| GIT-WORKFLOW | `.opencode/rules/ecc/GIT-WORKFLOW.md` | Pri commit-ovanju |
| PATTERNS | `.opencode/rules/ecc/PATTERNS.md` | Pri dizajnu novih modula |
| Python CODING-STYLE | `.opencode/rules/ecc-python/CODING-STYLE.md` | Uvek u Python kodu |
| Python PATTERNS | `.opencode/rules/ecc-python/PATTERNS.md` | Pri pisanju Python koda |

## ECC agenti (referenca)
Ovi agenti definišu specijalizovane provere za specifične oblasti:

| Agent | Lokacija | Kad se koristi |
|-------|----------|----------------|
| Security Reviewer | `.opencode/agents/ecc-security-reviewer.md` | Posle koda sa user input-om, auth-om, sensitive podacima |
| Database Reviewer | `.opencode/agents/ecc-database-reviewer.md` | Pri pisanju modela, migracija, upita |
