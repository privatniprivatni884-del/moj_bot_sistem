"""Pytest configuration and fixtures."""

import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine

# SQLAlchemy drži mapirane klase u slabom registry-ju. Pošto conftest ispod
# briše `src.*` iz `sys.modules`, klase koje test modul nije eksplicitno
# importovao ostaju bez ijedne jake reference i GC ih odnese; kasnija
# konfiguracija mapper-a tada puca (`KeyError: 'EmployeeService'`,
# `KeyError: 'Promotion'`) u zavisnosti od redosleda testova.
# Zato na prvom testu pinujemo klase iz inicijalnog (collection-time)
# registry-ja — do tada su svi model moduli uvezeni i registrovani.
_MAPPED_CLASSES: list[type] = []
_MAPPED_CLASSES_PINNED = False


def _pin_mapped_classes() -> None:
    global _MAPPED_CLASSES_PINNED

    if _MAPPED_CLASSES_PINNED:
        return
    try:
        from src.models.base import Base
    except ImportError:
        return
    classes = [mapper.class_ for mapper in Base.registry.mappers]
    if not classes:
        return
    _MAPPED_CLASSES.extend(classes)
    _MAPPED_CLASSES_PINNED = True


@pytest.fixture(autouse=True)
def clear_module_cache():
    """Clear module cache before each test to ensure fresh config loading."""
    _pin_mapped_classes()

    # Modules that have prometheus metrics - don't clear these
    prometheus_modules = {
        'src.father.observability.circuit_breaker',
        'src.father.observability.metrics',
        'src.godfather.orchestrator.selection',
        'src.godfather.orchestrator.lifecycle',
        'src.services.bot_cloner',
    }

    # Clear src.* modules before test, except prometheus ones
    modules_to_clear = [
        mod for mod in list(sys.modules.keys())
        if mod.startswith('src.') and mod not in prometheus_modules
    ]
    for mod in modules_to_clear:
        if mod in sys.modules:
            del sys.modules[mod]
    yield
    # Clear again after test
    for mod in list(sys.modules.keys()):
        if mod.startswith('src.') and mod not in prometheus_modules:
            del sys.modules[mod]


# --- Database fixtures for test isolation ---

@pytest.fixture
def tmp_db_path(tmp_path: Path) -> str:
    """
    Provide a unique SQLite database path per test.
    Each test gets its own database file in tmp_path.
    """
    db_file = tmp_path / "test.db"
    return f"sqlite+aiosqlite:///{db_file}"


@pytest.fixture
def sync_db_url(tmp_db_path: str) -> str:
    """Synchronous SQLite URL for Alembic migrations."""
    return tmp_db_path.replace("sqlite+aiosqlite://", "sqlite://")


@pytest.fixture
async def db_engine(tmp_db_path: str):
    """Async SQLAlchemy engine with unique database per test."""
    engine = create_async_engine(tmp_db_path, echo=False)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def sync_engine(sync_db_url: str):
    """Synchronous SQLAlchemy engine for Alembic migrations."""
    engine = create_engine(sync_db_url, echo=False)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db_session_maker(db_engine):
    """Session maker bound to the test database engine."""
    from sqlalchemy.ext.asyncio import async_sessionmaker
    return sessionmaker(db_engine, class_=sessionmaker, expire_on_commit=False)
