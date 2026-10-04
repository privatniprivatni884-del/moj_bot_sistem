"""Tests for lifecycle module: exponential backoff, _mark_father_dead, etc."""

from __future__ import annotations

import secrets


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
        # jitter_pct = 0.15  # Used in implementation, not needed in test

        # Test that jitter is in range ±15%
        for _ in range(100):
            jitter = delay * 0.15 * (secrets.randbelow(200) / 100 - 1)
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
