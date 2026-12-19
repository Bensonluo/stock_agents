"""What the paper-trading daily cycle keeps of its panel load's metadata.

A manual rebalance answers with everything ``load_market_panel`` reports next
to the panel, name lists included. A cycle report is written once per account
and kept as an audit record, so it keeps a compact form of the same metadata:
the name lists become counts, at most ``MAX_EXAMPLES`` names that were not
loaded stay with their reasons, and the provider back-off's and the
membership's blocks are carried as they are, under the key the back-off note
already reads.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MAX_EXAMPLES = 5
MAX_REASON_CHARS = 120

_FACT_KEYS = ("universe", "market", "period", "bars", "start", "end", "benchmark", "data_sha256")
_BLOCK_KEYS = ("provider_backoff", "membership", "bar_audit", "unpriced_tail_bars")
# A fundamental name list, and the count that replaces it.
_FUNDAMENTAL_COUNTS = (
    ("loaded_symbols", "loaded_count"),
    ("failed_symbols", "failed_count"),
    ("market_caps_symbols", "market_caps_count"),
)
_FUNDAMENTAL_FACTS = ("pit_lag_days", "restated_records_count", "restatement_caveat")


def _names(value: Any) -> list[Any] | None:
    return list(value) if isinstance(value, list) else None


def _failed_examples(reasons: Mapping[str, Any]) -> list[dict[str, Any]]:
    ordered = sorted(reasons.items(), key=lambda item: str(item[0]))
    return [
        {"symbol": str(symbol), "reason": str(reason)[:MAX_REASON_CHARS]}
        for symbol, reason in ordered[:MAX_EXAMPLES]
    ]


def _fundamentals(reported: Mapping[str, Any]) -> dict[str, Any]:
    block: dict[str, Any] = {key: reported[key] for key in _FUNDAMENTAL_FACTS if key in reported}
    for source, count in _FUNDAMENTAL_COUNTS:
        names = _names(reported.get(source))
        if names is not None:
            block[count] = len(names)
    failed = _names(reported.get("failed_symbols"))
    if failed is not None:
        block["failed_examples"] = sorted(str(name) for name in failed)[:MAX_EXAMPLES]
    return block


def cycle_data_meta(meta: Any) -> dict[str, Any]:
    """The compact form of one panel load's metadata; ``{}`` when it has nothing.

    A fact or a count is kept only when the load reported it: a loader that
    returns no name lists states no counts, and none are invented for it.
    """
    if not isinstance(meta, Mapping):
        return {}
    block: dict[str, Any] = {key: meta[key] for key in _FACT_KEYS if key in meta}
    for source, count in (("loaded_symbols", "loaded_count"), ("failed_symbols", "failed_count")):
        names = _names(meta.get(source))
        if names is not None:
            block[count] = len(names)
    reasons = meta.get("failed_reasons")
    if isinstance(reasons, Mapping):
        block["failed_examples"] = _failed_examples(reasons)
    for key in _BLOCK_KEYS:
        value = meta.get(key)
        if isinstance(value, Mapping) and value:
            block[key] = dict(value)  # a copy: the report shares nothing with the reading
    fundamentals = meta.get("fundamentals")
    if isinstance(fundamentals, Mapping) and fundamentals:
        block["fundamentals"] = _fundamentals(fundamentals)
    return block


def with_data_meta(report: Mapping[str, Any], data_meta: Mapping[str, Any]) -> dict[str, Any]:
    """The report with the load's data facts under its signal metadata.

    A rebalanced account's signal metadata is its allocation's; the block is
    added beside it, where a manual rebalance's response carries it too. An
    empty block attaches nothing.
    """
    if not data_meta:
        return dict(report)
    signal_meta = report.get("signal_meta")
    carried = dict(signal_meta) if isinstance(signal_meta, Mapping) else {}
    return {**report, "signal_meta": {**carried, "data_meta": dict(data_meta)}}
