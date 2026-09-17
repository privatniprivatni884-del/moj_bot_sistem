from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import toml

from src.godfather.services import propagate_template

FRIZER_TEMPLATE = {
    "bot": {
        "template": "frizer",
        "timezone": "Europe/Belgrade",
        "language": "sr",
        "cancel_deadline_min": 120,
        "services": [
            {"name": "Brada", "duration_minutes": 15, "price": 10.0},
            {"name": "Šišanje", "duration_minutes": 30, "price": 15.0},
        ],
        "schedule": [
            {"day_of_week": 2, "start_time": "09:00", "end_time": "17:00"},
        ],
    }
}


def _write_config(config_dir: Path, bot_id: str, **bot) -> None:
    cfg = {"bot": {"template": "frizer", "token_encrypted": "tok", "owner_id": 1, **bot}}
    with open(config_dir / f"{bot_id}.toml", "w") as f:
        toml.dump(cfg, f)


def _father_session() -> MagicMock:
    father = MagicMock()
    father.father_id = "Father-1"
    result = MagicMock()
    result.scalars.return_value.all.return_value = [father]
    session = AsyncMock()
    session.execute.return_value = result
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock(return_value=cm)
    return sm


class TestPropagateTemplate:
    @patch("src.templates.load_template", side_effect=FileNotFoundError)
    async def test_template_not_found(self, mock_load):
        result = await propagate_template(MagicMock(), "nepostojeci")
        assert result["success"] is False
        assert "not found" in result["error"]

    @patch("src.godfather.services_templates.get_sessionmaker")
    @patch("src.templates.load_template", return_value=FRIZER_TEMPLATE)
    async def test_applies_structure_only_to_matching_bots(
        self, mock_load, mock_sm, tmp_path: Path
    ):
        mock_sm.return_value = _father_session()
        _write_config(tmp_path, "frizer-bot", services=[], schedule=[])
        _write_config(tmp_path, "zubar-bot", template="zubar", services=[], schedule=[])

        result = await propagate_template(MagicMock(), "frizer", config_dir=tmp_path)

        assert result["success"] is True
        assert result["propagated_to"] == 1
        assert result["bots"] == ["frizer-bot"]
        assert result["fathers"] == ["Father-1"]

        frizer = toml.load(tmp_path / "frizer-bot.toml")
        assert [s["name"] for s in frizer["bot"]["services"]] == ["Brada", "Šišanje"]
        assert len(frizer["bot"]["schedule"]) == 1
        assert frizer["bot"]["cancel_deadline_min"] == 120
        assert frizer["bot"]["token_encrypted"] == "tok"

        zubar = toml.load(tmp_path / "zubar-bot.toml")
        assert zubar["bot"]["template"] == "zubar"
        assert zubar["bot"]["services"] == []

    @patch("src.godfather.services_templates.get_sessionmaker")
    @patch("src.templates.load_template", return_value=FRIZER_TEMPLATE)
    async def test_keeps_existing_services(self, mock_load, mock_sm, tmp_path: Path):
        mock_sm.return_value = _father_session()
        _write_config(
            tmp_path,
            "frizer-bot",
            services=[{"name": "Šišanje", "duration_minutes": 30, "price": 15.0}],
            schedule=[],
        )

        await propagate_template(MagicMock(), "frizer", config_dir=tmp_path)

        frizer = toml.load(tmp_path / "frizer-bot.toml")
        names = [s["name"] for s in frizer["bot"]["services"]]
        assert names == ["Šišanje", "Brada"]
        assert frizer["bot"]["services"][0]["price"] == 15.0

    @patch("src.godfather.services_templates.get_sessionmaker")
    @patch("src.templates.load_template", return_value=FRIZER_TEMPLATE)
    async def test_skips_unreadable_config(self, mock_load, mock_sm, tmp_path: Path):
        mock_sm.return_value = _father_session()
        _write_config(tmp_path, "frizer-bot", services=[], schedule=[])
        (tmp_path / "broken.toml").write_text("this is not valid toml")

        result = await propagate_template(MagicMock(), "frizer", config_dir=tmp_path)

        assert result["propagated_to"] == 1
        assert "broken" not in result["bots"]

    @patch("src.godfather.services_templates.get_sessionmaker")
    @patch("src.templates.load_template", return_value=FRIZER_TEMPLATE)
    async def test_no_matching_bots(self, mock_load, mock_sm, tmp_path: Path):
        mock_sm.return_value = _father_session()
        _write_config(tmp_path, "zubar-bot", template="zubar", services=[], schedule=[])

        result = await propagate_template(MagicMock(), "frizer", config_dir=tmp_path)

        assert result["success"] is True
        assert result["propagated_to"] == 0
        assert result["bots"] == []

    @patch("src.godfather.services_templates.get_sessionmaker")
    @patch("src.templates.load_template", return_value=FRIZER_TEMPLATE)
    async def test_defaults_to_config_dir(self, mock_load, mock_sm, monkeypatch, tmp_path: Path):
        mock_sm.return_value = _father_session()
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        _write_config(config_dir, "frizer-bot", services=[], schedule=[])
        monkeypatch.chdir(tmp_path)

        result = await propagate_template(MagicMock(), "frizer")

        assert result["propagated_to"] == 1
        assert result["bots"] == ["frizer-bot"]
