# src/father/botops/health_check.py
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)


class HealthChecker:
    def __init__(self, router, interval_seconds: int = 300):
        self.router = router
        self.interval_seconds = interval_seconds
        self._task: Optional[asyncio.Task] = None
        self._running = False

    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Health checker started (interval: %ss)", self.interval_seconds)

    async def stop(self):
        if not self._running:
            return
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Health checker stopped")

    async def _run_loop(self):
        while self._running:
            try:
                await self._check_all_models()
            except Exception:
                logger.exception("Health check loop error")
            await asyncio.sleep(self.interval_seconds)

    async def _check_all_models(self):
        for model in self.router.model_chain:
            if not model.enabled:
                continue
            try:
                healthy = await self._check_model_health(model)
                model._healthy = healthy
                model._last_health_check = time.time()
                if not healthy:
                    logger.warning("Model %s health check FAILED", model.name)
            except Exception:
                logger.exception("Health check failed for %s", model.name)
                model._healthy = False

    async def _check_model_health(self, model) -> bool:
        try:
            content, _ = await self.router.chat_completion(
                system_prompt="Health check",
                user_message="ping",
                model=model,
                temperature=0,
                agent_role="health_check",
                deadline_seconds=5.0,
                max_tokens=5
            )
            return True
        except Exception:
            return False
