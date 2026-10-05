"""Fixture za prave Postgres testove (DGR-50).

Problem koji ovo rjesava: `tests/integration/conftest.py:183` ima session-scoped
`autouse` fixture koji globalno patchuje `get_sessionmaker` na SQLite sessionmaker.
Zato svaki test u `tests/integration/` dobija SQLite bez obzira na
`TEST_DATABASE_URL` - nijedan nije mogao vidjeti Postgres-specific gresku
(DGR-43 je tako prosao zeleno zato sto SQLite prihvata int u bool kolonu).

Zato Postgres testovi zive u `tests/postgres/`, van scope integration conftesta.

Dizajn: zasebna TEST baza, drop+recreate jednom po sesiji.
  - izolacija od produkcijskog `moj_bot_sistem` (fixture odbija produkcijski URL)
  - shema se gradi iz PRAVIH modela, pa schema drift pogađa test odmah

Namjena: svaki novi `text()` bind parametar se provjeri nad pravim Postgresom
prije nego zaigra na produkciji.

Skipsa se ako TEST_DATABASE_URL nije podesen.
"""

import os
from urllib.parse import urlparse, urlunparse

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_URL_ENV = "TEST_DATABASE_URL"
ADMIN_DB = "postgres"
PRODUCTION_DB = "moj_bot_sistem"


def _require_url() -> str:
    url = os.environ.get(TEST_URL_ENV)
    if not url:
        pytest.skip(f"{TEST_URL_ENV} nije podesen (pravi Postgres za testove)")
    return url


def _swap_db(url: str, dbname: str) -> str:
    u = urlparse(url)
    return urlunparse(u._replace(path=f"/{dbname}"))


def db_cfg_from_url(url: str | None = None):
    """TEST_DATABASE_URL -> DatabaseConfig (bot_publisher sam pravi sessionmaker)."""
    from src.config import DatabaseConfig

    u = urlparse(url or _require_url())
    return DatabaseConfig(
        host=u.hostname or "127.0.0.1",
        port=u.port or 5432,
        user=u.username or "bot",
        password=u.password or "",
        database=(u.path or f"/{PRODUCTION_DB}").lstrip("/"),
    )


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def pg_url() -> str:
    """TEST_DATABASE_URL, provjeren; drop+recreate test bazu jednom po sesiji.

    Vraća string (ne engine) namjerno: session-scope engine bi se zalijepio za
    session event loop, pa bi ga function-scope testovi koristili s drugog
    loop-a. Svaki test pravi svoj engine iz ovog stringa.
    """
    url = _require_url()
    dbname = (urlparse(url).path or f"/{PRODUCTION_DB}").lstrip("/")
    if dbname in ("", PRODUCTION_DB):
        pytest.fail(
            f"TEST_DATABASE_URL mora pokazivati na test bazu, ne na '{dbname}'. "
            "Ovaj fixture DROP-uje bazu - produkcija se ne smije koristiti."
        )

    admin = create_async_engine(_swap_db(url, ADMIN_DB), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    finally:
        await admin.dispose()
    return url


@pytest.fixture
def pg_tables() -> list[str]:
    """Koje father tabele test treba. Podrazumijevano samo `bot_registry`.

    Ne pravi se CIJELA father shema: `Base.metadata.create_all` za `father` pada
    jer `f_cohort_assignment_ttl` ima FK na `f_experiments` koja ne postoji u toj
    shemi (vidi DGR-51). Na postojecej produkciji se to ne vidi jer
    `checkfirst=True` preskace postojece tabele; samo na svezi bazi pukne.
    Zato fixture pravi tacno tabele koje test trazi.
    """
    return ["bot_registry"]


@pytest_asyncio.fixture
async def father_schema(pg_url: str, pg_tables: list[str]):
    """Tražene `father` tabele iz pravih modela, ociscene posle testa."""
    import src.models.father  # noqa: F401  (registruje modele u Base.metadata)
    from src.database import init_schema
    from src.models.base import Base

    schema = "father"
    engine = create_async_engine(pg_url)
    try:
        await init_schema(engine, schema)
        wanted = {f"{schema}.{name}" for name in pg_tables}
        tables = [
            t for t in Base.metadata.sorted_tables if f"{schema}.{t.name}" in wanted
        ]
        missing = wanted - {f"{schema}.{t.name}" for t in tables}
        assert not missing, f"Tabela nije u Base.metadata: {sorted(missing)}"

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=tables, checkfirst=True)

        yield engine
    finally:
        # Cistka ne smije maskirati originalnu gresku (vidi DGR-52).
        try:
            async with engine.begin() as conn:
                for name in pg_tables:
                    await conn.execute(
                        text(f'DELETE FROM "{schema}"."{name}"')
                    )
        finally:
            await engine.dispose()


@pytest_asyncio.fixture
async def father_session(father_schema):
    """Sessionmaker nad `father` shemom test baze."""
    return async_sessionmaker(father_schema, expire_on_commit=False)


@pytest.fixture
def bot_master_key(monkeypatch):
    """Validan privremeni BOT_MASTER_KEY (32 bajta = 64 hex) za create_bot."""
    key = os.urandom(32).hex()
    monkeypatch.setenv("BOT_MASTER_KEY", key)
    return key
