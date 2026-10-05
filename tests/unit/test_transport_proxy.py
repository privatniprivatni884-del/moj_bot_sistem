import sys
from pathlib import Path
from typing import Literal, Optional

# Ensure project root on path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src import config

# Ensure models are fully defined
try:
    config.TransportConfig.model_rebuild(_types_namespace=globals())
    config.ProxyConfig.model_rebuild(_types_namespace=globals())
    config.Config.model_rebuild(_types_namespace=globals())
except Exception:
    try:
        config.TransportConfig.model_rebuild()
        config.ProxyConfig.model_rebuild()
        config.Config.model_rebuild()
    except Exception:
        pass


def test_transport_defaults():
    t = config.TransportConfig()
    assert t.mode == "botapi"
    assert t.proxy_enabled is False
    assert t.enabled is False
    assert t.proxy.type == "socks5h"
    assert t.proxy.host == "127.0.0.1"
    assert t.proxy.port == 1080


def test_proxy_config_defaults():
    p = config.ProxyConfig()
    assert p.type == "socks5h"
    assert p.host == "127.0.0.1"
    assert p.port == 1080
    assert p.username is None
    assert p.password is None
