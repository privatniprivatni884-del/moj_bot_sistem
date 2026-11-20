# src/father/botops/anomaly_ml.py
from __future__ import annotations

import logging
import pickle
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)


@dataclass
class AnomalyScore:
    """Result of anomaly detection."""
    score: float  # 0.0 to 1.0, higher = more anomalous
    is_anomaly: bool  # True if score >= threshold
    features: Dict[str, float]
    timestamp: datetime


class MLAnomalyDetector:
    """ML-based anomaly detector using Isolation Forest.

    Detects anomalies in bot operations by learning normal patterns
    from historical data and flagging deviations.
    """

    def __init__(
        self,
        db_cfg: Any,
        config: dict,
        session_factory: Optional[Callable[[], Any]] = None,
    ):
        self.db_cfg = db_cfg
        self.config = config
        self.enabled = config.get("enabled", True)
        self.model_type = config.get("model_type", "isolation_forest")
        self.contamination = config.get("contamination", 0.1)
        self.n_estimators = config.get("n_estimators", 100)
        self.retrain_interval_hours = config.get("retrain_interval_hours", 24)
        self.min_training_samples = config.get("min_training_samples", 50)
        self.anomaly_threshold = config.get("anomaly_threshold", 0.7)
        self._session_factory = session_factory or (lambda: None)

        # Model components
        self.model: Optional[IsolationForest] = None
        self.scaler: Optional[StandardScaler] = None
        self.last_trained: Optional[datetime] = None
        self.feature_names: List[str] = [
            "cost_usd",
            "tokens_in",
            "tokens_out",
            "requests",
            "error_rate",
            "latency_ms",
        ]

    async def _get_session(self):
        """Get a session from the factory. For testing, returns a mock."""
        if self._session_factory is None:
            return None
        factory = self._session_factory
        return factory()

    def _should_retrain(self) -> bool:
        """Check if model should be retrained."""
        if self.last_trained is None:
            return True
        if datetime.now(timezone.utc) - self.last_trained > timedelta(hours=self.retrain_interval_hours):
            return True
        return False

    def _extract_features(self, metrics: Dict[str, Any]) -> np.ndarray:
        """Extract features from metrics dictionary."""
        features = []
        for name in self.feature_names:
            value = metrics.get(name, 0.0)
            # Handle None values
            if value is None:
                value = 0.0
            features.append(float(value))
        return np.array(features).reshape(1, -1)

    def _extract_features_batch(self, metrics_list: List[Dict[str, Any]]) -> np.ndarray:
        """Extract features from list of metrics."""
        batch = []
        for metrics in metrics_list:
            batch.append(self._extract_features(metrics).flatten())
        return np.array(batch)

    async def _get_training_data(self) -> List[Dict[str, Any]]:
        """Get training data from historical cost logs and events."""
        session = await self._get_session()
        if session is None:
            return []

        try:
            async with session as session:
                from datetime import datetime, timedelta, timezone

                from sqlalchemy import select

                from src.models.father import AiCostLog, BotEvent

                # Get cost data from last 30 days
                cutoff = datetime.now(timezone.utc) - timedelta(days=30)

                # Cost logs
                cost_result = await session.execute(
                    select(AiCostLog).where(AiCostLog.created_at >= cutoff)
                )
                cost_logs = cost_result.scalars().all()

                # Event logs for error rates
                event_result = await session.execute(
                    select(BotEvent).where(BotEvent.created_at >= cutoff)
                )
                event_logs = event_result.scalars().all()

                # Combine into training samples
                training_data = []

                # Group by bot and hour for better granularity
                from collections import defaultdict
                hourly_data = defaultdict(lambda: {
                    "cost_usd": 0.0,
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "requests": 0,
                    "errors": 0,
                    "total_events": 0,
                    "latencies": [],
                })

                for log in cost_logs:
                    key = (log.bot_id, log.created_at.replace(minute=0, second=0, microsecond=0))
                    hourly_data[key]["cost_usd"] += log.cost_usd or 0.0
                    hourly_data[key]["tokens_in"] += log.tokens_in or 0
                    hourly_data[key]["tokens_out"] += log.tokens_out or 0
                    hourly_data[key]["requests"] += 1

                for event in event_logs:
                    key = (event.bot_id, event.created_at.replace(minute=0, second=0, microsecond=0))
                    hourly_data[key]["total_events"] += 1
                    if event.event_type == "error":
                        hourly_data[key]["errors"] += 1

                for (bot_id, hour), data in hourly_data.items():
                    if data["requests"] > 0:
                        error_rate = data["errors"] / max(data["total_events"], 1)
                        sample = {
                            "bot_id": bot_id,
                            "hour": hour,
                            "cost_usd": data["cost_usd"],
                            "tokens_in": data["tokens_in"],
                            "tokens_out": data["tokens_out"],
                            "requests": data["requests"],
                            "error_rate": error_rate,
                            "latency_ms": 0.0,  # Could be extracted from event duration
                        }
                        training_data.append(sample)

                return training_data
        except Exception as e:
            logger.warning("Failed to get training data: %s", e)
            return []

    async def train(self) -> bool:
        """Train the anomaly detection model on historical data."""
        if not self.enabled:
            logger.debug("ML anomaly detector disabled, skipping training")
            return False

        logger.info("Starting ML anomaly detector training...")

        training_data = await self._get_training_data()

        if len(training_data) < self.min_training_samples:
            logger.warning("Insufficient training data: %d samples (need %d)",
                          len(training_data), self.min_training_samples)
            self.model = None
            self.scaler = None
            return False

        logger.info("Training with %d samples", len(training_data))

        # Extract features
        x_batch = self._extract_features_batch(training_data)

        # Scale features
        self.scaler = StandardScaler()
        x_scaled = self.scaler.fit_transform(x_batch)

        # Train Isolation Forest
        self.model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            random_state=42,
            n_jobs=-1,
        )

        self.model.fit(x_scaled)
        self.last_trained = datetime.now(timezone.utc)

        logger.info("ML anomaly detector trained successfully with %d samples", len(training_data))
        return True

    async def predict(self, metrics: Dict[str, Any]) -> float:
        """Predict anomaly score for given metrics.

        Returns:
            Anomaly score between 0.0 (normal) and 1.0 (highly anomalous)
        """
        if self.model is None or self.scaler is None:
            return 0.0

        try:
            features = self._extract_features(metrics)
            features_scaled = self.scaler.transform(features)

            # Get anomaly score (-1 for anomalies, 1 for normal in IsolationForest)
            # Convert to 0-1 scale where higher = more anomalous
            raw_score = self.model.decision_function(features_scaled)[0]

            # Normalize to 0-1 (IsolationForest scores are typically -0.5 to 0.5)
            # Lower (more negative) = more anomalous
            normalized_score = 1.0 / (1.0 + np.exp(raw_score))

            return float(np.clip(normalized_score, 0.0, 1.0))
        except Exception as e:
            logger.warning("Prediction failed: %s", e)
            return 0.0

    async def predict_detailed(self, metrics: Dict[str, Any]) -> AnomalyScore:
        """Predict with detailed anomaly score."""
        score = await self.predict(metrics)
        features = {}
        for name in self.feature_names:
            features[name] = metrics.get(name, 0.0)

        return AnomalyScore(
            score=score,
            is_anomaly=score >= self.anomaly_threshold,
            features=features,
            timestamp=datetime.now(timezone.utc),
        )

    async def detect_predictive(self) -> List[Any]:
        """Detect predictive anomalies - anomalies before they happen.

        Returns:
            List of alerts for predicted anomalies
        """
        if self.model is None or self.scaler is None:
            # Try to train first
            await self.train()
            if self.model is None:
                return []

        alerts = []

        # Get recent data for prediction
        session = await self._get_session()
        if session is None:
            return alerts

        try:
            async with session as session:
                from datetime import datetime, timedelta, timezone

                from sqlalchemy import select

                from src.models.father import AiCostLog

                # Get last 24 hours of data
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                result = await session.execute(
                    select(AiCostLog).where(AiCostLog.created_at >= cutoff)
                )
                cost_logs = result.scalars().all()

                # Group by bot and check for trends
                from collections import defaultdict
                bot_hourly = defaultdict(list)

                for log in cost_logs:
                    key = (log.bot_id, log.created_at.replace(minute=0, second=0, microsecond=0))
                    bot_hourly[key].append(log)

                for (bot_id, hour), logs in bot_hourly.items():
                    # Calculate metrics for this hour
                    total_cost = sum(log_entry.cost_usd or 0.0 for log_entry in logs)
                    total_tokens_in = sum(log_entry.tokens_in or 0 for log_entry in logs)
                    total_tokens_out = sum(log_entry.tokens_out or 0 for log_entry in logs)
                    request_count = len(logs)

                    metrics = {
                        "cost_usd": total_cost,
                        "tokens_in": total_tokens_in,
                        "tokens_out": total_tokens_out,
                        "requests": request_count,
                        "error_rate": 0.0,  # Would need event data
                        "latency_ms": 0.0,
                    }

                    anomaly_score = await self.predict_detailed(metrics)

                    if anomaly_score.is_anomaly:
                        # Create alert
                        from src.father.botops.cost_dashboard import CostAlert
                        alert = CostAlert(
                            type="ml_predicted_anomaly",
                            message=f"ML predicted anomaly for bot {bot_id}: score {anomaly_score.score:.2f}",
                            current_value=anomaly_score.score,
                            threshold=self.anomaly_threshold,
                            bot_id=bot_id,
                            model=None,
                        )
                        alerts.append(alert)

                return alerts
        except Exception as e:
            logger.warning("Predictive detection failed: %s", e)
            return []

    async def save_model(self, path: Path) -> bool:
        """Save trained model to disk."""
        if self.model is None or self.scaler is None:
            logger.warning("No model to save")
            return False

        try:
            model_data = {
                "model": self.model,
                "scaler": self.scaler,
                "feature_names": self.feature_names,
                "last_trained": self.last_trained,
                "config": {
                    "model_type": self.model_type,
                    "contamination": self.contamination,
                    "n_estimators": self.n_estimators,
                }
            }
            with open(path, "wb") as f:
                pickle.dump(model_data, f)
            logger.info("Model saved to %s", path)
            return True
        except Exception as e:
            logger.error("Failed to save model: %s", e)
            return False

    async def load_model(self, path: Path) -> bool:
        """Load trained model from disk."""
        if not path.exists():
            logger.warning("Model file does not exist: %s", path)
            return False

        try:
            with open(path, "rb") as f:
                model_data = pickle.load(f)

            self.model = model_data["model"]
            self.scaler = model_data["scaler"]
            self.feature_names = model_data.get("feature_names", self.feature_names)
            self.last_trained = model_data.get("last_trained")

            # Verify config compatibility
            saved_config = model_data.get("config", {})
            if saved_config.get("model_type") != self.model_type:
                logger.warning("Model type mismatch: saved=%s, current=%s",
                              saved_config.get("model_type"), self.model_type)

            logger.info("Model loaded from %s (trained: %s)", path, self.last_trained)
            return True
        except Exception as e:
            logger.error("Failed to load model: %s", e)
            return False
