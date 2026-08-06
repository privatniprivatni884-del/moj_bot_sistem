from __future__ import annotations

import time
from collections import OrderedDict


class LRUCache:
    def __init__(self, maxsize: int = 2000):
        self.maxsize = maxsize
        self._data: OrderedDict[object, object] = OrderedDict()

    def get(self, key):
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key]
        return None

    def set(self, key, value) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)


class PerBotCircuitBreaker:
    def __init__(
        self,
        threshold: int = 3,
        cooldown_secs: int = 300,
        maxsize: int = 2000,
    ):
        self.threshold = threshold
        self.cooldown_secs = cooldown_secs
        self._state: LRUCache = LRUCache(maxsize)

    def is_open(self, bot_id: str) -> bool:
        state = self._state.get(bot_id)
        if state is None:
            return False
        open_since, failure_count = state
        if open_since == 0:
            return False
        if time.time() - open_since > self.cooldown_secs:
            self._state.set(bot_id, (0, 0))
            return False
        return True

    def record_failure(self, bot_id: str) -> None:
        state = self._state.get(bot_id)
        if state is None:
            failure_count = 0
        else:
            open_since, failure_count = state
            if open_since != 0:
                return
        failure_count += 1
        if failure_count >= self.threshold:
            self._state.set(bot_id, (time.time(), failure_count))
        else:
            self._state.set(bot_id, (0, failure_count))

    def record_success(self, bot_id: str) -> None:
        self._state.set(bot_id, (0, 0))


class FixedWindowLimiter:
    def __init__(
        self,
        limit: int,
        window_secs: int,
        maxsize: int = 2000,
    ):
        self.limit = limit
        self.window_secs = window_secs
        self._counts: LRUCache = LRUCache(maxsize)

    def _window_id(self) -> int:
        return int(time.time()) // self.window_secs

    def allow(self, key) -> bool:
        window_id = self._window_id()
        entry = self._counts.get(key)
        if entry is None or entry[0] != window_id:
            self._counts.set(key, (window_id, 1))
            return True
        if entry[1] >= self.limit:
            return False
        self._counts.set(key, (window_id, entry[1] + 1))
        return True

    def remaining(self, key) -> int:
        window_id = self._window_id()
        entry = self._counts.get(key)
        if entry is None or entry[0] != window_id:
            return self.limit
        return max(0, self.limit - entry[1])
