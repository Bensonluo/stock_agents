"""The walk-forward input fingerprint names actual data and effective settings."""

from dataclasses import replace

import pandas as pd

from app.quant.backtest.walkforward_snapshot import (
    close_coverage,
    field_coverage,
    panel_fingerprint,
)
from app.quant.service import run_walkforward_on_panel
from app.quant.strategies.base import StrategySignal
from tests.unit.quant.conftest import synthetic_panel


def test_fingerprint_tracks_prices_membership_benchmark_and_sector():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    original = panel_fingerprint(panel)
    assert original == panel_fingerprint(panel)
    prices = panel.close.copy()
    prices.iloc[-1, 0] += 1
    assert panel_fingerprint(replace(panel, close=prices)) != original
    assert panel_fingerprint(replace(panel, sectors={**panel.sectors, panel.symbols[0]: "Other"})) != original
    benchmark = panel.benchmark_close.copy()
    benchmark.iloc[-1] += 1
    assert panel_fingerprint(replace(panel, benchmark_close=benchmark)) != original
    fewer = panel.close.columns[:-1]
    frames = {
        name: getattr(panel, name).loc[:, fewer]
        for name in ("open", "high", "low", "close", "volume")
    }
    assert panel_fingerprint(replace(panel, **frames)) != original


def test_fingerprint_tracks_fundamentals_and_trading_amount():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    values = pd.DataFrame(1.0, index=panel.dates, columns=panel.symbols)
    with_inputs = replace(panel, fundamentals={"roe_ttm": values}, amount=values)
    changed = values.copy()
    changed.iloc[100, 0] = 2.0
    assert panel_fingerprint(with_inputs) != panel_fingerprint(replace(with_inputs, amount=changed))
    assert panel_fingerprint(with_inputs) != panel_fingerprint(
        replace(with_inputs, fundamentals={"roe_ttm": changed})
    )


def test_response_states_real_settings_and_fingerprint_without_claiming_replay():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    kwargs = dict(candidates=["defensive"], train_bars=120, test_bars=40, impact_coeff=0.3)
    one = run_walkforward_on_panel(panel, **kwargs)["input_snapshot"]
    two = run_walkforward_on_panel(panel, **kwargs)["input_snapshot"]
    assert one == two
    assert one["panel_fingerprint"] == panel_fingerprint(panel)
    assert one["walkforward_config"]["train_bars"] == 120
    assert one["backtest_config"]["impact_coeff"] == 0.3
    assert one["candidate_configurations"]["defensive"]["cov_window"] == 120
    assert one["resolved_cost_model"]["slippage_rate"] > 0
    assert one["resolved_execution"] == {
        "lot_size": 1, "enforce_t_plus_1": False, "enforce_price_limits": False,
        "execution_assumptions": "causal_open_proxy_v1",
    }
    assert one["code_version"] == one["reproducibility"]["code"]["version"]
    assert one["reproducibility"]["status"] == "not_reproducible"
    assert one["reproducibility"]["full_reproduction"] is False
    assert one["close_coverage"]["panel_dates"] == panel.n_bars
    assert one["close_coverage"]["symbols_total"] == len(panel.symbols)
    assert one["field_coverage"]["panel_dates"] == panel.n_bars


def test_field_coverage_records_missing_dates_and_omissions(monkeypatch):
    monkeypatch.setattr("app.quant.backtest.walkforward_snapshot.MAX_COVERAGE_EVENTS", 2)
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    opening = panel.open.copy()
    opening.iloc[0, 0] = float("nan")
    opening.iloc[1, 1] = 0.0
    volume = panel.volume.copy()
    volume.iloc[2, 2] = -1.0
    volume.iloc[3, 2] = 0.0  # zero volume is not a missing observation
    result = field_coverage(replace(panel, open=opening, volume=volume, amount=None))
    fields = {entry["field"]: entry for entry in result["fields"]}
    assert fields["amount"]["status"] == "not_provided"
    assert fields["amount"]["invalid_cells"] is None
    assert fields["open"]["invalid_cells"] == 2
    assert fields["volume"]["invalid_cells"] == 1
    assert result["invalid_cells"] == 3
    assert result["events_returned"] == 2
    assert result["events_omitted"] == 1
    assert result["events"] == [
        {"field": "open", "date": panel.dates[0].strftime("%Y-%m-%d"), "symbol": panel.symbols[0], "reason": "nonfinite"},
        {"field": "open", "date": panel.dates[1].strftime("%Y-%m-%d"), "symbol": panel.symbols[1], "reason": "outside_rule"},
    ]


