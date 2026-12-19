"""Read the factor tearsheets of one run as one family of statistical tests.

Harvey, Liu and Zhu (2016), "... and the Cross-Section of Expected Returns",
hold a new factor to a higher t-statistic than the usual 2.0 because of the
many factors tried to find one; the Bonferroni bound is the conservative
reading of the same point. This module states how many IC tests a Factor Lab
run made and which of them hold at one family-wise rate.

The account covers the factors and horizons of the run that carries it. It
says nothing about the factors tried on earlier runs.
"""

from __future__ import annotations

import math
from typing import Any

ALPHA = 0.05
# The conventional single-test t-statistic (two-sided 5 %) and the hurdle
# Harvey, Liu and Zhu name for a new factor; both are stated, neither decides.
CONVENTIONAL_T = 2.0
HLZ_T = 3.0


def two_sided_p(t_stat: float) -> float:
    """Two-sided p-value of a statistic read against the standard normal."""
    return math.erfc(abs(float(t_stat)) / math.sqrt(2.0))


def multiple_testing_reading(tearsheets: dict[str, Any], *, alpha: float = ALPHA) -> dict[str, Any]:
    """Count the IC tests of one run and read each under a Bonferroni bound.

    A test is one factor at one horizon whose IC carries a Newey-West
    t-statistic. Each row states that t-statistic, its two-sided p-value and
    the same value multiplied by the number of tests (capped at 1); a row is
    ``significant`` when the plain p-value is at most ``alpha / tests``. The
    sign of the t-statistic is not read: an inverse factor clears too.
    """
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    rows: list[dict[str, Any]] = []
    for sheet in tearsheets.values():
        name = sheet.get("factor_name")
        horizons = sheet.get("horizons") or {}
        for key in sorted(horizons, key=_horizon_key):
            t_stat = (horizons[key].get("ic") or {}).get("t_stat_nw")
            if not isinstance(t_stat, int | float) or isinstance(t_stat, bool):
                continue
            if not math.isfinite(t_stat):
                continue
            rows.append({"factor": name, "horizon": _horizon_key(key), "t_stat_nw": t_stat})
    tests = len(rows)
    # Every factor at every horizon is one pair; a pair without a t-statistic is
    # not a test, and the difference says how many of the table's rows stayed out.
    pairs = sum(len(sheet.get("horizons") or {}) for sheet in tearsheets.values())
    threshold = round(alpha / tests, 8) if tests else None
    cleared = 0
    for row in rows:
        p_value = two_sided_p(row["t_stat_nw"])
        significant = p_value <= threshold
        cleared += int(significant)
        row["p_value"] = p_value
        row["p_adjusted"] = min(1.0, p_value * tests)
        row["significant"] = significant
    return {
        "alpha": alpha,
        "method": "bonferroni",
        "factors": len(tearsheets),
        "tests": tests,
        "pairs": pairs,
        "unread": pairs - tests,
        "p_threshold": threshold,
        "conventional_t": CONVENTIONAL_T,
        "hlz_t": HLZ_T,
        "cleared": cleared,
        "rows": rows,
    }


def _horizon_key(key: Any) -> Any:
    """Order horizons numerically when the keys are numbers, as written otherwise."""
    try:
        return int(key)
    except (TypeError, ValueError):
        return key
