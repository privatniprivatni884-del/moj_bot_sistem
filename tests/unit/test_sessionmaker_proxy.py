"""Test SessionMakerProxy bez pickle metode."""
import copy

import pytest

from src.persistence import register_sessionmaker


def test_sessionmaker_proxy_deepcopy():
    """Proxy mora raditi sa copy.deepcopy."""
    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    copied = copy.deepcopy(proxy)
    assert copied is proxy
    assert copied() == "session"


def test_sessionmaker_proxy_not_picklable():
    """Proxy ne sme biti picklable."""
    import pickle

    def dummy_sm():
        return "session"

    proxy = register_sessionmaker("test_key", dummy_sm)
    with pytest.raises(TypeError):
        pickle.dumps(proxy)
