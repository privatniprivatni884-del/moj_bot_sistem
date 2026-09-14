from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def cfg():
    return MagicMock()


@pytest.fixture
def mock_db():
    res = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=res)
    session.commit = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock(return_value=cm)
    with patch("src.godfather.services.get_sessionmaker", return_value=sm):
        yield sm, cm, session, res


class TestCreateExperimentWeb:
    async def test_calls_create_experiment_and_sets_created_by(self, mock_db, cfg):
        from src.godfather.services import create_experiment_web
        from src.models.father import Experiment

        mock_exp = MagicMock(spec=Experiment)
        mock_exp.id = 1
        mock_exp.name = "test"
        mock_exp.created_by = "admin"

        with patch("src.godfather.services.create_experiment", new=AsyncMock(return_value=mock_exp)) as mock_create:
            result = await create_experiment_web(cfg, {"name": "test", "variant_type": "model"}, "admin")
            assert result == mock_exp
            mock_create.assert_awaited_once_with(cfg, {"name": "test", "variant_type": "model", "created_by": "admin"})


class TestStartExperimentWeb:
    async def test_calls_start_experiment_and_sets_started_fields(self, mock_db, cfg):
        from src.godfather.services import start_experiment_web
        from src.models.father import Experiment

        mock_exp = MagicMock(spec=Experiment)
        mock_exp.id = 1
        mock_exp.started_by = "admin"
        mock_exp.started_at = datetime.now(timezone.utc)

        with patch("src.godfather.services.start_experiment", new=AsyncMock()) as mock_start:
            with patch("src.godfather.services.get_experiment", new=AsyncMock(return_value=mock_exp)) as mock_get:
                result = await start_experiment_web(cfg, 1, "admin")
                assert result == mock_exp
                mock_start.assert_awaited_once_with(cfg, 1, actor="admin")
                mock_get.assert_awaited_once_with(cfg, 1)


class TestPauseExperimentWeb:
    async def test_calls_pause_experiment_and_sets_paused_fields(self, mock_db, cfg):
        from src.godfather.services import pause_experiment_web
        from src.models.father import Experiment

        mock_exp = MagicMock(spec=Experiment)
        mock_exp.id = 1
        mock_exp.paused_by = "admin"
        mock_exp.paused_at = datetime.now(timezone.utc)

        with patch("src.godfather.services.pause_experiment", new=AsyncMock()) as mock_pause:
            with patch("src.godfather.services.get_experiment", new=AsyncMock(return_value=mock_exp)) as mock_get:
                result = await pause_experiment_web(cfg, 1, "admin")
                assert result == mock_exp
                mock_pause.assert_awaited_once_with(cfg, 1, actor="admin")
                mock_get.assert_awaited_once_with(cfg, 1)


class TestResumeExperimentWeb:
    async def test_calls_resume_experiment_and_preserves_started_fields(self, mock_db, cfg):
        from src.godfather.services import resume_experiment_web
        from src.models.father import Experiment

        mock_exp = MagicMock(spec=Experiment)
        mock_exp.id = 1
        mock_exp.started_by = "original-user"
        mock_exp.started_at = datetime.now(timezone.utc)
        mock_exp.status = "running"

        with patch("src.godfather.services.resume_experiment", new=AsyncMock()) as mock_resume:
            with patch("src.godfather.services.get_experiment", new=AsyncMock(return_value=mock_exp)) as mock_get:
                result = await resume_experiment_web(cfg, 1, "admin")
                assert result == mock_exp
                mock_resume.assert_awaited_once_with(cfg, 1, actor="admin")
                mock_get.assert_awaited_once_with(cfg, 1)


class TestConcludeExperimentWeb:
    async def test_calls_conclude_experiment_and_sets_concluded_fields(self, mock_db, cfg):
        from src.godfather.services import conclude_experiment_web
        from src.models.father import Experiment

        mock_exp = MagicMock(spec=Experiment)
        mock_exp.id = 1
        mock_exp.concluded_by = "admin"
        mock_exp.concluded_at = datetime.now(timezone.utc)

        with patch("src.godfather.services.conclude_experiment", new=AsyncMock()) as mock_conclude:
            with patch("src.godfather.services.get_experiment", new=AsyncMock(return_value=mock_exp)) as mock_get:
                result = await conclude_experiment_web(cfg, 1, 2, "admin")
                assert result == mock_exp
                mock_conclude.assert_awaited_once_with(cfg, 1, 2, actor="admin")
                mock_get.assert_awaited_once_with(cfg, 1)
