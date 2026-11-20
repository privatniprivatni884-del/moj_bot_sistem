# src/father/botops/startup.py
"""BotOps startup and shutdown hooks for Father bot."""
from __future__ import annotations

import logging
from pathlib import Path

import toml
from aiohttp import web

from src.father.botops.anomaly import AnomalyDetector
from src.father.botops.client_assist import ClientAssist
from src.father.botops.cost_dashboard import CostDashboard
from src.father.botops.cross_bot_learning import CrossBotLearning
from src.father.botops.guidance import GuidanceEngine
from src.father.botops.health_check import HealthChecker
from src.father.botops.human_queue import HumanQueue
from src.father.botops.model_router import ModelRouter

logger = logging.getLogger(__name__)


async def setup_botops(app: web.Application) -> None:
    """Initialize BotOps components on Father bot startup."""
    # Load config
    config_path = Path("config/botops.toml")
    if config_path.exists():
        botops_config = toml.load(config_path)
    else:
        botops_config = {}

    db_cfg = app["db_cfg"]

    # 1. Model Router
    model_router = ModelRouter(db_cfg=db_cfg, config=botops_config.get("model_router", {}))
    app["botops_model_router"] = model_router

    # 2. Health Checker
    health_checker = HealthChecker(model_router, interval_seconds=300)
    app["botops_health_checker"] = health_checker

    # 3. Human Queue (needed by Anomaly Detector)
    human_queue_config = botops_config.get("human_queue", {})
    telegram_bot = app.get("telegram_bot")  # Optional, for notifications
    human_queue = HumanQueue(db_cfg, telegram_bot, human_queue_config)
    app["botops_human_queue"] = human_queue

    # 4. Guidance Engine
    guidance_config = botops_config.get("guidance_engine", {})
    guidance_engine = GuidanceEngine(model_router, guidance_config)
    app["botops_guidance_engine"] = guidance_engine

    # 5. Anomaly Detector
    anomaly_config = botops_config.get("anomaly_detector", {})
    anomaly_detector = AnomalyDetector(db_cfg, human_queue, anomaly_config)
    app["botops_anomaly_detector"] = anomaly_detector

    # 6. Client Assist
    client_assist_config = botops_config.get("client_assist", {})
    client_assist = ClientAssist(model_router, client_assist_config)
    app["botops_client_assist"] = client_assist

    # 7. Cost Dashboard (Phase 3)
    cost_dashboard_config = botops_config.get("cost_dashboard", {})
    cost_dashboard = CostDashboard(db_cfg, model_router, cost_dashboard_config)
    app["botops_cost_dashboard"] = cost_dashboard

    # 8. Cross-Bot Learning (Phase 3)
    cross_bot_config = botops_config.get("cross_bot_learning", {})
    cross_bot = CrossBotLearning(db_cfg, model_router, cross_bot_config)
    app["botops_cross_bot"] = cross_bot

    # 9. Config
    app["botops_config"] = botops_config

    # Start health checker
    await health_checker.start()

    logger.info("BotOps Agent initialized (Phase 3: Cost Dashboard, Cross-Bot Learning, ML Anomaly)")


async def cleanup_botops(app: web.Application) -> None:
    """Cleanup on shutdown."""
    health_checker = app.get("botops_health_checker")
    if health_checker:
        await health_checker.stop()
    logger.info("BotOps Agent shutdown complete")
