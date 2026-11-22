# Lokalni razvoj sa PostgreSQL

## Pokretanje PostgreSQL baze

Projekat koristi PostgreSQL za integracione testove. SQLite **ne radi** za integracione testove zbog fundamentalnog ograničenja `ATTACH DATABASE` (per-connection schema cache).

### Pokretanje PostgreSQL kontejnera

```bash
# Pokreni PostgreSQL kontejner
docker run -d \
  --name moj_bot_sistem_postgres \
  -p 5432:5432 \
  -e POSTGRES_DB=moj_bot_sistem \
  -e POSTGRES_USER=bot \
  -e POSTGRES_PASSWORD=citest \
  postgres:16-alpine

# Proveri da li je baza spremna
docker exec moj_bot_sistem_postgres pg_isready -U bot -d moj_bot_sistem
```

### Postavljanje environment varijable

```bash
export DATABASE_URL="postgresql+asyncpg://bot:citest@127.0.0.1:5432/moj_bot_sistem"
```

### Pokretanje testova

```bash
# Svi integracioni testovi (sa PostgreSQL)
DATABASE_URL="postgresql+asyncpg://bot:citest@127.0.0.1:5432/moj_bot_sistem" \
  pytest tests/integration -v

# Paralelno izvršavanje sa pytest-xdist
DATABASE_URL="postgresql+asyncpg://bot:citest@127.0.0.1:5432/moj_bot_sistem" \
  pytest tests/integration -n auto -v

# Samo fresh-install test (PostgreSQL)
DATABASE_URL="postgresql+asyncpg://bot:citest@127.0.0.1:5432/moj_bot_sistem" \
  pytest tests/unit/test_fresh_install.py::test_fresh_install_pg -v
```

### CI Environment

CI koristi PostgreSQL sa sledećim podešavanjima (`.github/workflows/ci.yml`):
- PostgreSQL 16 Alpine
- Port 5433 (mapiran na 5432 u kontejneru)
- `DATABASE_URL=postgresql+asyncpg://bot:citest@127.0.0.1:5433/moj_bot_sistem`

### Zašto ne SQLite?

Integracioni testovi koriste `ATTACH DATABASE` za multiple schema (`father`, `father2`, `godfather`). SQLite ima **fundamentalno ograničenje**: `ATTACH DATABASE` shema je vidljiva **samo u konekciji u kojoj je pozvan**. Svaka konekcija ima svoj privatni schema cache za attached baze. Ovo je **fundamentalno ograničenje SQLite-a** koje se ne može rešiti bez redizajna šeme ili korišćenja PostgreSQL-a.

### Troubleshooting

**Problem**: `too many clients already`
```bash
# Restartuj PostgreSQL kontejner
docker restart moj_bot_sistem_postgres
```

**Problem**: `relation "services" already exists`
```bash
# Obriši bazu i pokreni testove ponovo
docker stop moj_bot_sistem_postgres && docker rm moj_bot_sistem_postgres
# Potom pokreni kontejner ponovo (vide gore)
```

**Problem**: `ModuleNotFoundError: numpy/sklearn/joblib`
```bash
# Instaliraj dev dependencies
pip install -e ".[dev]"
```

## Pravila za testove

1. **Unit testovi** - rade sa SQLite (brzi, izolovani)
2. **Integracioni testovi** - zahtevaju PostgreSQL
3. **CI** koristi PostgreSQL (GitHub Actions sa `services.postgres`)
3. **Lokalno** - koristi Docker PostgreSQL kao gore navedeno