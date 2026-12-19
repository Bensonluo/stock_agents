"""The evidence side channel of the ReAct path.

An analysis tool states the evidence records it computed under
``EVIDENCE_KEY``. ``tool_execute_node`` lifts them out of the result before
the model reads it, so the records cost no tokens, and keeps them per symbol
for the report's evidence drawer.
"""

from typing import Any

EVIDENCE_KEY = "_evidence"
# A cap on the records kept for one symbol over a run; the first ones kept
# come first and the rest are dropped.
EVIDENCE_RECORDS_MAX_PER_SYMBOL = 60


def take_evidence(result: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Split a tool result into the part the model reads and its evidence.

    A new dict tree is returned with every ``_evidence`` key removed, at any
    depth of nested dicts; the tool's own result is not touched.
    """
    records: list[dict[str, Any]] = []
    return _without_evidence(result, records), records


def _without_evidence(node: Any, records: list[dict[str, Any]]) -> Any:
    if not isinstance(node, dict):
        return node
    clean: dict[str, Any] = {}
    for key, value in node.items():
        if key == EVIDENCE_KEY:
            if isinstance(value, list):
                records.extend(item for item in value if isinstance(item, dict))
            continue
        clean[key] = _without_evidence(value, records)
    return clean


def add_records(kept: dict[str, list[dict[str, Any]]], symbol: str, records: list) -> None:
    """Append a call's records to a symbol, inside the per-symbol cap."""
    if not records:
        return
    bucket = kept.setdefault(symbol, [])
    room = EVIDENCE_RECORDS_MAX_PER_SYMBOL - len(bucket)
    bucket.extend(records[: max(room, 0)])
