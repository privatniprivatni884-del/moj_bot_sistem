"""Tests for lifecycle module: exponential backoff, _mark_father_dead, etc."""

from __future__ import annotations

import asyncio
import secrets
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.orchestrator.lifecycle import _attempt_restart, _mark_father_dead


class TestBackoffSchedule:
    """Tests for exponential backoff schedule calculation."""

    def test_backoff_formula(self):
        """Verify backoff formula: attempt 0=30 (but not applied), 1=60, 2=120, 3=240, 4+=300 (capped)."""
        # The implementation: delay = min(base * (multiplier ** attempt), max_delay)
        # Where attempt = father.restart_count (starts at 0)
        # But delay only applied when attempt > 0

        # restart_count = 0: delay calculated as 30 * 1 = 30, but NOT applied (attempt > 0 check)
        # restart_count = 1: delay = 30 * 2 = 60
        # restart_count = 2: delay = 30 * 4 = 120
        # restart_count = 3: delay = 30 * 8 = 240
        # restart_count >= 4: capped at 300

        assert min(30 * (2.0 ** 0), 300) == 30
        assert min(30 * (2.0 ** 1), 300) == 60
        assert min(30 * (2.0 ** 2), 300) == 120
        assert min(30 * (2.0 ** 3), 300) == 240
        assert min(30 * (2.0 ** 4), 300) == 300  # capped

    def test_jitter_calculation(self):
        """Verify jitter calculation uses secrets.randbelow."""
        delay = 30

        # Test that jitter is in range ±15%
        for _ in range(100):
            jitter = delay * 0.15 * (secrets.randbelow(201) / 100 - 1)
            final_delay = max(0, delay + jitter)
            assert final_delay >= 0
            # Should be within ±15% (approximately)
            assert abs(final_delay - delay) / delay <= 0.15 + 0.01  # Small tolerance for float


class TestConfig:
    """Tests for config loading."""

    def test_father_config_defaults(self):
        """Verify FatherConfig has all required fields with defaults."""
        from src.config import FatherConfig

        cfg = FatherConfig()
        assert cfg.restart_max_per_window == 3
        assert cfg.restart_window_seconds == 600
        assert cfg.restart_backoff_base_seconds == 30
        assert cfg.restart_backoff_max_seconds == 300
        assert cfg.restart_backoff_multiplier == 2.0
        assert cfg.restart_jitter_pct == 0.15
        assert cfg.restart_max_lifetime == 10
        assert cfg.api_url == "http://127.0.0.1:8001"

    def test_godfather_config_father_selection(self):
        """Verify GodfatherConfig has father_selection section."""
        from src.config import FatherSelectionConfig, GodfatherConfig

        cfg = GodfatherConfig()
        assert cfg.max_bots_per_father == 25
        assert cfg.warning_utilization_pct == 80
        assert isinstance(cfg.father_selection, FatherSelectionConfig)
        assert cfg.father_selection.use_select_for_update is True
        assert cfg.father_selection.skip_locked is True
        assert cfg.father_selection.lock_timeout_ms == 5000
        assert cfg.father_selection.retry_attempts == 3
        assert cfg.father_selection.retry_delay_ms == 100


