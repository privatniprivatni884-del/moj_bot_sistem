"""Optimizer metrics + ROI (SI-6 §13)."""
from __future__ import annotations

__all__ = [
    "compute_savings", "compute_overhead", "compute_roi", "should_alert_roi",
    "format_metrics", "DEFAULT_ROI_TARGET",
]

DEFAULT_ROI_TARGET = 3.0
_ROI_ALERT_THRESHOLD = 1.5
_ROI_ROLLBACK_THRESHOLD = 1.0


def compute_savings(baseline_cpi: float, optimized_cpi: float, interactions: float) -> float:
    return max(0.0, (baseline_cpi - optimized_cpi) * interactions)


def compute_overhead(optimizer_cost: float, exploration_cost: float, eval_cost: float, analyst_cost: float) -> float:
    return optimizer_cost + exploration_cost + eval_cost + analyst_cost


def compute_roi(savings: float, overhead: float) -> float:
    if overhead <= 0:
        return 0.0
    return savings / overhead


def should_alert_roi(roi: float) -> bool:
    return roi < _ROI_ALERT_THRESHOLD or roi < _ROI_ROLLBACK_THRESHOLD


def format_metrics(metrics: dict) -> str:
    lines = []
    for k, v in metrics.items():
        if isinstance(v, bool):
            lines.append(f"optimizer_{k} {'1' if v else '0'}")
        else:
            lines.append(f"optimizer_{k} {float(v)}")
    return "\n".join(lines)
