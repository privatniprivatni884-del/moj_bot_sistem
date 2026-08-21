from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp_jinja2
import jinja2
import pytest
from aiohttp import web

CROSS = {
    "categories": [
        {
            "template": "frizer",
            "total_bots": 4,
            "requests": [
                {
                    "request_type": "masaza",
                    "bots": 2,
                    "total": 4,
                    "pct": 50,
                    "sample_description": "masaža bi bila super",
                },
                {
                    "request_type": "cancel_deadline",
                    "bots": 1,
                    "total": 4,
                    "pct": 25,
                    "sample_description": "duži rok",
                },
            ],
        }
    ],
    "suggestions": [
        {"template": "frizer", "request_type": "masaza", "bots": 2, "total": 4}
    ],
}

CROSS_EMPTY = {"categories": [], "suggestions": []}


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


def _make_app():
    app = web.Application()
    aiohttp_jinja2.setup(
        app, loader=jinja2.FileSystemLoader("src/godfather/templates")
    )
    app["db_cfg"] = MagicMock()
    from src.godfather.routes.web_ui import routes as ui_routes

    app.add_routes(ui_routes)
    return app


@pytest.mark.asyncio
async def test_features_shows_categories_and_suggestions(aiohttp_client):
    with (
        patch(
            "src.godfather.routes.web_ui.get_all_features",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "src.godfather.routes.web_ui.get_cross_category_analytics",
            new_callable=AsyncMock,
            return_value=CROSS,
        ),
    ):
        client = await aiohttp_client(_make_app())
        login = await client.post(
            "/login", data={"key": "test-key"}, allow_redirects=False
        )
        resp = await client.get("/features", cookies=login.cookies)
    text = await resp.text()
    assert resp.status == 200
    assert "Po kategorijama" in text
    assert "Dodaj" in text
    assert "masaza" in text
    assert "2 od 4 botova (50%)" in text
    assert "cancel_deadline" in text


@pytest.mark.asyncio
async def test_features_hides_section_when_empty(aiohttp_client):
    with (
        patch(
            "src.godfather.routes.web_ui.get_all_features",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "src.godfather.routes.web_ui.get_cross_category_analytics",
            new_callable=AsyncMock,
            return_value=CROSS_EMPTY,
        ),
    ):
        client = await aiohttp_client(_make_app())
        login = await client.post(
            "/login", data={"key": "test-key"}, allow_redirects=False
        )
        resp = await client.get("/features", cookies=login.cookies)
    text = await resp.text()
    assert resp.status == 200
    assert "Po kategorijama" not in text
