# ADR-001: SQLite fresh-install test preskočen - migracije zahtevaju PostgreSQL

## Status
Prihvaćeno

## Kontekst
Test `test_fresh_install_full_schema` pada na SQLite zbog 30+ migracija sa PostgreSQL-specifičnom sintaksom:
- `ENUM` tipovi (SQLite ne podržava)
- `ALTER COLUMN TYPE` (SQLite ne dozvoljava)
- `CHECK` constraint-ovi sa složenim izrazima
- Surovi SQL sa `schema='father'` prefiksom

## Odluka
1. Označiti `test_fresh_install_full_schema` sa `@pytest.mark.postgres` (samo CI sa PostgreSQL)
2. Dodati PostgreSQL servis u CI workflow
3. `test_fresh_install_pg` postaje primarni test za fresh-install

## Posledice
- SQLite Entwickler okruženje: test se preskače (brži lokalni CI)
- CI: pun validacija na PostgreSQL (pravi produkcijski put)
- Održavanje: nema dupliranja migracionih logika za SQLite

## Alternatives Considered
- Opcija 2: SQLite varijante za sve migracije → odbačeno (dana rada, visok maintenance)
- Opcija 3 samo: testcontainers → složenije za GitHub Actions, PostgreSQL servis je dovoljan