"""Walk-Forward Efficiency: how much of a fold's fitted performance reached the window
after it (Pardo, 2008). Each fold's winner earned a return while it was selected and
another on the window it was held out for; the ratio of the two, read per bar so that a
longer training window is not held against it, is the efficiency of that fold.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

WFE_FIELDS = ("ratio", "folds_read", "folds_total")


def walk_forward_efficiency(folds: list[dict[str, Any]]) -> dict[str, float | int] | None:
    """The median fold ratio over the folds that can state one, or ``None``.

    A fold states a ratio only when its winner made money in sample and both of its
    returns are finite: the ratio of a training return at or below zero says nothing
    about what carried over. The median is read so that one fold cannot carry it.
    """
    ratios: list[float] = []
    for fold in folds:
        train = fold.get("train_return")
        oos = fold.get("test_return")
        train_bars = fold.get("train_bars")
        test_bars = fold.get("test_bars")
        values = (train, oos, train_bars, test_bars)
        if any(not isinstance(v, int | float) or not math.isfinite(v) for v in values):
            continue
        if train <= 0 or train_bars <= 0 or test_bars <= 0:
            continue
        ratios.append(float((oos / test_bars) / (train / train_bars)))
    if not ratios:
        return None
    return {
        "ratio": float(np.median(ratios)),
        "folds_read": len(ratios),
        "folds_total": len(folds),
    }
