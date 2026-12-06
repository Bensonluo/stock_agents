"""The report tool's output must be values every JSON writer accepts.

The report is handed to the API response, to the database and to the ReAct
agent's state. A numpy scalar that rides in from an analysis tool is written as
a float by ``json.dumps`` only because ``np.float64`` subclasses ``float``;
``np.int64`` does not, and a value that is not finite is not JSON at all.
"""

import json
from typing import Any

import numpy as np

from app.tools.report.generate import generate_report

# The overview section copies these market keys through as they come.
_DATA: dict[str, Any] = {
    "query": "Analyze TEST",
    "symbols": ["TEST"],
    "market_data": {
        "TEST": {
            "company_name": "Test",
            "current_price": np.float64(101.25),
            "volume": np.int64(1_234_567),
            "avg_volume": np.int64(1_000_000),
        }
    },
}
_NAN_DATA: dict[str, Any] = {
    **_DATA,
    "market_data": {"TEST": {**_DATA["market_data"]["TEST"], "current_price": np.float64("nan")}},
}


def _values(value: Any):
    if isinstance(value, dict):
        for item in value.values():
            yield from _values(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _values(item)
    else:
        yield value


def test_generate_report_returns_native_python_values() -> None:
    report = generate_report.invoke({"data": _DATA})

    numpy_scalars = [value for value in _values(report) if isinstance(value, np.generic)]
    assert numpy_scalars == []


def test_generate_report_output_is_strictly_json_serializable() -> None:
    report = generate_report.invoke({"data": _DATA})

    # No ``default``: a value json.dumps cannot write is a failure here.
    written = json.dumps(report)

    summary = json.loads(written)["sections"]["overview"]["market_summary"]["TEST"]
    assert summary["current_price"] == 101.25
    assert summary["volume"] == 1_234_567


def test_generate_report_writes_a_price_that_is_not_finite_as_none() -> None:
    report = generate_report.invoke({"data": _NAN_DATA})

    assert report["sections"]["overview"]["market_summary"]["TEST"]["current_price"] is None


def test_generate_report_leaves_plain_input_as_it_is() -> None:
    report = generate_report.invoke({"data": {"query": "Analyze TEST", "symbols": ["TEST"]}})

    assert report["metadata"]["symbols"] == ["TEST"]
    assert report["generated_at"]
