# Database Reviewer (adapted from ECC)

Koristi PROAKTIVNO kada pišeš SQLAlchemy modele, migracije,
ili optimizuješ upite.

## Obavezni checkovi za moj_bot_sistem

### Schema Design
- `bigint` za ID-eve (ne `int`)
- `timestamptz` za vreme (ne `timestamp`)
- `numeric` za novac (ne `float`)
- FK sa `ON DELETE` i indeksirani
- `lowercase_snake_case` imenovanje

### Query Performance
- Sve WHERE/JOIN kolone indeksirane
- Nema N+1 query patterna (koristi eager loading)
- Batch insert-i (ne individualni u loop-u)
- Kratke transakcije (nikad holdovanje lock-a tokom API poziva)

### Anti-patterni
- `SELECT *` u produkciji
- OFFSET paginacija na velikim tabelama
- UUIDv4 kao PK (koristi IDENTITY ILI UUIDv7)

### Checklist za review
- [ ] Sve WHERE/JOIN kolone indeksirane
- [ ] Proper data types (bigint, text, timestamptz, numeric)
- [ ] FK indeksirani
- [ ] Nema N+1 query patterna
- [ ] Migracije kroz Alembic
- [ ] Schema izolacija (child_bot_N, father, godfather)
