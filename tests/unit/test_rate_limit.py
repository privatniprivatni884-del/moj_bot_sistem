from __future__ import annotations

from unittest.mock import patch

from src.father.rate_limit import FixedWindowLimiter, LRUCache, PerBotCircuitBreaker


class TestLRUCache:
    def test_get_missing_returns_none(self):
        cache = LRUCache(maxsize=2)
        assert cache.get("missing") is None

    def test_set_and_get(self):
        cache = LRUCache(maxsize=2)
        cache.set("a", 1)
        assert cache.get("a") == 1

    def test_evicts_oldest(self):
        cache = LRUCache(maxsize=2)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)
        assert cache.get("a") is None
        assert cache.get("b") == 2
        assert cache.get("c") == 3


class TestPerBotCircuitBreaker:
    def test_closed_initially(self):
        cb = PerBotCircuitBreaker(threshold=3, cooldown_secs=300)
        assert not cb.is_open("bot-a")

    def test_opens_after_threshold(self):
        cb = PerBotCircuitBreaker(threshold=3, cooldown_secs=300)
        cb.record_failure("bot-a")
        cb.record_failure("bot-a")
        assert not cb.is_open("bot-a")
        cb.record_failure("bot-a")
        assert cb.is_open("bot-a")

    def test_recovers_after_cooldown(self):
        import time as real_time

        cb = PerBotCircuitBreaker(threshold=1, cooldown_secs=300)
        cb.record_failure("bot-a")
        assert cb.is_open("bot-a")
        with patch("src.father.rate_limit.time.time", return_value=real_time.time() + 1000):
            assert not cb.is_open("bot-a")

    def test_isolation_between_bots(self):
        cb = PerBotCircuitBreaker(threshold=1, cooldown_secs=300)
        cb.record_failure("bot-a")
        assert cb.is_open("bot-a")
        assert not cb.is_open("bot-b")

    def test_success_resets(self):
        cb = PerBotCircuitBreaker(threshold=1, cooldown_secs=300)
        cb.record_failure("bot-a")
        cb.record_success("bot-a")
        assert not cb.is_open("bot-a")


class TestFixedWindowLimiter:
    def test_allows_up_to_limit(self):
        limiter = FixedWindowLimiter(limit=3, window_secs=60)
        assert limiter.allow("bot-a")
        assert limiter.allow("bot-a")
        assert limiter.allow("bot-a")
        assert not limiter.allow("bot-a")

    def test_keys_are_independent(self):
        limiter = FixedWindowLimiter(limit=1, window_secs=60)
        assert limiter.allow("bot-a")
        assert not limiter.allow("bot-a")
        assert limiter.allow("bot-b")

    def test_resets_after_window(self):
        limiter = FixedWindowLimiter(limit=1, window_secs=60)
        assert limiter.allow("bot-a")
        assert not limiter.allow("bot-a")
        with patch("src.father.rate_limit.time.time", return_value=120):
            assert limiter.allow("bot-a")

    def test_remaining(self):
        limiter = FixedWindowLimiter(limit=5, window_secs=60)
        assert limiter.remaining("bot-a") == 5
        limiter.allow("bot-a")
        limiter.allow("bot-a")
        assert limiter.remaining("bot-a") == 3
