"""Deadline propagation (SI-6/7 v1-11)."""
from __future__ import annotations

import asyncio
import time
from contextlib import AbstractAsyncContextManager

__all__ = ["DeadlineExceeded", "DeadlineContext", "asyncio_timeout"]


class DeadlineExceeded(Exception):
    """Raised when the operation exceeds its deadline."""


class DeadlineContext:
    def __init__(self, deadline: float) -> None:
        self.deadline = deadline

    @property
    def remaining(self) -> float:
        return max(0.0, self.deadline - time.time())

    def check(self) -> None:
        if self.remaining <= 0:
            raise DeadlineExceeded(f"deadline exceeded: {self.deadline:.3f}")

    def child(self, margin: float = 1.0) -> "DeadlineContext":
        return DeadlineContext(self.deadline - margin)


class _AsyncioTimeout(AbstractAsyncContextManager):
    def __init__(self, dc: DeadlineContext) -> None:
        self._dc = dc

    async def __aenter__(self):
        return self._dc

    async def __aexit__(self, exc_type, exc, tb):
        self._dc.check()
        return False


def asyncio_timeout(dc: DeadlineContext) -> _AsyncioTimeout:
    """Wrap an async block with deadline enforcement (raises DeadlineExceeded)."""
    return _AsyncioTimeout(dc)