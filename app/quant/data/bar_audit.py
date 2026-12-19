"""The audit of loaded bars: prices the board's daily price limit forbids.

An A-share closes at most one limit above or below its previous close, on an
adjusted series as on a raw one. A bar with a price outside that band is not
a move the market made: a bonus or a split the provider left unadjusted, two
adjustments joined in one series, or a bad print. The audit states what it
found; it changes no bar, and no name is dropped or repaired on its word.
"""

from __future__ import annotations

import math
from typing import Any

from app.quant.data.panel import cn_price_limit_pct

# A name's first days after listing have no limit, and where the listing was is
# not known to a history: the first bars of every history go unaudited.
UNAUDITED_FIRST_BARS = 5
# A price scaled by an adjustment can print a little past the limit.
LIMIT_TOLERANCE = 0.005
# The report names this many bars, the largest move first.
MAX_NAMED_EXAMPLES = 4
# The close first: when more than one price of a bar lies equally far outside, the bar's
# own close is the one named.
_FIELDS = ("close", "open", "high", "low")

RULE = (
    "Each bar from the sixth of a history is held to its board's daily price limit "
    "(10 % main board, 20 % ChiNext and STAR, 30 % Beijing, with 0.5 points of tolerance), "
    "against the last close before it. A bonus or a split small enough to stay inside the "
    "limit is not seen. Nothing is changed on the audit's word."
)


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def audit_histories(histories: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """What the loaded bars say about the series they came from, or ``None``.

    ``None`` when no loaded name is an A-share: the boards' limits say nothing
    about another market. A report with nothing found is still a report, so a
    reader can tell a clean load from one that was not audited.
    """
    checked = 0
    examples: list[dict[str, Any]] = []
    symbols_with_faults: set[str] = set()
    audited_symbols = 0
    for symbol, history in histories.items():
        limit_pct = cn_price_limit_pct(symbol)
        if limit_pct is None:
            continue
        dates = history.get("dates") or []
        closes = history.get("close") or []
        if len(dates) < 2 or len(closes) != len(dates):
            continue
        audited_symbols += 1
        limit = limit_pct
        previous: float | None = None
        previous_index = -1
        for index, close in enumerate(closes):
            if previous is not None and previous_index >= UNAUDITED_FIRST_BARS:
                checked += 1
                found = _bar_outside(symbol, history, index, previous, limit)
                if found is not None:
                    examples.append(found)
                    symbols_with_faults.add(symbol)
            if _finite(close):
                previous = float(close)
                previous_index = index
    if audited_symbols == 0:
        return None
    examples.sort(key=lambda example: (-abs(example["move_pct"]), example["symbol"]))
    return {
        "checked_bars": checked,
        "beyond_limit": len(examples),
        "symbols": len(symbols_with_faults),
        "examples": examples[:MAX_NAMED_EXAMPLES],
        "unaudited_first_bars": UNAUDITED_FIRST_BARS,
        "rule": RULE,
    }


def _bar_outside(
    symbol: str,
    history: dict[str, Any],
    index: int,
    previous_close: float,
    limit: float,
) -> dict[str, Any] | None:
    """The one price of this bar furthest outside the band, or ``None``.

    The prices are read in the order of ``_FIELDS`` and a tie keeps the first read.
    """
    worst: tuple[float, str, float] | None = None
    for field in _FIELDS:
        values = history.get(field)
        value = values[index] if isinstance(values, list) and len(values) > index else None
        if not _finite(value):
            continue
        move = float(value) / previous_close - 1.0
        if abs(move) > limit + LIMIT_TOLERANCE and (worst is None or abs(move) > worst[0]):
            worst = (abs(move), field, move)
    if worst is None:
        return None
    return {
        "symbol": str(symbol),
        "date": str(history["dates"][index]),
        "field": worst[1],
        "move_pct": round(worst[2] * 100.0, 2),
        "limit_pct": round(limit * 100.0, 1),
    }
