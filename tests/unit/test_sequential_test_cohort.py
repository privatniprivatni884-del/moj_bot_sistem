from __future__ import annotations

from math import isclose

import pytest

from src.father.selfimprove.sequential_test import (
    SequentialConfigError,
    SequentialResult,
    _norm_ppf,
    _reset_state,
    should_stop_early_for_cohort,
    update_cohort_sequential_test,
)


@pytest.fixture(autouse=True)
def _clean_state():
    _reset_state()
    yield
    _reset_state()


def _z(p: float) -> float:
    return -_norm_ppf(p / 2.0)


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_pocock_stops_when_observed_z_exceeds_constant_boundary():
    """Pocock uses a constant critical z at every look equal to alpha/K per look.
    
    K=4, alpha=0.05 -> nominal per-look alpha=0.0125 -> boundary z = -norm.ppf(0.00625).
    A p-value of 0.001 (z~3.29) must cross; a p-value of 0.9 (z~0.13) must not.
    """
    alpha = 0.05
    r1: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", {1: {"p_value": 0.001}}, method="pocock", alpha=alpha, max_looks=4
    )
    expected_boundary = -_norm_ppf((alpha / 4) / 2)
    assert isclose(r1.boundary_z, expected_boundary, rel_tol=1e-6)
    assert isclose(r1.boundary_z, 2.497705474412373, rel_tol=1e-6)
    assert isclose(r1.observed_z, _z(0.001), rel_tol=1e-6)
    assert r1.stop is True
    assert r1.look == 1
    assert r1.max_looks == 4
    assert r1.stopped_variant_id == 1
    assert r1.method == "pocock"

    r2: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_b", {2: {"p_value": 0.9}}, method="pocock", alpha=alpha, max_looks=4
    )
    assert isclose(r2.observed_z, _z(0.9), rel_tol=1e-6)
    assert r2.stop is False
    assert r2.stopped_variant_id is None


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_pocock_boundary_is_constant_across_looks():
    """Pocock keeps an identical critical z across all looks for a given cohort."""
    results = {1: {"p_value": 0.5}}
    boundaries = []
    for _look in range(1, 4):
        r: SequentialResult = await update_cohort_sequential_test(
            1, "cohort_a", results, method="pocock", alpha=0.05, max_looks=4
        )
        boundaries.append(r.boundary_z)
    assert all(isclose(b, boundaries[0], rel_tol=1e-9) for b in boundaries)


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_obf_boundary_is_conservative_early_and_aggressive_late():
    """O'Brien-Fleming z_i = z_crit * sqrt(K/i) -> larger early, down to z_crit at final look."""
    alpha = 0.05
    z_crit = -_norm_ppf(alpha / 2)
    boundaries = {}
    results = {1: {"p_value": 0.5}}
    for look in range(1, 5):
        r: SequentialResult = await update_cohort_sequential_test(
            1, "cohort_a", results, method="obrien_fleming", alpha=alpha, max_looks=4
        )
        boundaries[look] = r.boundary_z
        expected = z_crit * (4 / look) ** 0.5
        assert isclose(r.boundary_z, expected, rel_tol=1e-6)

    assert boundaries[1] > boundaries[2] > boundaries[3] > boundaries[4]
    assert isclose(boundaries[4], z_crit, rel_tol=1e-9)


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_obf_does_not_stop_early_on_moderate_pvalue_but_stops_at_final_look():
    """At look 1 the boundary is z_crit*2 (~3.92); p=0.036 (z~2.10) stays under
    the conservative early boundaries (3.92 / 2.77 / 2.26) and only crosses once
    the final-look boundary drops to z_crit (~1.96).
    """
    for expected_look in (1, 2, 3):
        r: SequentialResult = await update_cohort_sequential_test(
            1, "cohort_a", {1: {"p_value": 0.036}}, method="obrien_fleming", alpha=0.05, max_looks=4
        )
        assert r.look == expected_look
        assert r.stop is False

    r_final: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", {1: {"p_value": 0.036}}, method="obrien_fleming", alpha=0.05, max_looks=4
    )
    assert r_final.look == 4
    assert r_final.stop is True


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_independent_state_per_cohort():
    """Each cohort maintains independent sequential state."""
    # First update for cohort_a
    r1: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", {1: {"p_value": 0.001}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r1.look == 1
    assert r1.stop is True
    
    # First update for cohort_b - should be at look 1
    r2: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_b", {1: {"p_value": 0.5}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r2.look == 1
    assert r2.stop is False
    
    # Second update for cohort_a - should be at look 2
    r3: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", {1: {"p_value": 0.5}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r3.look == 2
    assert r3.stop is False  # stop is recomputed based on current data
    
    # Second update for cohort_b - should be at look 2
    r4: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_b", {1: {"p_value": 0.5}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r4.look == 2
    assert r4.stop is False


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_independent_state_per_experiment():
    """Different experiments maintain independent cohort state."""
    r1: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", {1: {"p_value": 0.001}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r1.look == 1
    
    r2: SequentialResult = await update_cohort_sequential_test(
        2, "cohort_a", {1: {"p_value": 0.5}}, method="pocock", alpha=0.05, max_looks=4
    )
    assert r2.look == 1  # Experiment 2 cohort_a starts fresh at look 1


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_stopped_variant_is_the_one_with_smallest_pvalue():
    """The reported stopped_variant_id is the variant producing the strongest signal."""
    results = {
        1: {"p_value": 0.01},
        2: {"p_value": 0.00001},
    }
    r: SequentialResult = await update_cohort_sequential_test(
        1, "cohort_a", results, method="pocock", alpha=0.05, max_looks=2
    )
    assert r.observed_z == pytest.approx(_z(0.00001), rel=1e-6)
    assert r.stopped_variant_id == 2


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_unknown_method_rejected():
    with pytest.raises(SequentialConfigError):
        await update_cohort_sequential_test(1, "cohort_a", {1: {"p_value": 0.5}}, method="bogus")


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_invalid_alpha_rejected():
    with pytest.raises(SequentialConfigError):
        await update_cohort_sequential_test(1, "cohort_a", {1: {"p_value": 0.5}}, method="pocock", alpha=1.5)


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_invalid_max_looks_rejected():
    with pytest.raises(SequentialConfigError):
        await update_cohort_sequential_test(1, "cohort_a", {1: {"p_value": 0.5}}, method="pocock", max_looks=0)


