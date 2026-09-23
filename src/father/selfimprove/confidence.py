"""Multi-dimensional confidence and calibration for proactive KB."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


@dataclass
class ConfidenceDimensions:
    """Multi-dimensional confidence scores for an answer."""
    completeness: float
    accuracy: float
    relevance: float
    consistency: float


def _get_weights() -> dict[str, float]:
    """Get confidence dimension weights from environment with defaults."""
    return {
        "completeness": float(os.getenv("PROACTIVE_KB_WEIGHT_COMPLETENESS", "0.30")),
        "accuracy": float(os.getenv("PROACTIVE_KB_WEIGHT_ACCURACY", "0.35")),
        "relevance": float(os.getenv("PROACTIVE_KB_WEIGHT_RELEVANCE", "0.20")),
        "consistency": float(os.getenv("PROACTIVE_KB_WEIGHT_CONSISTENCY", "0.15")),
    }


def compute_calibrated_confidence(dims: dict[str, float]) -> float:
    """Compute weighted calibrated confidence from dimension scores.

    Args:
        dims: Dictionary with keys completeness, accuracy, relevance, consistency

    Returns:
        Weighted sum of dimension scores, clamped to [0.0, 1.0]
    """
    weights = _get_weights()
    total = sum(
        dims.get(k, 0.0) * weights.get(k, 0.0)
        for k in ("completeness", "accuracy", "relevance", "consistency")
    )
    return max(0.0, min(1.0, total))


def calibrate_confidence(raw_confidence: float, a: float = 1.0, b: float = 0.0) -> float:
    """Apply Platt scaling (sigmoid) to raw confidence.

    Args:
        raw_confidence: Raw confidence score in [0.0, 1.0]
        a: Scale parameter (default 1.0)
        b: Shift parameter (default 0.0)

    Returns:
        Calibrated confidence in [0.0, 1.0]
    """
    x = a * raw_confidence + b
    return 1.0 / (1.0 + math.exp(-x))


def get_calibration_params() -> tuple[float, float]:
    """Get Platt scaling parameters from environment with defaults.

    Returns:
        Tuple of (a, b) parameters for sigmoid
    """
    a = float(os.getenv("PROACTIVE_KB_CALIBRATION_A", "1.0"))
    b = float(os.getenv("PROACTIVE_KB_CALIBRATION_B", "0.0"))
    return a, b


def get_retrain_hours() -> int:
    """Get calibration retrain interval from environment.

    Returns:
        Hours between retraining (default 24)
    """
    return int(os.getenv("PROACTIVE_KB_CALIBRATION_RETRAIN_HOURS", "24"))
