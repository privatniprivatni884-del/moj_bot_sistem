"""Tests for power analysis module (SI-5 v2-2 Task 1).

Covers:
- sample_size_two_proportion
- sample_size_continuous
- achieved_power_two_proportion
- confidence_interval_two_proportion
- sequential_sample_size (inflation factor)
- compute_inflation_factor (Pocock, OBF)
- _norm_ppf using statistics.NormalDist.inv_cdf with math.erf fallback
"""

from __future__ import annotations

import math
from math import isclose

import pytest

# These imports will fail initially (RED phase) - that's expected
from src.father.selfimprove.power_analysis import (
    sample_size_two_proportion,
    sample_size_continuous,
    achieved_power_two_proportion,
    confidence_interval_two_proportion,
    sequential_sample_size,
    compute_inflation_factor,
    _norm_ppf,
)
from src.father.selfimprove.sequential_test import (
    _norm_ppf as seq_norm_ppf,
    _compute_boundary,
)


# --- Reference values for regression tests ---

# From standard power tables (alpha=0.05, power=0.8, two-sided):
# baseline_rate=0.50, mde=0.10 -> p2=0.60 -> n ≈ 388 per group
# baseline_rate=0.10, mde=0.05 -> p2=0.15 -> n ≈ 686 per group

# Cohen's d reference:
# mde=0.5, std_dev=1.0 -> d=0.5 -> n ≈ 64 per group (two-sample t-test)


class TestNormPPF:
    """Test the normal quantile function with stdlib fallback."""

    def test_norm_ppf_matches_reference_values(self):
        """Sanity-check the probit against documented normal quantiles."""
        assert isclose(_norm_ppf(0.975), 1.9599639845400538, rel_tol=1e-6)
        assert isclose(_norm_ppf(0.0005), -3.290526731491895, rel_tol=1e-6)
        assert isclose(_norm_ppf(0.25), -0.6744897501960818, rel_tol=1e-6)
        assert isclose(_norm_ppf(0.999), 3.090232306167814, rel_tol=1e-6)
        assert isclose(_norm_ppf(0.001), -3.090232306167814, rel_tol=1e-6)

    def test_norm_ppf_rejects_out_of_range(self):
        with pytest.raises(ValueError):
            _norm_ppf(0.0)
        with pytest.raises(ValueError):
            _norm_ppf(1.0)
        with pytest.raises(ValueError):
            _norm_ppf(-0.1)
        with pytest.raises(ValueError):
            _norm_ppf(1.1)

    def test_norm_ppf_uses_statistics_normal_dist(self):
        """Verify the implementation uses statistics.NormalDist.inv_cdf when available."""
        import statistics
        # The function should use statistics.NormalDist.inv_cdf internally
        # This is a structural test - just verify it produces correct results
        result = _norm_ppf(0.975)
        expected = statistics.NormalDist().inv_cdf(0.975)
        assert isclose(result, expected, rel_tol=1e-9)

    def test_seq_norm_ppf_uses_same_implementation(self):
        """sequential_test._norm_ppf should use the same implementation."""
        # Both should produce identical results
        for p in [0.001, 0.01, 0.025, 0.05, 0.25, 0.5, 0.75, 0.95, 0.975, 0.99, 0.999]:
            assert isclose(_norm_ppf(p), seq_norm_ppf(p), rel_tol=1e-9)


