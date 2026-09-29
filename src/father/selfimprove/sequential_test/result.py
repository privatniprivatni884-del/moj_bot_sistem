"""Sequential testing result dataclass."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SequentialResult:
    """Outcome of a single sequential-test look.

    Attributes
    ----------
    stop:
        ``True`` when the observed z-statistic crossed the boundary (reject H0).
    look:
        The (1-based) look attempt that produced this result, capped at ``max_looks``.
    max_looks:
        The configured maximum number of looks (``K``).
    boundary_z:
        Critical z for this look under the configured method.
    observed_z:
        Largest absolute z-statistic observed across the supplied variant results.
    stopped_variant_id:
        Variant id producing the crossing signal, or ``None`` when not stopping.
    alpha_spent:
        Nominal alpha implied by the boundary at this look (two-sided tail mass).
    method:
        Boundary family used (``"pocock"`` or ``"obrien_fleming"``).
    """

    stop: bool
    look: int
    max_looks: int
    boundary_z: float
    observed_z: float
    stopped_variant_id: int | None
    alpha_spent: float
    method: str
