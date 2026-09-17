from __future__ import annotations

from unittest.mock import patch

from src.godfather.services import get_template_list


def _tpl(bot: dict) -> dict:
    return {"bot": bot}


async def test_display_name_from_bot_name():
    tpl = _tpl({"template": "frizer", "name": "Frizer", "services": [], "schedule": []})
    with (
        patch("src.templates.list_templates", return_value=["frizer"]),
        patch("src.templates.load_template", return_value=tpl),
    ):
        result = await get_template_list()
    assert result[0]["name"] == "frizer"
    assert result[0]["display_name"] == "Frizer"


async def test_display_name_falls_back_to_id_and_warns(caplog):
    tpl = _tpl({"template": "frizer", "services": [], "schedule": []})
    with (
        patch("src.templates.list_templates", return_value=["frizer"]),
        patch("src.templates.load_template", return_value=tpl),
        caplog.at_level("WARNING", logger="src.godfather.services_templates"),
    ):
        result = await get_template_list()
    assert result[0]["display_name"] == "frizer"
    assert "[bot].name" in caplog.text