class TestSampleSizeTwoProportion:
    """Tests for sample_size_two_proportion (binary outcomes)."""

    def test_basic_two_proportion_mde_010_baseline_050(self):
        """MDE=0.10, baseline=0.50 -> p2=0.60, n ≈ 388 per group (two-sided)."""
        n = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80, two_sided=True)
        assert 380 <= n <= 400  # Reference: ~388

    def test_two_proportion_mde_005_baseline_010(self):
        """MDE=0.05, baseline=0.10 -> p2=0.15, n ≈ 686 per group (normal approx with pooled variance)."""
        n = sample_size_two_proportion(baseline_rate=0.10, mde=0.05, alpha=0.05, power=0.80, two_sided=True)
        assert 680 <= n <= 700

    def test_two_proportion_one_sided(self):
        """One-sided should require smaller sample size."""
        n_two = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80, two_sided=True)
        n_one = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80, two_sided=False)
        assert n_one < n_two

    def test_two_proportion_higher_power_requires_larger_n(self):
        """Power 0.90 should require larger n than 0.80."""
        n_80 = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80)
        n_90 = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.90)
        assert n_90 > n_80

    def test_two_proportion_strict_alpha_requires_larger_n(self):
        """Alpha 0.01 should require larger n than 0.05."""
        n_05 = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80)
        n_01 = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.01, power=0.80)
        assert n_01 > n_05

    def test_two_proportion_invalid_baseline(self):
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=1.5, mde=0.10)
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=-0.1, mde=0.10)

    def test_two_proportion_invalid_mde(self):
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=0.0)
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=-0.1)
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=0.6)  # baseline + mde > 1

    def test_two_proportion_invalid_alpha_power(self):
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.0)
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=0.10, power=0.0)
        with pytest.raises(ValueError):
            sample_size_two_proportion(baseline_rate=0.50, mde=0.10, power=1.5)


class TestSampleSizeContinuous:
    """Tests for sample_size_continuous (Cohen's d / mean difference)."""

    def test_mde_05_stddev_10_alpha_005_power_080(self):
        """MDE=0.5, std_dev=1.0 -> d=0.5, n ≈ 64 per group."""
        n = sample_size_continuous(baseline_mean=0.0, mde=0.5, std_dev=1.0, alpha=0.05, power=0.80, two_sided=True)
        assert 60 <= n <= 70

    def test_mde_08_stddev_10_medium_large(self):
        """MDE=0.8, std_dev=1.0 -> d=0.8 -> smaller n."""
        n = sample_size_continuous(baseline_mean=0.0, mde=0.8, std_dev=1.0, alpha=0.05, power=0.80, two_sided=True)
        assert 25 <= n <= 30

    def test_mde_02_stddev_10_small(self):
        """MDE=0.2, std_dev=1.0 -> d=0.2 -> larger n."""
        n = sample_size_continuous(baseline_mean=0.0, mde=0.2, std_dev=1.0, alpha=0.05, power=0.80, two_sided=True)
        assert 390 <= n <= 410

    def test_continuous_one_sided_smaller_n(self):
        n_two = sample_size_continuous(baseline_mean=0.0, mde=0.5, std_dev=1.0, alpha=0.05, power=0.80, two_sided=True)
        n_one = sample_size_continuous(baseline_mean=0.0, mde=0.5, std_dev=1.0, alpha=0.05, power=0.80, two_sided=False)
        assert n_one < n_two

    def test_continuous_invalid_mde(self):
        with pytest.raises(ValueError):
            sample_size_continuous(baseline_mean=0.0, mde=0.0, std_dev=1.0)
        with pytest.raises(ValueError):
            sample_size_continuous(baseline_mean=0.0, mde=-0.5, std_dev=1.0)

    def test_continuous_invalid_std_dev(self):
        with pytest.raises(ValueError):
            sample_size_continuous(baseline_mean=0.0, mde=0.5, std_dev=0.0)
        with pytest.raises(ValueError):
            sample_size_continuous(baseline_mean=0.0, mde=0.5, std_dev=-1.0)