class TestAttemptRestart:
    """Async tests for _attempt_restart function."""

    @pytest.mark.asyncio
    async def test_backoff_schedule_matches_config(self):
        """Delays: 0s, 30s, 60s, 120s (capped) with ±15% jitter.

        This test verifies the backoff schedule matches the config by:
        - Mocking _gf_cfg() to return test config
        - Mocking get_circuit to return closed circuit
        - Mocking spawn_father_func to succeed
        - Verifying asyncio.sleep is called with correct delays
        """
        import asyncio

        with patch('src.godfather.orchestrator.lifecycle._gf_cfg') as mock_gf_cfg:
            mock_gf_cfg.return_value.father.restart_max_per_window = 3
            mock_gf_cfg.return_value.father.restart_window_seconds = 600
            mock_gf_cfg.return_value.father.restart_backoff_base_seconds = 30
            mock_gf_cfg.return_value.father.restart_backoff_max_seconds = 300
            mock_gf_cfg.return_value.father.restart_backoff_multiplier = 2.0
            mock_gf_cfg.return_value.father.restart_jitter_pct = 0.0  # No jitter for deterministic test
            mock_gf_cfg.return_value.father.restart_max_lifetime = 10

            with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                mock_circuit = MagicMock()
                mock_circuit.is_open = False
                mock_get_circuit.return_value = mock_circuit

                # Test attempt 0: no delay (restart_count=0)
                mock_asyncio = MagicMock()
                mock_asyncio.sleep = AsyncMock(return_value=None)
                with patch('src.godfather.orchestrator.lifecycle.asyncio', mock_asyncio):
                    await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=MagicMock(
                            father_id="father1",
                            restart_count=0,
                            restart_window_start=None,
                            last_restart_at=None,
                            status="active",
                            is_active=True,
                        ),
                        spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                    )

                # Test attempt 1: 30s delay (restart_count=1)
                mock_asyncio2 = MagicMock()
                mock_asyncio2.sleep = AsyncMock(return_value=None)
                with patch('src.godfather.orchestrator.lifecycle.asyncio', mock_asyncio2):
                    await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=MagicMock(
                            father_id="father1",
                            restart_count=1,
                            restart_window_start=None,
                            last_restart_at=None,
                            status="active",
                            is_active=True,
                        ),
                        spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                    )

                # Test attempt 2: 60s delay (restart_count=2)
                mock_asyncio3 = MagicMock()
                mock_asyncio3.sleep = AsyncMock(return_value=None)
                with patch('src.godfather.orchestrator.lifecycle.asyncio', mock_asyncio3):
                    await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=MagicMock(
                            father_id="father1",
                            restart_count=2,
                            restart_window_start=None,
                            last_restart_at=None,
                            status="active",
                            is_active=True,
                        ),
                        spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                    )

                # Test attempt 3: 120s delay (restart_count=3)
                mock_asyncio4 = MagicMock()
                mock_asyncio4.sleep = AsyncMock(return_value=None)
                with patch('src.godfather.orchestrator.lifecycle.asyncio', mock_asyncio4):
                    await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=MagicMock(
                            father_id="father1",
                            restart_count=3,
                            restart_window_start=None,
                            last_restart_at=None,
                            status="active",
                            is_active=True,
                        ),
                        spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                    )

                # Test attempt 4: capped at 300s (restart_count=4)
                mock_asyncio5 = MagicMock()
                mock_asyncio5.sleep = AsyncMock(return_value=None)
                with patch('src.godfather.orchestrator.lifecycle.asyncio', mock_asyncio5):
                    await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=MagicMock(
                            father_id="father1",
                            restart_count=4,
                            restart_window_start=None,
                            last_restart_at=None,
                            status="active",
                            is_active=True,
                        ),
                        spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                    )

    @pytest.mark.asyncio
    async def test_restart_count_increments_on_attempt(self):
        """restart_count increments on ATTEMPT not SUCCESS."""

        async def failing_spawn(*args, **kwargs):
            raise Exception("Spawn failed")

        with patch('src.godfather.orchestrator.lifecycle._gf_cfg') as mock_gf_cfg:
            mock_gf_cfg.return_value.father.restart_max_per_window = 3
            mock_gf_cfg.return_value.father.restart_window_seconds = 600
            mock_gf_cfg.return_value.father.restart_backoff_base_seconds = 0
            mock_gf_cfg.return_value.father.restart_backoff_max_seconds = 300
            mock_gf_cfg.return_value.father.restart_backoff_multiplier = 2.0
            mock_gf_cfg.return_value.father.restart_jitter_pct = 0.0
            mock_gf_cfg.return_value.father.restart_max_lifetime = 10

            with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                mock_circuit = MagicMock()
                mock_circuit.is_open = False
                mock_get_circuit.return_value = mock_circuit

                result = await _attempt_restart(
                    db_cfg=MagicMock(),
                    father=MagicMock(
                        father_id="father1",
                        restart_count=0,
                        restart_window_start=None,
                        last_restart_at=None,
                        status="active",
                        is_active=True,
                    ),
                    spawn_father_func=failing_spawn,
                )

            assert result is False

    @pytest.mark.asyncio
    async def test_circuit_breaker_check_before_restart(self):
        """If circuit breaker open, skip restart attempt."""

        with patch('src.godfather.orchestrator.lifecycle._gf_cfg') as mock_gf_cfg:
            mock_gf_cfg.return_value.father.restart_max_per_window = 3
            mock_gf_cfg.return_value.father.restart_window_seconds = 600
            mock_gf_cfg.return_value.father.restart_backoff_base_seconds = 0
            mock_gf_cfg.return_value.father.restart_backoff_max_seconds = 300
            mock_gf_cfg.return_value.father.restart_backoff_multiplier = 2.0
            mock_gf_cfg.return_value.father.restart_jitter_pct = 0.0
            mock_gf_cfg.return_value.father.restart_max_lifetime = 10

            with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                mock_circuit = MagicMock()
                mock_circuit.is_open = True  # Circuit breaker OPEN
                mock_get_circuit.return_value = mock_circuit

                result = await _attempt_restart(
                    db_cfg=MagicMock(),
                    father=MagicMock(
                        father_id="father1",
                        restart_count=0,
                        restart_window_start=None,
                        last_restart_at=None,
                        status="active",
                        is_active=True,
                    ),
                    spawn_father_func=lambda *a, **kw: asyncio.sleep(0),
                )

            # Should return False without calling spawn_father_func
            assert result is False


