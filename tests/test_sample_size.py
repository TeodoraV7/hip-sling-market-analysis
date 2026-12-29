"""Sample size functions against the tables in docs/08_ab_test_plan.md section 7."""

import pytest

from hipnomad_ab.stats import (
    days_needed, sample_size_miller, sample_size_pooled, sample_size_statsmodels,
    smallest_detectable_lift,
)


@pytest.mark.parametrize("p_a, lift, expected", [
    (0.05, 0.30, 3780), (0.05, 0.50, 1471),
    (0.10, 0.30, 1774), (0.10, 0.50, 686),
    (0.20, 0.30, 772), (0.20, 0.50, 294),
    (0.20, 0.25, 1094),
])
def test_pooled_matches_the_plan(p_a, lift, expected):
    assert sample_size_pooled(p_a, p_a * (1 + lift)) == pytest.approx(expected, abs=1)


def test_evan_miller_matches_the_plan():
    assert sample_size_miller(0.20, 0.25) == pytest.approx(1030, abs=1)


@pytest.mark.parametrize("p_a", [0.02, 0.10, 0.30])
@pytest.mark.parametrize("confidence", [0.95, 0.90])
def test_statsmodels_agrees_with_the_formula(p_a, confidence):
    args = (p_a, p_a * 1.4, confidence)
    assert sample_size_statsmodels(*args) == pytest.approx(sample_size_pooled(*args), rel=0.001)


def test_smallest_lift_inverts_the_sample_size():
    assert smallest_detectable_lift(0.10, sample_size_pooled(0.10, 0.14)) == pytest.approx(0.40)
    assert smallest_detectable_lift(0.10, 1) is None


def test_days_are_rounded_up():
    assert days_needed(100, 20) == 10
    assert days_needed(100.2, 20) == 11
