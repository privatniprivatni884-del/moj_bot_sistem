from __future__ import annotations

from pathlib import Path

CONF = Path("config/nginx/godfather.conf")


def test_nginx_conf_exists():
    assert CONF.exists()


def test_nginx_reverse_proxies_8002():
    text = CONF.read_text()
    assert "listen 8443 ssl;" in text
    assert "proxy_pass http://127.0.0.1:8002;" in text


def test_nginx_has_http_redirect():
    text = CONF.read_text()
    assert "return 301" in text
    assert "http://127.0.0.1:8443" in text
