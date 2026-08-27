# Pravila projekta: moj_bot_sistem

Kućni red (dopune, dijagnoza, plan): `docs/KUCNI-RED.md`.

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
- Ceo suite zelen pre commit-a: `python -m pytest -q`
- **Pokrivenost ≥ 90%** (`--cov-fail-under=90` u `pyproject.toml`). Nova funkcija ne sme da obori ukupnu pokrivenost.

## Test Analysis (obavezno nakon `pytest`)
- **Nakon svakog pokretanja testova** automatski analiziraj izlaz i daj konkretne predloge za rešavanje:
  1. **Failed/Error testovi** — uzmi traceback, identifikuj root cause, predloži fix
  2. **Skipped testovi** — proveri zašto su preskočeni (`@pytest.mark.skip`, missing deps, conditional), predloži da li vratiti ili obrisati
  3. **Coverage issues** — ako je < 90% ili padala pokrivenost, pokaži koje fajlove/funkcije nedostaju testovi
  4. **Performance** — identifikuj testove > 1s (ili top 10 najsporijih), predloži optimizaciju (fixture scope, mock, parallelizacija)
  5. **Warning patterns** — grupiši ponavljajuće warning-e (deprecation, resource, thread), predloži fix ili suppression
- Format analize: kratak sažetak + tabela sa prioritetom (Critical/High/Medium/Low) + konkretan next step za svaki item
- Ovo pravilo VAŽI ZA SVE pytest pozive (unit, integration, e2e, scripts)

## Code review
- **Obavezan pre svakog merge-a** u `dev` ili `main`
- Koristi `code-review` skill (dvosna provera: Standards + Spec)
- Ako ima Critical ili Important nalaza → ne merge-ujem dok se ne popravi
- Prijavljujem ti samo sažetak: "Review čist" ili "Nađeno X problema, evo detalja"
- **Health-score gate:** pre merge-a pokreni `scripts/check_house_rules.sh`; score < 80 ili regresija metrika → blokira merge.

## Kvalitet koda (enforcement)
- **`src/*.py` ne sme preći 400 linija.** Novi fajl preko 400 se ne prima; postojeći se planira za split. (Provera u `scripts/check_house_rules.sh`.)
- `ruff check src/ tests/` čisto pre commit-a.
- Bez komentara osim ako se traže; bez emoji-ja osim ako se traže.
- Korisnički vidljive poruke: srpski.

## Zavisnosti, ops i odluke
- **Major dep upgrade = odluka vlasnika** (posebno `cryptography`, `pydantic-core`). Patch/minor: mesečni refresh + ceo suite.
- **Vlasnik odobrava:** promene crontab-a, arhitektonske zahvate, sve što dira pravu bazu, brisanje podataka.
- Backup: `scripts/backup.sh` (noćni cron, rotacija 14 dana, mesečni restore-verify).
- **Nivo verifikacije tvrdnji:** razlikuj "potvrđeno" (provereno izvršavanjem: test, komanda, fajl, log) od "procena/preporuka" (zaključak bez provere). **Pretpostavku nikad ne prikazuj kao činjenicu** — pre tvrdnje o config-u/environmentu proveri stvarno stanje (npr. env procesa), ne izvodi zaključke iz parcijalnih dokaza.
- Ako nisam siguran → **pitam, ne pretpostavljam.**

## ECC pravila (referenca — učitavaju se kroz `opencode.json` instructions)
Detaljne smernice:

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
| Agent | Lokacija | Kad se koristi |
|-------|----------|----------------|
| Security Reviewer | `.opencode/agents/ecc-security-reviewer.md` | Posle koda sa user input-om, auth-om, sensitive podacima |
| Database Reviewer | `.opencode/agents/ecc-database-reviewer.md` | Pri pisanju modela, migracija, upita |
