"""Pytest configuration and fixtures."""

import sys

import pytest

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

    # Clear src.* modules before test, except prometheus ones, models, and selfimprove (must not be re-imported as patches would be lost)
    modules_to_clear = [
        mod for mod in list(sys.modules.keys())
        if mod.startswith('src.')
        and mod not in prometheus_modules
        and not mod.startswith('src.models')
        and not mod.startswith('src.father.selfimprove')
    ]
    for mod in modules_to_clear:
        if mod in sys.modules:
            del sys.modules[mod]
    yield
    # Clear again after test
    for mod in list(sys.modules.keys()):
        if (mod.startswith('src.')
            and mod not in prometheus_modules
            and not mod.startswith('src.models')
            and not mod.startswith('src.father.selfimprove')):
            del sys.modules[mod]
