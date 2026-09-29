import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

database_url = os.environ.get(
    "DATABASE_URL",
    config.get_main_option("sqlalchemy.url", "sqlite+aiosqlite:///test.db"),
)

from src.models.base import Base

target_metadata = Base.metadata

FATHER_SCHEMA = "father"
GODFATHER_SCHEMA = "godfather"
CHILD_SCHEMA = "child"


def include_object(object, name, type_, reflected, compare_to):
    """Autogenerate cilja samo nove tabele sa schem-om u father/godfather.

    Child tabele (schema=None — per-bot runtime) se izostavljaju.
    Reflected tabele (postojeće) se uvek puste da bi `checkfirst` radio.
    """
    if type_ == "table" and not reflected:
        return getattr(object, "schema", None) in (FATHER_SCHEMA, GODFATHER_SCHEMA)
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
        include_object=include_object,
        version_table_schema=FATHER_SCHEMA if "postgresql" in database_url else None,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    is_sqlite = connection.dialect.name == "sqlite"
    if not is_sqlite:
        preparer = connection.dialect.identifier_preparer
        for schema in (FATHER_SCHEMA, GODFATHER_SCHEMA, CHILD_SCHEMA):
            quoted = preparer.quote_schema(schema)
            connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
        quoted_father = preparer.quote_schema(FATHER_SCHEMA)
        connection.execute(text(f"SET search_path TO {quoted_father}"))
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
        compare_type=True,
        include_object=include_object,
        version_table_schema=FATHER_SCHEMA if not is_sqlite else None,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    cfg = config.get_section(config.config_ini_section, {})
    cfg["sqlalchemy.url"] = database_url
    connectable = async_engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
        await connection.commit()
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