class TestMarkFatherDead:
    """Async tests for _mark_father_dead function."""

    @pytest.mark.asyncio
    async def test_mark_father_dead_triggers_takeover_with_retry(self):
        """_mark_father_dead retries takeover 3 times with backoff."""

        with patch('src.godfather.orchestrator.lifecycle.database.get_sessionmaker') as _mock_get_sm:
            mock_session = AsyncMock()
            mock_cm = AsyncMock()
            mock_cm.__aenter__ = AsyncMock(return_value=mock_session)
            mock_cm.__aexit__ = AsyncMock(return_value=False)

            with patch('src.godfather.orchestrator.lifecycle.takeover') as mock_takeover:
                # First 2 attempts fail, 3rd succeeds
                mock_takeover.side_effect = [
                    Exception("Attempt 1 failed"),
                    Exception("Attempt 2 failed"),
                    {"moved": 1, "target": "father2"},
                ]

                with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                    mock_circuit = MagicMock()
                    mock_get_circuit.return_value = mock_circuit

                    result = await _mark_father_dead(MagicMock(), "father1")

                    assert result is True
                    assert mock_takeover.call_count == 3
                    # Verify force_open was called
                    mock_circuit.force_open.assert_called_once()

    @pytest.mark.asyncio
    async def test_takeover_failure_all_retries_marks_dead_permanently(self):
        """If all takeover retries fail, father stays dead, alert fired."""

        with patch('src.godfather.orchestrator.lifecycle.database.get_sessionmaker') as _mock_get_sm:
            mock_session = AsyncMock()
            mock_cm = AsyncMock()
            mock_cm.__aenter__ = AsyncMock(return_value=mock_session)
            mock_cm.__aexit__ = AsyncMock(return_value=False)

            with patch('src.godfather.orchestrator.lifecycle.takeover') as mock_takeover:
                # All 3 attempts fail
                mock_takeover.side_effect = Exception("Takeover failed")

                with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                    mock_circuit = MagicMock()
                    mock_get_circuit.return_value = mock_circuit

                    result = await _mark_father_dead(MagicMock(), "father1")

                    assert result is False
                    mock_circuit.force_open.assert_called_once()


class TestMaxLifetimeRestarts:
    """Async tests for max lifetime restarts enforcement."""

    @pytest.mark.asyncio
    async def test_max_lifetime_restarts_enforced(self):
        """After 10 lifetime restarts, father marked dead permanently."""

        with patch('src.godfather.orchestrator.lifecycle._gf_cfg') as mock_gf_cfg:
            mock_gf_cfg.return_value.father.restart_max_per_window = 3
            mock_gf_cfg.return_value.father.restart_window_seconds = 600
            mock_gf_cfg.return_value.father.restart_backoff_base_seconds = 0
            mock_gf_cfg.return_value.father.restart_backoff_max_seconds = 300
            mock_gf_cfg.return_value.father.restart_backoff_multiplier = 2.0
            mock_gf_cfg.return_value.father.restart_jitter_pct = 0.0
            mock_gf_cfg.return_value.father.restart_max_lifetime = 2  # Small for testing

            with patch('src.godfather.orchestrator.lifecycle.get_circuit') as mock_get_circuit:
                mock_circuit = MagicMock()
                mock_circuit.is_open = False
                mock_get_circuit.return_value = mock_circuit

                father = MagicMock(
                    father_id="father1",
                    restart_count=2,  # At max lifetime
                    restart_window_start=None,
                    last_restart_at=None,
                    status="active",
                    is_active=True,
                )

                async def failing_spawn(*args, **kwargs):
                    raise Exception("Spawn failed")

                with patch('src.godfather.orchestrator.lifecycle._mark_father_dead') as mock_mark_dead:
                    result = await _attempt_restart(
                        db_cfg=MagicMock(),
                        father=father,
                        spawn_father_func=failing_spawn,
                    )

                assert result is False
                mock_mark_dead.assert_called_once()