@pytest.mark.asyncio
async def test_update_cohort_sequential_test_no_pvalue_result_raises():
    with pytest.raises(SequentialConfigError):
        await update_cohort_sequential_test(1, "cohort_a", {1: {}}, method="pocock", alpha=0.05, max_looks=3)


@pytest.mark.asyncio
async def test_should_stop_early_for_cohort_flips_after_boundary_crossing():
    """should_stop_early_for_cohort reflects the most recent sequential update for the experiment/cohort."""
    assert await should_stop_early_for_cohort(1, "cohort_a") is False
    await update_cohort_sequential_test(1, "cohort_a", {1: {"p_value": 0.001}}, method="pocock", alpha=0.05, max_looks=4)
    assert await should_stop_early_for_cohort(1, "cohort_a") is True


@pytest.mark.asyncio
async def test_should_stop_early_for_cohort_independent_per_cohort():
    """Different cohorts have independent stop state."""
    assert await should_stop_early_for_cohort(1, "cohort_a") is False
    assert await should_stop_early_for_cohort(1, "cohort_b") is False
    
    await update_cohort_sequential_test(1, "cohort_a", {1: {"p_value": 0.001}}, method="pocock", alpha=0.05, max_looks=4)
    
    assert await should_stop_early_for_cohort(1, "cohort_a") is True
    assert await should_stop_early_for_cohort(1, "cohort_b") is False


@pytest.mark.asyncio
async def test_should_stop_early_for_cohort_returns_false_for_unknown_experiment():
    """Returns False for experiments that have never been updated."""
    assert await should_stop_early_for_cohort(999, "cohort_a") is False


@pytest.mark.asyncio
async def test_should_stop_early_for_cohort_returns_false_for_unknown_cohort():
    """Returns False for cohorts that have never been updated."""
    assert await should_stop_early_for_cohort(1, "unknown_cohort") is False