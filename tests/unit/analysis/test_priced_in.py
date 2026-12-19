"""Where the current price sits among the valuation's own scenarios."""

from __future__ import annotations

from app.analysis.valuation import priced_in_view  # noqa: E402
from app.services.report_service import ReportService  # noqa: E402


def _view(**methods: dict) -> dict:
    return {
        "status": "available",
        "scenarios": {
            scenario: {
                name: {"value": 100 * (1 + up / 100), "upside_pct": up} for name, up in ups.items()
            }
            for scenario, ups in methods.items()
        },
    }


def test_the_price_is_located_among_the_scenarios() -> None:
    # Sell-side research states what a price already implies; here the price
    # is nearest the base case, a little above it.
    view = priced_in_view(_view(bear={"m": -29.0}, base={"m": 3.2}, bull={"m": 23.5}))
    assert view == {
        "status": "available",
        "methods": 1,
        "by_scenario": {"bear": -29.0, "base": 3.2, "bull": 23.5},
        "nearest": "base",
        "nearest_distance_pct": 3.2,
    }


def test_two_methods_are_read_by_their_median() -> None:
    view = priced_in_view(
        _view(
            bear={"a": -40.0, "b": -20.0}, base={"a": 5.0, "b": -1.0}, bull={"a": 30.0, "b": 10.0}
        )
    )
    assert view["by_scenario"] == {"bear": -30.0, "base": 2.0, "bull": 20.0}
    assert view["methods"] == 2 and view["nearest"] == "base"


def test_a_price_outside_both_cases_is_said_so() -> None:
    above = priced_in_view(_view(bear={"m": 5.0}, base={"m": 20.0}, bull={"m": 40.0}))
    assert above["nearest"] == "bear" and above["outside"] == "above_bear"
    below = priced_in_view(_view(bear={"m": -40.0}, base={"m": -20.0}, bull={"m": -5.0}))
    assert below["outside"] == "below_bull"


def test_nothing_is_read_without_every_case() -> None:
    assert priced_in_view({"status": "unavailable"}) is None
    assert priced_in_view(None) is None
    assert priced_in_view(_view(bear={"m": -29.0}, base={"m": 3.2})) is None


def _data(query: str, scenarios: dict | None) -> dict:
    data: dict = {"symbols": ["TEST"], "query": query, "fundamental_analysis": {"TEST": {}}}
    if scenarios is not None:
        data["fundamental_analysis"]["TEST"]["valuation_scenarios"] = scenarios
    return data


def test_the_report_states_it_in_the_language_of_the_question() -> None:
    raw = {
        "status": "available",
        "methods": {
            "m": {
                "scenarios": {
                    "bear": {"value": 71.0, "upside_pct": -29.0},
                    "base": {"value": 103.2, "upside_pct": 3.2},
                    "bull": {"value": 123.5, "upside_pct": 23.5},
                }
            }
        },
    }
    entry = ReportService.build_sections(_data("展望", raw))["fundamental_analysis"]["by_symbol"][
        "TEST"
    ]
    assert entry["priced_in"]["nearest"] == "base"
    assert entry["priced_in"]["reading"] == ("现价落在三种情形之间,最接近基准情形(距基准 +3.2%)。")
    english = ReportService.build_sections(_data("Analyze Apple stock", raw))[
        "fundamental_analysis"
    ]["by_symbol"]["TEST"]
    assert english["priced_in"]["reading"] == (
        "The price sits within the three cases, closest to the base case (+3.2% from it)."
    )
    for scenarios in ({"status": "unavailable"}, None):
        data = _data("Analyze Apple stock", scenarios)
        entry = ReportService.build_sections(data)["fundamental_analysis"]["by_symbol"]["TEST"]
        assert "priced_in" not in entry
