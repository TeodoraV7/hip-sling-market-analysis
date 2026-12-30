"""Sample size of a two-sided test of two proportions (docs/08_ab_test_plan.md, sections 7-8)."""

from math import ceil, sqrt
from statistics import NormalDist

from scipy.optimize import brentq
from statsmodels.stats.proportion import power_proportions_2indep


def _n_per_group(p_a: float, p_b: float, p_null: float, confidence: float, power: float) -> float:
    # Exact quantiles: the plan writes z as 1.96 and 0.84, but its table is computed with these
    z_alpha = NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    z_beta = NormalDist().inv_cdf(power)
    return (z_alpha * sqrt(2 * p_null * (1 - p_null))
            + z_beta * sqrt(p_a * (1 - p_a) + p_b * (1 - p_b))) ** 2 / (p_b - p_a) ** 2


def sample_size_pooled(p_a: float, p_b: float, confidence: float = 0.95, power: float = 0.80) -> float:
    """Visitors per group with the formula of this plan (pooled variance under H0), not rounded."""
    return _n_per_group(p_a, p_b, (p_a + p_b) / 2, confidence, power)


def sample_size_miller(p_a: float, p_b: float, confidence: float = 0.95, power: float = 0.80) -> float:
    """Evan Miller's calculator: p_A instead of the pooled rate under H0. Cross-check only."""
    return _n_per_group(p_a, p_b, p_a, confidence, power)


def sample_size_statsmodels(p_a: float, p_b: float, confidence: float = 0.95, power: float = 0.80) -> float:
    """The n at which statsmodels reports the wanted power. Cross-check only."""
    def gap(n):
        return power_proportions_2indep(
            p_b - p_a, p_a, n, alpha=1 - confidence, return_results=False) - power
    return brentq(gap, 2, 1e8)


def smallest_detectable_lift(
    p_a: float, n_per_group: float, confidence: float = 0.95, power: float = 0.80,
) -> float | None:
    """Smallest relative increase over p_a found with the wanted power; None if there is none."""
    highest = (1 - 1e-9) / p_a - 1
    if sample_size_pooled(p_a, p_a * (1 + highest), confidence, power) > n_per_group:
        return None
    return brentq(
        lambda lift: sample_size_pooled(p_a, p_a * (1 + lift), confidence, power) - n_per_group,
        1e-4, highest)


def days_needed(n_per_group: float, visitors_per_day: float) -> int:
    """Whole days until both groups are full, at an even split."""
    return ceil(2 * ceil(n_per_group) / visitors_per_day)
