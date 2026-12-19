"""The probability of backtest overfitting (Bailey, Borwein, López de Prado, Zhu, 2017).

The input is one matrix: a row per block of time, a column per strategy, each
cell that strategy's result in that block. Every way of cutting the rows into
two halves of equal size is one split: the strategy with the better mean in
one half is the in-sample winner, and its rank in the other half is read as a
logit. The probability of backtest overfitting is the share of splits whose
in-sample winner ranks in the lower half out of sample.

The paper cuts the time axis finely, into many blocks. The walk-forward here
gives the matrix one row per fold, so the reading rests on as many blocks as
there were folds and says how many it used.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np

MIN_BLOCKS = 4
# The latest blocks kept; the splits grow as the central binomial coefficient.
MAX_BLOCKS = 12


def probability_of_backtest_overfitting(matrix: Any) -> dict[str, Any] | None:
    """Read the probability of backtest overfitting off a blocks x strategies matrix.

    ``None`` when fewer than ``MIN_BLOCKS`` rows or two columns remain. At most
    ``MAX_BLOCKS`` rows are read, the latest; an odd count leaves its earliest row
    out (the halves must be equal). ``blocks_left_out`` counts every row not read. A cell that is
    not a finite number keeps its strategy out of the split that needs it.
    """
    values = np.asarray(matrix, dtype=float)
    rows_total = values.shape[0]
    if values.ndim != 2:
        raise ValueError(f"matrix must be 2-D, got shape {values.shape}")
    # The latest blocks are kept when there are more than the cap.
    values = values[-MAX_BLOCKS:]
    # The halves must be of equal size, so an odd count leaves its earliest block out.
    odd = values.shape[0] % 2
    values = values[odd:]
    left_out = rows_total - values.shape[0]
    n_blocks, n_strategies = values.shape
    if n_blocks < MIN_BLOCKS or n_strategies < 2:
        return None

    # A strategy without a finite result in every block takes part in no split.
    values = values[:, np.isfinite(values).all(axis=0)]
    if values.shape[1] < 2:
        return None
    n_strategies = int(values.shape[1])
    rows = np.arange(n_blocks)
    half = n_blocks // 2
    logits: list[float] = []
    for sample in (tuple(c) for c in combinations(rows[1:], half - 1)):
        # Block 0 always sits in the sample half: a split and its complement
        # are the same split, and this visits each once.
        in_sample = np.zeros(n_blocks, dtype=bool)
        in_sample[[0, *sample]] = True
        out_of_sample = ~in_sample
        winner = int(np.argmax(values[in_sample].mean(axis=0)))
        oos_mean = values[out_of_sample].mean(axis=0)
        # The average of the ranks a tie spans, lowest performance rank 1.
        order = np.argsort(np.argsort(oos_mean, kind="stable"), kind="stable") + 1
        winner_value = oos_mean[winner]
        winner_rank = float(order[oos_mean == winner_value].mean())
        logits.append(float(np.log(winner_rank / (n_strategies + 1 - winner_rank))))

    if not logits:
        return None
    arr = np.asarray(logits)
    return {
        "pbo": round(float((arr <= 0.0).mean()), 6),
        "combinations": int(arr.size),
        "blocks": int(n_blocks),
        "blocks_left_out": int(left_out),
        "strategies": int(n_strategies),
        "median_logit": round(float(np.median(arr)), 6),
    }
