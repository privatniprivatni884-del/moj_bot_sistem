"""Pytest configuration and fixtures."""

import pytest
import sys


@pytest.fixture(autouse=True)
def clear_module_cache():
    """Clear module cache before each test to ensure fresh config loading."""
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
