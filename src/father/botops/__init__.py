# src/father/botops/__init__.py
"""BotOps Agent - Multi-tier LLM model routing with health monitoring and cost tracking."""
from __future__ import annotations

from src.father.botops.anomaly import (
    AnomalyDetector,
    AnomalyType,
)
from src.father.botops.anomaly_ml import (
    AnomalyScore,
    MLAnomalyDetector,
)
from src.father.botops.client_assist import (
    ClientAssist,
    ClientAssistResponse,
    ClientStep,
)
from src.father.botops.config import (
    get_model_router_config,
    get_provider_config,
    load_botops_config,
)
from src.father.botops.cost_dashboard import (
    AggregatedCosts,
    CostAlert,
    CostDashboard,
    CostSnapshot,
)
from src.father.botops.cross_bot_learning import CrossBotLearning
from src.father.botops.guidance import (
    ActionType,
    GuidanceAction,
    GuidanceEngine,
    GuidanceResponse,
)
from src.father.botops.health_check import HealthChecker
from src.father.botops.human_queue import HumanQueue
from src.father.botops.model_router import (
    ModelEndpoint,
    ModelRouter,
    ModelTier,
    NoModelAvailableError,
    UsageTracker,
)

__all__ = [
    # Config
    "load_botops_config",
    "get_model_router_config",
    "get_provider_config",
    # Model Router
    "ModelRouter",
    "ModelEndpoint",
    "ModelTier",
    "UsageTracker",
    "NoModelAvailableError",
    # Health Check
    "HealthChecker",
    # Guidance Engine
    "GuidanceEngine",
    "GuidanceResponse",
    "GuidanceAction",
    "ActionType",
    # Anomaly Detector
    "AnomalyDetector",
    "AnomalyType",
    # ML Anomaly Detector
    "MLAnomalyDetector",
    "AnomalyScore",
    # Human Queue
    "HumanQueue",
    # Client Assist
    "ClientAssist",
    "ClientAssistResponse",
    "ClientStep",
    # Cross-Bot Learning
    "CrossBotLearning",
    # Cost Dashboard
    "CostDashboard",
    "CostSnapshot",
    "AggregatedCosts",
    "CostAlert",
]