def test_fundamental_zero_is_finite_and_negative_values_are_valid():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    fundamental = pd.DataFrame(0.0, index=panel.dates, columns=panel.symbols)
    fundamental.iloc[0, 0] = -1.0
    fundamental.iloc[1, 0] = float("nan")
    result = field_coverage(replace(panel, fundamentals={"earnings": fundamental}))
    field = next(row for row in result["fields"] if row["field"] == "fundamentals:earnings")
    assert field["rule"] == "finite"
    assert field["invalid_cells"] == 1


def test_benchmark_gap_is_recorded_as_its_own_series():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    benchmark = panel.benchmark_close.copy()
    benchmark.iloc[2] = float("nan")
    result = field_coverage(replace(panel, benchmark_close=benchmark))
    assert {"field": "benchmark_close", "date": panel.dates[2].strftime("%Y-%m-%d"), "symbol": "benchmark", "reason": "nonfinite"} in result["events"]


def test_close_coverage_counts_the_union_of_panel_dates_without_inferring_causes():
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    close = panel.close.copy()
    first, second = panel.symbols[:2]
    close.loc[:, first] = float("nan")
    close.iloc[0, 1] = 0.0
    close.iloc[-1, 1] = float("inf")
    close.iloc[20, 1] = -1.0
    coverage = close_coverage(replace(panel, close=close))
    assert coverage["denominator"] == "aligned_panel_dates"
    assert coverage["panel_dates"] == 280
    assert coverage["symbols_total"] == len(panel.symbols)
    assert coverage["symbols_returned"] == len(panel.symbols)
    assert coverage["symbols_omitted"] == 0
    rows = {row["symbol"]: row for row in coverage["rows"]}
    assert coverage["rows"][0]["symbol"] == first
    assert rows[first]["valid_closes"] == 0
    assert rows[first]["missing_or_nonfinite_closes"] == 280
    assert rows[first]["first_valid_close_date"] is None
    assert rows[first]["last_valid_close_date"] is None
    assert rows[second]["valid_closes"] == 277
    assert rows[second]["missing_or_nonfinite_closes"] == 1
    assert rows[second]["nonpositive_closes"] == 2
    assert rows[second]["first_valid_close_date"] == panel.dates[1].strftime("%Y-%m-%d")
    assert rows[second]["last_valid_close_date"] == panel.dates[-2].strftime("%Y-%m-%d")
    assert "do not identify listings" in coverage["caveat"]


def test_coverage_cap_prioritizes_most_missing_and_discloses_omissions(monkeypatch):
    monkeypatch.setattr("app.quant.backtest.walkforward_snapshot.MAX_COVERAGE_SYMBOLS", 2)
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    close = panel.close.copy()
    close.iloc[0:3, 3] = float("nan")
    close.iloc[0:2, 1] = float("nan")
    result = close_coverage(replace(panel, close=close))
    assert result["symbols_total"] == len(panel.symbols)
    assert result["symbols_returned"] == 2
    assert result["symbols_omitted"] == len(panel.symbols) - 2
    assert [row["symbol"] for row in result["rows"]] == [panel.symbols[3], panel.symbols[1]]


def test_non_dataclass_strategy_is_explicitly_marked_incomplete(monkeypatch):
    class CustomStrategy:
        name = "custom"
        family = "test"
        min_history = 1

        def generate_weights(self, panel, *, current_weights=None):
            target = pd.Series(0.2, index=panel.symbols)
            return StrategySignal(self.name, panel.dates[-1], target)

    monkeypatch.setattr("app.quant.service._candidate_factory", lambda name: CustomStrategy)
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    response = run_walkforward_on_panel(panel, candidates=["custom"])
    assert response["folds"]
    snapshot = response["input_snapshot"]
    assert snapshot["candidate_configurations"] == {"custom": None}
    assert snapshot["candidate_configurations_incomplete"] == ["custom"]
    assert "parameters are unavailable" in snapshot["caveat"]