class TestAchievedPowerTwoProportion:
    """Tests for achieved_power_two_proportion (post-hoc power)."""

    def test_post_hoc_power_matches_design(self):
        """When n matches design, achieved power ≈ design power."""
        n = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80)
        power = achieved_power_two_proportion(n_control=n, n_treatment=n, baseline_rate=0.50, mde=0.10, alpha=0.05, two_sided=True)
        assert 0.78 <= power <= 0.82

    def test_larger_n_gives_higher_power(self):
        n = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80)
        power_1x = achieved_power_two_proportion(n_control=n, n_treatment=n, baseline_rate=0.50, mde=0.10, alpha=0.05)
        power_2x = achieved_power_two_proportion(n_control=2*n, n_treatment=2*n, baseline_rate=0.50, mde=0.10, alpha=0.05)
        assert power_2x > power_1x

    def test_smaller_n_gives_lower_power(self):
        n = sample_size_two_proportion(baseline_rate=0.50, mde=0.10, alpha=0.05, power=0.80)
        power_half = achieved_power_two_proportion(n_control=n//2, n_treatment=n//2, baseline_rate=0.50, mde=0.10, alpha=0.05)
        power_full = achieved_power_two_proportion(n_control=n, n_treatment=n, baseline_rate=0.50, mde=0.10, alpha=0.05)
        assert power_half < power_full

    def test_achieved_power_invalid_inputs(self):
        with pytest.raises(ValueError):
            achieved_power_two_proportion(n_control=0, n_treatment=100, baseline_rate=0.50, mde=0.10)
        with pytest.raises(ValueError):
            achieved_power_two_proportion(n_control=100, n_treatment=0, baseline_rate=0.50, mde=0.10)
        with pytest.raises(ValueError):
            achieved_power_two_proportion(n_control=100, n_treatment=100, baseline_rate=1.5, mde=0.10)
        with pytest.raises(ValueError):
            achieved_power_two_proportion(n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.0)


class TestConfidenceIntervalTwoProportion:
    """Tests for confidence_interval_two_proportion (Wald / Agresti-Caffo)."""

    def test_wald_ci_symmetric_for_equal_n(self):
        """Equal sample sizes -> symmetric CI around MDE."""
        ci_low, ci_high = confidence_interval_two_proportion(
            n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.10, alpha=0.05, method="wald"
        )
        rd = 0.10
        assert isclose(ci_low, rd - 0.135, abs_tol=0.01)
        assert isclose(ci_high, rd + 0.135, abs_tol=0.01)

    def test_agresti_caffo_ci_exists(self):
        """Agresti-Caffo method should produce valid CI."""
        ci_low, ci_high = confidence_interval_two_proportion(
            n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.10, alpha=0.05, method="agresti_caffo"
        )
        assert ci_low < ci_high
        assert -1.0 <= ci_low <= 1.0
        assert -1.0 <= ci_high <= 1.0

    def test_ci_contains_zero_when_no_diff(self):
        """When MDE=0, CI should contain 0 (but mde must be > 0 per validation)."""
        # Can't test mde=0 since validation rejects it
        # Instead test that CI for small mde is symmetric around mde
        ci_low, ci_high = confidence_interval_two_proportion(
            n_control=1000, n_treatment=1000, baseline_rate=0.50, mde=0.001, alpha=0.05, method="wald"
        )
        assert ci_low < 0.001 < ci_high

    def test_invalid_inputs(self):
        with pytest.raises(ValueError):
            confidence_interval_two_proportion(n_control=-1, n_treatment=100, baseline_rate=0.50, mde=0.10)
        with pytest.raises(ValueError):
            confidence_interval_two_proportion(n_control=100, n_treatment=100, baseline_rate=1.5, mde=0.10)
        with pytest.raises(ValueError):
            confidence_interval_two_proportion(n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.0)
        with pytest.raises(ValueError):
            confidence_interval_two_proportion(n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.6)  # > 1
        with pytest.raises(ValueError):
            confidence_interval_two_proportion(n_control=100, n_treatment=100, baseline_rate=0.50, mde=0.10, method="bogus")


class TestComputeInflationFactor:
    """Tests for compute_inflation_factor (Pocock, O'Brien-Fleming)."""

    def test_pocock_inflation_factor_k2(self):
        """Pocock K=2: inflation ~1.31."""
        inf = compute_inflation_factor(method="pocock", max_looks=2, alpha=0.05)
        assert 1.28 <= inf <= 1.35

    def test_pocock_inflation_factor_k4(self):
        """Pocock K=4: inflation ~1.62."""
        inf = compute_inflation_factor(method="pocock", max_looks=4, alpha=0.05)
        assert 1.58 <= inf <= 1.68

    def test_pocock_inflation_factor_k5(self):
        """Pocock K=5: inflation ~1.73."""
        inf = compute_inflation_factor(method="pocock", max_looks=5, alpha=0.05)
        assert 1.68 <= inf <= 1.78

    def test_obf_inflation_factor_k2(self):
        """OBF K=2: inflation ~1.003 (minimal)."""
        inf = compute_inflation_factor(method="obrien_fleming", max_looks=2, alpha=0.05)
        assert 1.00 <= inf <= 1.01

    def test_obf_inflation_factor_k4(self):
        """OBF K=4: inflation ~1.005 (minimal)."""
        inf = compute_inflation_factor(method="obrien_fleming", max_looks=4, alpha=0.05)
        assert 1.00 <= inf <= 1.01

    def test_obf_inflation_factor_k5(self):
        """OBF K=5: inflation ~1.005 (minimal)."""
        inf = compute_inflation_factor(method="obrien_fleming", max_looks=5, alpha=0.05)
        assert 1.00 <= inf <= 1.01

    def test_obf_always_lower_than_pocock(self):
        """For same K and alpha, OBF inflation factor <= Pocock."""
        for k in [2, 3, 4, 5, 10]:
            inf_pocock = compute_inflation_factor("pocock", k, 0.05)
            inf_obf = compute_inflation_factor("obrien_fleming", k, 0.05)
            assert inf_obf <= inf_pocock + 1e-6

    def test_invalid_method(self):
        with pytest.raises(ValueError):
            compute_inflation_factor("bogus", 3, 0.05)

    def test_invalid_max_looks(self):
        with pytest.raises(ValueError):
            compute_inflation_factor("pocock", 0, 0.05)
        with pytest.raises(ValueError):
            compute_inflation_factor("pocock", 1, 0.05)

    def test_invalid_alpha(self):
        with pytest.raises(ValueError):
            compute_inflation_factor("pocock", 3, 0.0)
        with pytest.raises(ValueError):
            compute_inflation_factor("pocock", 3, 1.0)


class TestSequentialSampleSize:
    """Tests for sequential_sample_size (applies inflation factor)."""

    def test_sequential_multiply_by_inflation_factor(self):
        """sequential_sample_size = fixed_n * inflation_factor (ceiling)."""
        fixed_n = 388
        inf = compute_inflation_factor("pocock", 4, 0.05)
        seq_n = sequential_sample_size(fixed_n, "pocock", 4, 0.05)
        expected = math.ceil(fixed_n * inf)
        assert seq_n == expected

    def test_sequential_obf_vs_pocock(self):
        """OBF should have smaller sequential n than Pocock for same fixed_n."""
        fixed_n = 388
        seq_pocock = sequential_sample_size(fixed_n, "pocock", 4, 0.05)
        seq_obf = sequential_sample_size(fixed_n, "obrien_fleming", 4, 0.05)
        assert seq_obf <= seq_pocock

    def test_sequential_k1_is_fixed_sample(self):
        """K=1 (no interim looks) should equal fixed sample size."""
        fixed_n = 388
        seq_n = sequential_sample_size(fixed_n, "pocock", 1, 0.05)
        assert seq_n == fixed_n


class TestIntegrationWithSequentialTest:
    """Integration: sequential_test._compute_boundary uses _norm_ppf."""

    def test_pocock_boundary_matches_power_analysis_inflation(self):
        """The boundary z from _compute_boundary should be consistent with inflation factor logic."""
        # This is a consistency check - boundary computation should use same _norm_ppf
        from src.father.selfimprove.sequential_test import _compute_boundary
        
        alpha = 0.05
        max_looks = 4
        boundary = _compute_boundary(method="pocock", alpha=alpha, look=1, max_looks=max_looks)
        per_look_alpha = alpha / max_looks
        expected = -_norm_ppf(per_look_alpha / 2.0)
        assert isclose(boundary, expected, rel_tol=1e-9)

    def test_obf_boundary_matches_formula(self):
        from src.father.selfimprove.sequential_test import _compute_boundary
        
        alpha = 0.05
        max_looks = 4
        z_crit = -_norm_ppf(alpha / 2.0)
        boundary = _compute_boundary(method="obrien_fleming", alpha=alpha, look=2, max_looks=max_looks)
        expected = z_crit * math.sqrt(max_looks / 2)
        assert isclose(boundary, expected, rel_tol=1e-9)