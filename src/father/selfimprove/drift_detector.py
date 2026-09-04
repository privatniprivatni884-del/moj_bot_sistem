"""Drift detection (SI-6 §5)."""
from __future__ import annotations

__all__ = ["fallback_rate_alert", "drift_alert_ks", "check_drift", "DEFAULT_FALLBACK_RATE_ALERT"]

DEFAULT_FALLBACK_RATE_ALERT = 0.10


def fallback_rate_alert(fallback_count: int, total: int, threshold: float = DEFAULT_FALLBACK_RATE_ALERT) -> bool:
    if total <= 0:
        return False
    return (fallback_count / total) > threshold


def drift_alert_ks(reward_samples_a, reward_samples_b, p_threshold: float = 0.01) -> bool:
    """Raise alert if two reward sample sets differ significantly (KS test)."""
    try:
        from scipy import stats
    except Exception:
        # Fallback: mean-shift heuristic
        if not reward_samples_a or not reward_samples_b:
            return False
        mean_a = sum(reward_samples_a) / len(reward_samples_a)
        mean_b = sum(reward_samples_b) / len(reward_samples_b)
        return abs(mean_a - mean_b) > 0.3
    if len(reward_samples_a) < 2 or len(reward_samples_b) < 2:
        return False
    _, p = stats.ks_2samp(reward_samples_a, reward_samples_b)
    return p < p_threshold


async def check_drift(db_cfg, experiment_id: int) -> list[str]:
    """Return a list of drift alert strings; empty if no drift."""
    from src.father.selfimprove.bandit_state import get_all_bandit_states
    states = await get_all_bandit_states(db_cfg, experiment_id)
    alerts: list[str] = []
    if not states:
        return alerts
    # Compare first (best) state reward mean vs each other; flag large divergence
    rewards = [s.rewards for s in states]
    if len(rewards) >= 2:
        best = max(rewards)
        for s in states:
            if s.rewards is not None and abs(s.rewards - best) > 1.0 and s.pulls >= 20:
                alerts.append(f"reward divergence variant={s.variant_id}")
    return alerts
